"""Unit checks for data.update last-session targeting."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from data.update import _last_trading_date

_NY = ZoneInfo("America/New_York")


def test_monday_morning_targets_friday():
    now = datetime(2026, 8, 24, 6, 42, tzinfo=_NY)
    assert _last_trading_date(now).isoformat() == "2026-08-21"


def test_friday_afternoon_before_close_targets_thursday():
    now = datetime(2026, 8, 21, 15, 59, tzinfo=_NY)
    assert _last_trading_date(now).isoformat() == "2026-08-20"


def test_friday_after_close_targets_friday():
    now = datetime(2026, 8, 21, 16, 0, tzinfo=_NY)
    assert _last_trading_date(now).isoformat() == "2026-08-21"


def test_saturday_targets_friday():
    now = datetime(2026, 8, 22, 12, 0, tzinfo=_NY)
    assert _last_trading_date(now).isoformat() == "2026-08-21"


def test_ph_after_close_targets_that_day():
    manila = ZoneInfo("Asia/Manila")
    now = datetime(2026, 8, 26, 15, 30, tzinfo=manila)
    assert _last_trading_date(now, "ph").isoformat() == "2026-08-26"


def test_ph_before_close_targets_prior_session():
    manila = ZoneInfo("Asia/Manila")
    now = datetime(2026, 8, 26, 10, 0, tzinfo=manila)
    assert _last_trading_date(now, "ph").isoformat() == "2026-08-25"


class _FakeConn:
    def commit(self):
        pass

    def close(self):
        pass


def _wire_run(monkeypatch, tmp_path, *, inserted_by_market):
    import data.history_stamp as history_stamp
    import data.update as update

    monkeypatch.setattr(update.db, "get_conn", lambda: _FakeConn())
    monkeypatch.setattr(update.db, "ensure_schema", lambda conn: None)
    monkeypatch.setattr(
        update.db,
        "all_symbols",
        lambda conn: [{"symbol": "AAPL", "market": "us", "last_bar_ts": 0}],
    )
    monkeypatch.setattr(
        update.db,
        "median_last_bar_date",
        lambda conn, market=None: last_us if market == "us" else last_ph,
    )
    monkeypatch.setattr(
        update,
        "_fetch_fallback",
        lambda conn, symbols, fetch_limit=None: (
            2,
            sum(inserted_by_market.values()),
            inserted_by_market,
        ),
    )
    monkeypatch.setattr(history_stamp, "attempts_path", lambda: tmp_path / "attempts.json")
    monkeypatch.setattr(
        history_stamp, "stamp_path", lambda market="us": tmp_path / f"{market}.txt"
    )
    return update, history_stamp


last_us = _last_trading_date(market="us")
last_ph = _last_trading_date(market="ph")


def test_run_update_records_the_retry_ledger(tmp_path, monkeypatch):
    """The ledger is what lets the cron keep polling a session whose median stamp
    already flipped: it has to carry the last pass's insert count."""
    update, history_stamp = _wire_run(
        monkeypatch, tmp_path, inserted_by_market={"us": 265, "ph": 4}
    )
    update.run_update()

    us = history_stamp.read_attempt("us", path=tmp_path / "attempts.json")
    ph = history_stamp.read_attempt("ph", path=tmp_path / "attempts.json")
    assert (us.session, us.passes, us.inserted) == (last_us, 1, 265)
    assert (ph.session, ph.passes, ph.inserted) == (last_ph, 1, 4)
    assert (tmp_path / "us.txt").read_text().strip() == last_us.isoformat()


def test_run_update_ledger_counts_passes_before_the_median_flips(tmp_path, monkeypatch):
    update, history_stamp = _wire_run(
        monkeypatch, tmp_path, inserted_by_market={"us": 8300, "ph": 0}
    )
    history_stamp.write_stamp(last_us - timedelta(days=1), market="us")  # median behind
    update.run_update(fetch=False)

    # A no-fetch pass tells us nothing about provider progress, so it leaves the
    # retry budget untouched — otherwise it would cancel the cron's polling.
    assert history_stamp.read_attempt("us", path=tmp_path / "attempts.json") is None


def test_run_update_capped_pass_leaves_the_ledger_alone(tmp_path, monkeypatch):
    update, history_stamp = _wire_run(
        monkeypatch, tmp_path, inserted_by_market={"us": 0, "ph": 0}
    )
    update.run_update(fetch_limit=3)

    # Same reasoning as --no-fetch: a 3-symbol probe must not record "inserted 0"
    # and thereby declare the evening's retry work finished.
    assert history_stamp.read_attempt("us", path=tmp_path / "attempts.json") is None


def test_run_update_records_progress_before_coverage(tmp_path, monkeypatch):
    """A pass that is still filling the session in for the first time records its
    progress without spending retry budget (passes stay 0 until the stamp lands)."""
    update, history_stamp = _wire_run(
        monkeypatch, tmp_path, inserted_by_market={"us": 300, "ph": 0}
    )
    stale = last_us - timedelta(days=3)
    monkeypatch.setattr(
        update.db,
        "median_last_bar_date",
        lambda conn, market=None: stale if market == "us" else None,
    )
    update.run_update()

    us = history_stamp.read_attempt("us", path=tmp_path / "attempts.json")
    assert (us.session, us.passes, us.inserted) == (last_us, 0, 300)
