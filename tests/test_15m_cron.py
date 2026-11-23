"""Unit checks for the 15m-bars crontab block and ET gate (no live crontab)."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from data.update_cron import MARKER_BEGIN as DB_MARKER_BEGIN
from data.update_cron import managed_block as db_block
from data.update_15m_cron import (
    MARKER_BEGIN,
    MARKER_END,
    _is_due,
    managed_block,
    merge_crontab,
)

_NY = ZoneInfo("America/New_York")


def test_block_installs_into_empty_crontab():
    block = managed_block(Path("/home/deploy/apps/trading"), "/venv/bin/python")
    new, changed = merge_crontab("", block)
    assert changed
    assert MARKER_BEGIN in new
    assert MARKER_END in new
    assert "CRON_TZ=" not in new
    assert "*/15 * * * 1-5" in new
    assert "flock -n -E 0" in new
    assert "python -m data.update_15m_cron" in new


def test_block_is_idempotent():
    block = managed_block(Path("/app"), "/venv/bin/python")
    first, _ = merge_crontab("", block)
    second, changed = merge_crontab(first, block)
    assert changed is False
    assert second.strip() == first.strip()


def test_block_coexists_with_update_db_block():
    existing = db_block(Path("/app"), "/venv/bin/python")
    block = managed_block(Path("/app"), "/venv/bin/python")
    new, changed = merge_crontab(existing, block)
    assert changed
    assert DB_MARKER_BEGIN in new
    assert MARKER_BEGIN in new
    assert new.count(MARKER_BEGIN) == 1


def test_block_replaces_its_own_existing_block():
    old = managed_block(Path("/old"), "/old/python")
    new_block = managed_block(Path("/new"), "/new/python")
    merged, changed = merge_crontab(old, new_block)
    assert changed
    assert "/new/python" in merged
    assert "/old/python" not in merged
    assert merged.count(MARKER_BEGIN) == 1


def _et(hour: int, minute: int = 0, *, day: int = 26) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=_NY)


def test_gate_window_boundaries():
    assert _is_due(_et(3, 59)) is False
    assert _is_due(_et(4, 0)) is True
    assert _is_due(_et(20, 59)) is True
    assert _is_due(_et(21, 0)) is False


def test_gate_rejects_weekend():
    # 2026-10-31 is a Saturday.
    assert _is_due(_et(12, 0, day=31)) is False
