"""Unit checks for the stocks_history last-update stamp file."""

from datetime import date
from pathlib import Path

from data.history_stamp import (
    plan_web_freshness,
    read_attempt,
    read_stamp,
    record_attempt,
    write_stamp,
)


def test_read_stamp_missing(tmp_path: Path):
    assert read_stamp(tmp_path / "missing.txt") is None


def test_write_and_read_stamp(tmp_path: Path):
    path = tmp_path / "logs" / "stocks_history_updated.txt"
    write_stamp(date(2026, 8, 25), path)
    assert read_stamp(path) == date(2026, 8, 25)
    assert path.read_text(encoding="utf-8") == "2026-08-25\n"


def test_read_stamp_skips_comments(tmp_path: Path):
    path = tmp_path / "stamp.txt"
    path.write_text("# last US session\n2026-08-21\n", encoding="utf-8")
    assert read_stamp(path) == date(2026, 8, 21)


def test_read_stamp_invalid(tmp_path: Path):
    path = tmp_path / "stamp.txt"
    path.write_text("not-a-date\n", encoding="utf-8")
    assert read_stamp(path) is None


def test_plan_file_current_is_noop():
    assert plan_web_freshness(
        date(2026, 8, 25), date(2026, 8, 21), date(2026, 8, 25)
    ) == "noop"


def test_plan_file_stale_updates():
    assert plan_web_freshness(
        date(2026, 8, 21), date(2026, 8, 21), date(2026, 8, 25)
    ) == "update"


def test_plan_no_file_db_current_writes_stamp():
    assert plan_web_freshness(
        None, date(2026, 8, 25), date(2026, 8, 25)
    ) == "write_stamp"


def test_plan_no_file_db_stale_updates():
    assert plan_web_freshness(
        None, date(2026, 8, 21), date(2026, 8, 25)
    ) == "update"


def test_plan_no_file_empty_db_updates():
    assert plan_web_freshness(None, None, date(2026, 8, 25)) == "update"


def test_attempt_ledger_round_trips(tmp_path: Path):
    path = tmp_path / "attempts.json"
    assert read_attempt("us", path=path) is None
    state = record_attempt(date(2026, 11, 23), 265, covered=True, market="us", path=path)
    assert (state.session, state.passes, state.inserted) == (date(2026, 11, 23), 1, 265)
    assert read_attempt("us", path=path) == state
    # Markets are tracked apart: PH polling must not read US progress.
    record_attempt(date(2026, 11, 24), 4, covered=True, market="ph", path=path)
    assert read_attempt("us", path=path) == state
    ph = read_attempt("ph", path=path)
    assert ph is not None and ph.session == date(2026, 11, 24)


def test_attempt_ledger_counts_only_covered_passes(tmp_path: Path):
    """Passes that are still filling a session in for the first time refresh the
    insert count but do not spend the retry budget."""
    path = tmp_path / "attempts.json"
    state = record_attempt(date(2026, 11, 23), 9000, covered=False, market="us", path=path)
    assert (state.passes, state.inserted) == (0, 9000)
    state = record_attempt(date(2026, 11, 23), 1870, covered=True, market="us", path=path)
    assert (state.passes, state.inserted) == (1, 1870)
    state = record_attempt(date(2026, 11, 23), 265, covered=True, market="us", path=path)
    assert (state.passes, state.inserted) == (2, 265)
    # A newer session starts the budget over.
    state = record_attempt(date(2026, 11, 24), 12000, covered=False, market="us", path=path)
    assert (state.session, state.passes, state.inserted) == (date(2026, 11, 24), 0, 12000)
    state = record_attempt(date(2026, 11, 24), 30, covered=True, market="us", path=path)
    assert (state.passes, state.inserted) == (1, 30)


def test_attempt_ledger_survives_a_corrupt_file(tmp_path: Path):
    path = tmp_path / "attempts.json"
    path.write_text("not json", encoding="utf-8")
    assert read_attempt("us", path=path) is None
    state = record_attempt(date(2026, 11, 23), 5, covered=True, market="us", path=path)
    assert (state.session, state.passes, state.inserted) == (date(2026, 11, 23), 1, 5)
    path.write_text('{"us": {"session": "nonsense"}}', encoding="utf-8")
    assert read_attempt("us", path=path) is None
