"""Unit checks for Mon–Sat --update-db crontab merge (no live crontab)."""

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from data.update_cron import (
    MARKER_BEGIN,
    MARKER_END,
    MAX_SESSION_RETRY_PASSES,
    is_due,
    managed_block,
    merge_crontab,
    session_still_filling,
)

_NY = ZoneInfo("America/New_York")


def test_merge_installs_into_empty_crontab():
    block = managed_block(Path("/home/deploy/apps/trading"), "/venv/bin/python")
    new, changed = merge_crontab("", block)
    assert changed
    assert MARKER_BEGIN in new
    assert MARKER_END in new
    assert "CRON_TZ=" not in new
    assert "*/15 * * * 1-6" in new
    assert "flock -n -E 0" in new
    assert "python -m data.update_cron" in new
    assert "30 16 * * 1-5" not in new


def test_merge_is_idempotent():
    block = managed_block(Path("/app"), "/venv/bin/python")
    first, _ = merge_crontab("", block)
    second, changed = merge_crontab(first, block)
    assert changed is False
    assert second.strip() == first.strip()


def test_merge_preserves_other_jobs():
    existing = "0 8 * * * /usr/bin/echo hello\n"
    block = managed_block(Path("/app"), "/venv/bin/python")
    new, changed = merge_crontab(existing, block)
    assert changed
    assert "0 8 * * * /usr/bin/echo hello" in new
    assert MARKER_BEGIN in new


def test_merge_replaces_existing_block():
    old = managed_block(Path("/old"), "/old/python")
    new_block = managed_block(Path("/new"), "/new/python")
    merged, changed = merge_crontab(old, new_block)
    assert changed
    assert "/new/python" in merged
    assert "/old/python" not in merged
    assert merged.count(MARKER_BEGIN) == 1


def test_merge_replaces_legacy_cron_tz_block():
    legacy = (
        f"{MARKER_BEGIN}\n"
        "CRON_TZ=America/New_York\n"
        "TZ=America/New_York\n"
        "30 16 * * 1-5 cd /app && /venv/bin/python main.py --update-db "
        ">> /app/logs/db_update.log 2>&1\n"
        f"{MARKER_END}\n"
    )
    block = managed_block(Path("/app"), "/venv/bin/python")
    merged, changed = merge_crontab(legacy, block)
    assert changed
    assert "CRON_TZ=" not in merged
    assert "30 16 * * 1-5" not in merged
    assert "python -m data.update_cron" in merged
    assert merged.count(MARKER_BEGIN) == 1


def _et(y, m, d, hh, mm) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=_NY)


def test_is_due_before_close_is_false():
    # Wednesday 10:30 ET — the CEST 16:30 false fire.
    assert is_due(now=_et(2026, 8, 26, 10, 30), stamp=date(2026, 8, 25)) is False
    assert is_due(now=_et(2026, 8, 26, 16, 29), stamp=date(2026, 8, 25)) is False


def test_is_due_after_close_when_stamp_behind():
    assert is_due(now=_et(2026, 8, 26, 16, 30), stamp=date(2026, 8, 25)) is True
    assert is_due(now=_et(2026, 8, 26, 22, 0), stamp=date(2026, 8, 25)) is True


def test_is_due_skips_when_stamp_current_and_tail_settled(tmp_path, monkeypatch):
    history_stamp = _ledger(tmp_path, monkeypatch)
    assert is_due(now=_et(2026, 8, 26, 16, 30), stamp=date(2026, 8, 26)) is False
    # A weekend tick with no ledger entry for the last closed session is a real
    # catch-up opportunity, not a redundant fetch.
    assert is_due(now=_et(2026, 8, 29, 17, 0), stamp=date(2026, 8, 25)) is True
    # Once a pass over that session inserted nothing, the weekend is over.
    history_stamp.record_attempt(date(2026, 8, 28), 0, covered=True, market="us")
    assert is_due(now=_et(2026, 8, 29, 17, 0), stamp=date(2026, 8, 28)) is False
    assert is_due(now=_et(2026, 8, 26, 16, 30), stamp=None) is True


def test_is_due_ph_after_manila_close():
    manila = ZoneInfo("Asia/Manila")
    now = datetime(2026, 8, 26, 15, 30, tzinfo=manila)
    assert is_due(now=now, stamp=date(2026, 8, 25), market="ph") is True
    assert is_due(now=now, stamp=date(2026, 8, 26), market="ph") is False
    before = datetime(2026, 8, 26, 15, 29, tzinfo=manila)
    assert is_due(now=before, stamp=date(2026, 8, 25), market="ph") is False


