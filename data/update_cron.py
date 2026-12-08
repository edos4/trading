"""Install the stocks_history `--update-db` crontab (after US close).

Ubuntu vixie cron (3.0pl1) ignores `CRON_TZ`, so a `30 16 * * 1-5` line on a
Europe/Berlin VPS fires at 16:30 CEST (10:30 ET), before the cash close.

Instead: poll every 15 minutes Mon–Sat server-local, then `is_due()` gates on
America/New_York (16:30+, Mon–Fri) and the last-update stamp. When the stamp
already reached the newest session, `is_due()` still returns True while
`session_still_filling()` says the session is gaining bars — the stamp is a
median, so one throttled provider evening can reach it with hundreds of
fetchable symbols still missing, and polling has to continue until a pass
inserts nothing (bounded by MAX_SESSION_RETRY_PASSES). Saturday is in the
schedule because this host is 13h ahead of ET: Friday's US cash close (16:30 ET)
lands on Saturday 05:30 Asia/Manila, where a Mon–Fri server-local schedule has no
tick at all. Weekend ticks continue under `_weekend_due()` so Friday's illiquid
tail settles before the Tuesday weekly Kronos run rather than leaving it stale.
Idempotent marked block; flock so a long Yahoo pass cannot overlap the next tick.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from utils.logger import log

MARKER_BEGIN = "# --- stocks_history-update-db BEGIN ---"
MARKER_END = "# --- stocks_history-update-db END ---"
_NY_TZ = ZoneInfo("America/New_York")
# Wall-clock is NY inside is_due(); */15 is server-local and DST-safe.
# Saturday is required on an Asia/Manila host: Friday's US close (16:30 ET) is
# Saturday 05:30 PHT, the first tick that can ingest Friday's session. Weekend
# ticks are then gated by `_weekend_due` (retry ledger), not rejected outright.
CRON_SCHEDULE = "*/15 * * * 1-6"
# How many passes may re-poll a session the stamp already reached (see
# `session_still_filling`): each one must have inserted bars to earn the next.
MAX_SESSION_RETRY_PASSES = 4
# Friday's US session is the one the Saturday weekly Kronos job needs, and the
# provider publishes its illiquid tail only over the following two days. Weekend
# ticks therefore keep polling the last closed session far past the weekday
# budget, still bounded: every extra pass must insert a bar to earn the next.
MAX_WEEKEND_RETRY_PASSES = 30
_UNSET = object()


def _weekend_due(last: date, market: str) -> bool:
    """True while a weekend/holiday tail has never been polled or is still filling.

    No NY/Manila weekday tick can reach the just-closed Friday session, so a
    weekend tick is the only chance to finish its tail before Monday. The retry
    ledger bounds it: a pass that inserted nothing is the provider saying it has
    nothing more to give.
    """
    from data.history_stamp import read_attempt

    state = read_attempt(market)
    if state is None or state.session != last:
        return True
    return state.inserted > 0 and state.passes < MAX_WEEKEND_RETRY_PASSES


def _app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def is_due(
    now: datetime | None = None,
    stamp: date | None | object = _UNSET,
    *,
    market: str = "us",
) -> bool:
    """True after that market's close on a weekday when the stamp is behind.

    Weekend and holiday ticks are due only while the last closed session's tail
    is still filling (``_weekend_due``): that is when Friday's US tail, which the
    Saturday weekly job needs, can still be completed before Monday.
    """
    from data.update import _last_trading_date

    weekend = False
    if market == "ph":
        tz = ZoneInfo("Asia/Manila")
        now = now or datetime.now(tz=tz)
        if now.tzinfo is None:
            now = now.replace(tzinfo=tz)
        else:
            now = now.astimezone(tz)
        if now.weekday() >= 5:
            weekend = True
        elif now.hour < 15 or (now.hour == 15 and now.minute < 30):
            return False
    else:
        now = now or datetime.now(tz=_NY_TZ)
        if now.tzinfo is None:
            now = now.replace(tzinfo=_NY_TZ)
        else:
            now = now.astimezone(_NY_TZ)
        if now.weekday() >= 5:
            weekend = True
        elif now.hour < 16 or (now.hour == 16 and now.minute < 30):
            return False
    last = _last_trading_date(now, market)
    if weekend:
        return _weekend_due(last, market)
    if stamp is _UNSET:
        from data.history_stamp import read_stamp

        stamp = read_stamp(market=market)
    if stamp is not None and stamp >= last:
        return session_still_filling(last, market)
    return True


def session_still_filling(
    session: date, market: str = "us", *, path: Path | None = None
) -> bool:
    """True while a session the stamp already reached is still gaining bars.

    The stamp is the *median* last-bar date, so a throttled provider evening can
    flip it to `session` while hundreds of fetchable symbols are still missing.
    The retry ledger says whether the last pass over `session` still inserted
    bars — once a pass inserts none, the provider has no more to give and
    polling stops. Bounded so a pathological trickle cannot poll all night.
    """
    from data.history_stamp import read_attempt

    state = read_attempt(market, path=path)
    if state is None or state.session != session:
        return False
    return state.inserted > 0 and state.passes < MAX_SESSION_RETRY_PASSES


def managed_block(app_dir: Path, python: str) -> str:
    logs = app_dir / "logs"
    log_path = logs / "db_update.log"
    lock_path = logs / "update-db.lock"
    inner = (
        f"mkdir -p {logs} && cd {app_dir} && "
        f"{python} -m data.update_cron >> {log_path} 2>&1"
    )
    job = f"{CRON_SCHEDULE} flock -n -E 0 {lock_path} sh -c '{inner}'"
    return (
        f"{MARKER_BEGIN}\n"
        f"TZ=America/New_York\n"
        f"{job}\n"
        f"{MARKER_END}\n"
    )


def merge_crontab(
    existing: str,
    block: str,
    *,
    marker_begin: str = MARKER_BEGIN,
    marker_end: str = MARKER_END,
) -> tuple[str, bool]:
    """Return (new crontab text, whether it differs from existing).

    `marker_begin`/`marker_end` let other jobs (e.g. the 15m-bars cron) reuse
    this merge against their own marked block in the same crontab.
    """
    existing = (existing or "").replace("\r\n", "\n")
    first = existing.strip().splitlines()[0] if existing.strip() else ""
    if first.lower().startswith("no crontab"):
        existing = ""
    if marker_begin in existing and marker_end in existing:
        start = existing.index(marker_begin)
        end = existing.index(marker_end) + len(marker_end)
        if end < len(existing) and existing[end] == "\n":
            end += 1
        new = existing[:start] + block + existing[end:]
    else:
        prefix = existing.rstrip()
        new = (prefix + "\n\n" if prefix else "") + block
    if not new.endswith("\n"):
        new += "\n"
    return new, new.strip() != existing.strip()


def _crontab_list() -> str:
    r = subprocess.run(
        ["crontab", "-l"],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        return ""
    return r.stdout or ""


def _crontab_set(text: str) -> None:
    subprocess.run(
        ["crontab", "-"],
        input=text,
        text=True,
        check=True,
        capture_output=True,
    )


def ensure_weekday_update_cron(
    *,
    app_dir: Path | None = None,
    python: str | None = None,
) -> bool:
    """Create or replace the Mon–Sat --update-db cron. True if crontab changed."""
    app_dir = (app_dir or _app_root()).resolve()
    python = python or sys.executable
    block = managed_block(app_dir, python)
    new, changed = merge_crontab(_crontab_list(), block)
    if not changed:
        log.info(
            "stocks_history | --update-db cron already installed "
            "(every 15m Mon-Sat; runs after 16:30 America/New_York)"
        )
        return False
    _crontab_set(new)
    log.info(
        "stocks_history | installed --update-db cron "
        f"(every 15m Mon-Sat; runs after 16:30 America/New_York) in {app_dir}"
    )
    return True


def main() -> int:
    if not is_due() and not is_due(market="ph"):
        return 0
    from data.update import run_update

    log.info("stocks_history | --update-db due after US and/or PSE cash close")
    run_update()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
