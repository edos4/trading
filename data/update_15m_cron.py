"""Install the bars_15m updater crontab (extended-hours intraday).

Ubuntu vixie cron (3.0pl1) ignores `CRON_TZ`, so an hour range in the cron line
would fire in server-local time and drift with DST. Instead: poll every 15
minutes Mon–Sat server-local, then `_is_due()` gates on America/New_York
(04:00–21:00) inside the Python process. Saturday is in the schedule because
this host is 13h ahead of ET: ET Friday's 11:00–21:00 window is Saturday
00:00–10:00 Asia/Manila, where a Mon–Fri server-local schedule has no tick at
all — Friday's US afternoon would stay missing until the next Monday tick
(same reason `update_cron.py` schedules 1-6). `_is_due()` still rejects any
tick landing on an ET weekend or outside the ET window.

Idempotent marked block; `flock` so a long backfill cannot overlap the next
tick. Its own markers/lock/log keep it independent of the `--update-db` and
`--update-hourly` jobs in the same crontab.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from data.update_cron import (
    _crontab_list,
    _crontab_set,
    merge_crontab as _merge_crontab,
)
from utils.logger import log

MARKER_BEGIN = "# --- stocks_history-15m-bars BEGIN ---"
MARKER_END = "# --- stocks_history-15m-bars END ---"
_NY_TZ = ZoneInfo("America/New_York")
# Server-local schedule (DST-safe); `_is_due()` applies the ET window.
# Saturday is required on an Asia/Manila host: ET Friday's 11:00-21:00 window is
# Saturday 00:00-10:00 PHT, where a Mon-Fri server-local schedule has no tick at
# all. `_is_due()` still rejects ticks that land on an ET weekend.
CRON_SCHEDULE = "*/15 * * * 1-6"
# Extended hours: the first complete 15m bar opens 04:00 ET; stop after 21:00.
_FIRST_DUE_HOUR = 4
_LAST_DUE_HOUR = 21


def _app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _is_due(now: datetime | None = None) -> bool:
    """True only 04:00–21:00 ET, Mon–Fri (the gate runs in NY wall-clock)."""
    now = now or datetime.now(tz=_NY_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_NY_TZ)
    else:
        now = now.astimezone(_NY_TZ)
    if now.weekday() >= 5:
        return False
    return _FIRST_DUE_HOUR <= now.hour < _LAST_DUE_HOUR


def merge_crontab(existing: str, block: str) -> tuple[str, bool]:
    """Merge this job's marked block, preserving every other crontab job."""
    return _merge_crontab(
        existing, block, marker_begin=MARKER_BEGIN, marker_end=MARKER_END
    )


def managed_block(app_dir: Path, python: str) -> str:
    logs = app_dir / "logs"
    log_path = logs / "bars_15m.log"
    lock_path = logs / "bars-15m.lock"
    inner = (
        f"mkdir -p {logs} && cd {app_dir} && "
        f"{python} -m data.update_15m_cron >> {log_path} 2>&1"
    )
    job = f"{CRON_SCHEDULE} flock -n -E 0 {lock_path} sh -c '{inner}'"
    return (
        f"{MARKER_BEGIN}\n"
        f"TZ=America/New_York\n"
        f"{job}\n"
        f"{MARKER_END}\n"
    )


def ensure_15m_cron(
    *,
    app_dir: Path | None = None,
    python: str | None = None,
) -> bool:
    """Create or replace the Mon–Sat 15m-bars cron. True if crontab changed."""
    app_dir = (app_dir or _app_root()).resolve()
    python = python or sys.executable
    block = managed_block(app_dir, python)
    new, changed = merge_crontab(_crontab_list(), block)
    if not changed:
        log.info(
            "stocks_history | 15m-bars cron already installed "
            "(every 15m Mon-Sat server-local, due 04:00-21:00 America/New_York)"
        )
        return False
    _crontab_set(new)
    log.info(
        "stocks_history | installed 15m-bars cron "
        f"(every 15m Mon-Sat server-local, due 04:00-21:00 America/New_York) in {app_dir}"
    )
    return True


def main() -> int:
    if not _is_due():
        return 0
    from data.update_15m import run_update

    log.info("stocks_history | 15m bars due (04:00-21:00 America/New_York)")
    run_update()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