def test_is_due_on_manila_saturday_ingests_friday_us_session(tmp_path, monkeypatch):
    """Friday's US cash close (16:30 ET) is Saturday 05:30 PHT: the Saturday tick
    is what keeps the weekly Kronos run from finding Friday missing."""
    history_stamp = _ledger(tmp_path, monkeypatch)
    manila = ZoneInfo("Asia/Manila")
    now = datetime(2026, 11, 21, 5, 30, tzinfo=manila)
    assert now.astimezone(_NY).weekday() == 4
    assert is_due(now=now, stamp=date(2026, 11, 19)) is True
    # Friday evening with the median stamp already at Friday and no ledger entry:
    # nothing says the tail is still filling.
    assert is_due(now=now, stamp=date(2026, 11, 20)) is False
    # Manila Saturday night is the NY weekend; the weekly gate needs that tail,
    # so polling continues while the session is still gaining bars...
    history_stamp.record_attempt(date(2026, 11, 20), 412, covered=True, market="us")
    assert is_due(now=datetime(2026, 11, 21, 21, 0, tzinfo=manila), stamp=date(2026, 11, 20)) is True
    assert is_due(now=datetime(2026, 11, 22, 5, 30, tzinfo=manila), stamp=date(2026, 11, 20)) is True
    # ...and stops the moment a pass over it inserts nothing.
    history_stamp.record_attempt(date(2026, 11, 20), 0, covered=True, market="us")
    assert is_due(now=datetime(2026, 11, 21, 21, 0, tzinfo=manila), stamp=date(2026, 11, 20)) is False


def _ledger(tmp_path, monkeypatch):
    import data.history_stamp as history_stamp

    monkeypatch.setattr(history_stamp, "attempts_path", lambda: tmp_path / "attempts.json")
    return history_stamp


def test_session_still_filling_needs_progress_and_budget(tmp_path):
    import data.history_stamp as history_stamp

    path = tmp_path / "attempts.json"
    session = date(2026, 11, 23)
    assert session_still_filling(session, "us", path=path) is False  # no ledger yet
    history_stamp.record_attempt(session, 0, covered=True, market="us", path=path)
    assert session_still_filling(session, "us", path=path) is False  # inserted nothing
    history_stamp.record_attempt(session, 1870, covered=True, market="us", path=path)
    assert session_still_filling(session, "us", path=path) is True
    for _ in range(MAX_SESSION_RETRY_PASSES):
        history_stamp.record_attempt(session, 7, covered=True, market="us", path=path)
    assert session_still_filling(session, "us", path=path) is False  # budget spent
    # Another market's progress never keeps US polling alive.
    history_stamp.record_attempt(session, 9, covered=True, market="ph", path=path)
    assert session_still_filling(session, "us", path=path) is False


def test_is_due_keeps_polling_while_the_session_still_fills(tmp_path, monkeypatch):
    """A throttled evening flips the median stamp to the session while hundreds of
    fetchable symbols are still missing: polling must continue until a pass
    inserts nothing, instead of waiting for the next session's window."""
    history_stamp = _ledger(tmp_path, monkeypatch)
    session = date(2026, 11, 23)
    # Before the retry ledger exists, a current stamp still means "done".
    assert is_due(now=_et(2026, 11, 23, 22, 0), stamp=session) is False
    history_stamp.record_attempt(session, 1870, covered=True, market="us")
    assert is_due(now=_et(2026, 11, 23, 22, 0), stamp=session) is True
    history_stamp.record_attempt(session, 265, covered=True, market="us")
    assert is_due(now=_et(2026, 11, 23, 22, 30), stamp=session) is True
    # The pass that inserts nothing is the end of it.
    history_stamp.record_attempt(session, 0, covered=True, market="us")
    assert is_due(now=_et(2026, 11, 23, 23, 0), stamp=session) is False
    # A ledger about an older session can never resurrect a finished one.
    history_stamp.record_attempt(date(2026, 11, 20), 500, covered=True, market="us")
    assert is_due(now=_et(2026, 11, 23, 23, 15), stamp=session) is False
    # ...and the gates still win: no polling before the close.
    history_stamp.record_attempt(session, 500, covered=True, market="us")
    assert is_due(now=_et(2026, 11, 23, 10, 0), stamp=session) is False
    # On the weekend the same ledger keeps polling, because that is the only
    # window left to finish the session the weekly job needs.
    assert is_due(now=_et(2026, 11, 28, 22, 0), stamp=session) is True


def test_is_due_retry_budget_is_bounded(tmp_path, monkeypatch):
    history_stamp = _ledger(tmp_path, monkeypatch)
    session = date(2026, 11, 23)
    for _ in range(MAX_SESSION_RETRY_PASSES):
        history_stamp.record_attempt(session, 3, covered=True, market="us")
    # Every pass inserted bars, but the budget is spent: no endless all-night poll.
    assert is_due(now=_et(2026, 11, 23, 23, 0), stamp=session) is False
