"""Ingestion bookkeeping for stocks_history: last-session stamp + retry ledger.

`logs/stocks_history_updated.txt` holds an ISO date (America/New_York session).
Web start reads it when present; `--update-db` rewrites it after a run.

`logs/stocks_history_attempts.json` holds the per-market retry ledger the
`--update-db` cron polls against. The stamp is the *median* last-bar date, so it
reaches a session as soon as half the universe has a row for it: one throttled
provider evening can then leave hundreds of still-fetchable symbols behind, with
`is_due()` refusing to poll again until the next session. The ledger records how
many passes have run for a session *after* the stamp already reached it, and how
many bars the last one inserted — a pass that inserts nothing is the signal that
the provider has nothing more to give, so polling stops on evidence instead of
on the median.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_STAMP_NAME = "stocks_history_updated.txt"
_ATTEMPTS_NAME = "stocks_history_attempts.json"


def stamp_path(market: str = "us") -> Path:
    name = (
        "stocks_history_updated_ph.txt"
        if (market or "us").lower() == "ph"
        else _STAMP_NAME
    )
    return _REPO_ROOT / "logs" / name


def read_stamp(path: Path | None = None, *, market: str = "us") -> date | None:
    """Return the stamped session date, or None if the file is missing/invalid."""
    path = path or stamp_path(market)
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            return date.fromisoformat(line.split()[0])
        except ValueError:
            continue
    return None


def write_stamp(day: date, path: Path | None = None, *, market: str = "us") -> Path:
    """Atomically write `YYYY-MM-DD` as the last ingested session for `market`."""
    path = path or stamp_path(market)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(f"{day.isoformat()}\n", encoding="utf-8")
    tmp.replace(path)
    return path


def plan_web_freshness(
    stamp: date | None,
    db_median: date | None,
    last_trading: date,
) -> str:
    """Decide what web start should do.

    - file exists and is current → `noop` (just read it)
    - file exists but behind last US close → `update`
    - no file, DB already on last US close → `write_stamp`
    - no file, DB missing/stale → `update` (then write the stamp)
    """
    if stamp is not None:
        return "noop" if stamp >= last_trading else "update"
    if db_median is not None and db_median >= last_trading:
        return "write_stamp"
    return "update"


def attempts_path() -> Path:
    return _REPO_ROOT / "logs" / _ATTEMPTS_NAME


@dataclass(frozen=True)
class IngestAttempt:
    """Retry ledger for one market's newest session."""

    session: date
    passes: int
    inserted: int


def read_attempt(
    market: str = "us", *, path: Path | None = None
) -> IngestAttempt | None:
    """Return `market`'s ledger entry, or None when missing/unreadable."""
    path = path or attempts_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entry = (data or {}).get((market or "us").lower()) or {}
        return IngestAttempt(
            session=date.fromisoformat(str(entry["session"])),
            passes=int(entry.get("passes", 0)),
            inserted=int(entry.get("inserted", 0)),
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None


def record_attempt(
    session: date,
    inserted: int,
    *,
    covered: bool,
    market: str = "us",
    path: Path | None = None,
) -> IngestAttempt:
    """Fold one finished `--update-db` pass into the ledger, newest state returned.

    `covered` is True when the run's median last-bar date already reached
    `session`. Only those passes count toward `passes`, so the retry budget is
    spent re-polling a session that already looked complete; passes that are
    still filling a session in for the first time just refresh `inserted`.
    A pass for a newer session starts the budget over.
    """
    path = path or attempts_path()
    market = (market or "us").lower()
    state = read_attempt(market, path=path)
    if state is None or state.session != session:
        passes = 1 if covered else 0
    elif covered:
        passes = state.passes + 1
    else:
        passes = state.passes
    entry = IngestAttempt(session=session, passes=passes, inserted=int(inserted))

    data: dict = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    data[market] = {
        "session": entry.session.isoformat(),
        "passes": entry.passes,
        "inserted": entry.inserted,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return entry
