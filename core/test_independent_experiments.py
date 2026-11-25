"""Acceptance tests for the independent experiment input and execution path."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.experiments.store import Conflict, ExperimentStore
from core.independent_experiments import cli, history
from core.independent_experiments.contracts import FrozenStream, RunInputs

FIXTURES = Path(__file__).parent / "fixtures" / "independent_experiments"
EARLY_CLOSE = date(2025, 11, 28)
AFTER_SESSIONS = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())


def quarters(day: date, *, market: str = "us") -> list[dict]:
    opening, closing = history.cash_bounds(market, day)
    return [{"ts": stamp, "date": day.isoformat(), "open": 100+i, "high": 104+i,
             "low": 97+i, "close": 103+i, "volume": 800+i}
            for i, stamp in enumerate(range(opening, closing, 900))]


def test_frozen_fixture_and_cli_without_network(monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        pytest.fail("Fixture execution attempted to open a network connection")

    monkeypatch.setattr("socket.socket", unavailable)
    fixture = FIXTURES / "input-v1.json"
    original = RunInputs.model_validate_json(fixture.read_bytes())
    assert RunInputs.model_validate_json(original.model_dump_json()) == original
    bar, = original.stream("15m").bars
    opening, closing = history.cash_bounds("us", EARLY_CLOSE)
    assert bar.opened_at == opening and bar.available_at == opening + 900 < closing
    assert bar.session_date == EARLY_CLOSE
    assert original.stream("1h").reason == "No 1h history supplied for SPY"
    with pytest.raises(ValidationError, match="frozen"):
        bar.close = 999
    with pytest.raises(ValidationError, match="frozen"):
        original.stream("15m").bars = ()

    def program(inputs, *, cancelled):
        assert inputs == original and not cancelled()
        return inputs.model_dump(mode="json")

    assert cli.main(program, ["--input", str(fixture)]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out) == original.model_dump(mode="json")
    assert output.err == ""
    assert cli.main(program, ["--input", "/no-such-experiment-input.json"]) == 2
    error = capsys.readouterr()
    assert error.out == "" and "Experiment failed:" in error.err


def test_native_intervals_exclude_extended_hours_missing_or_incomplete_constituents():
    normal = date(2025, 11, 26)
    rows = quarters(normal) + quarters(EARLY_CLOSE)
    for day in (normal, EARLY_CLOSE):
        sample = [row for row in rows if row["date"] == day.isoformat()]
        rows.extend([dict(sample[0], ts=sample[0]["ts"]-900),
                     dict(sample[-1], ts=sample[-1]["ts"]+900)])
    rows.pop(2)
    native = history.intraday_stream(rows, normal, EARLY_CLOSE, now=AFTER_SESSIONS, symbol="SPY")
    assert len(native.bars) == 26+14-1 and native.missing_bars == 1
    one_hour = history.aggregate(native, "1h", normal, EARLY_CLOSE, now=AFTER_SESSIONS)
    assert one_hour.missing_bars == 1
    assert [bar.session_date for bar in one_hour.bars].count(EARLY_CLOSE) == 3
    assert [bar.session_date for bar in one_hour.bars].count(normal) == 5
    first = one_hour.bars[0]
    assert (first.open, first.high, first.low, first.close, first.volume) == (104, 111, 101, 110, 3222)
    four_hour = history.aggregate(native, "4h", normal, EARLY_CLOSE, now=AFTER_SESSIONS)
    assert not four_hour.bars and four_hour.missing_bars == 1
    complete = history.intraday_stream(quarters(normal), normal, normal, now=AFTER_SESSIONS, symbol="SPY")
    full, = history.aggregate(complete, "4h", normal, normal, now=AFTER_SESSIONS).bars
    assert (full.open, full.high, full.low, full.close, full.volume) == (100, 119, 97, 118, 12920)
    assert full.closed_at == full.opened_at + 4*3600
    forming = history.intraday_stream(quarters(normal), normal, normal, now=full.closed_at-1, symbol="SPY")
    assert len(forming.bars) == 15
    assert history.aggregate(forming, "4h", normal, normal, now=full.closed_at-1).bars == ()


def test_cash_bounds_dst_and_daily_reference():
    friday, monday = date(2025, 3, 7), date(2025, 3, 10)
    opening_friday, _ = history.cash_bounds("us", friday)
    opening_monday, _ = history.cash_bounds("us", monday)
    assert datetime.fromtimestamp(opening_friday, timezone.utc).hour == 14
    assert datetime.fromtimestamp(opening_monday, timezone.utc).hour == 13
    assert history.cash_bounds("us", date(2025, 11, 27)) is None
    opening, closing = history.cash_bounds("us", EARLY_CLOSE)
    assert closing-opening == 3*3600 + 1800
    daily, = history.daily_stream([dict(quarters(EARLY_CLOSE)[0], ts=999)], "us").bars
    assert (daily.opened_at, daily.available_at) == (opening, closing)


def test_history_readers_distinguish_unavailable_markets(monkeypatch):
    def read(symbol, *, after_ts, market):
        assert (symbol, after_ts, market) == ("SPY", quarters(EARLY_CLOSE)[0]["ts"]-1, "us")
        return quarters(EARLY_CLOSE)

    monkeypatch.setattr("data.history.local_history_backfill_enabled", lambda: True)
    monkeypatch.setattr("data.db.load_15m_ohlcv_rows", read)
    valid = history.read_quarters("SPY", "us", EARLY_CLOSE, EARLY_CLOSE, now=AFTER_SESSIONS)
    assert len(valid.bars) == 14
    ph = history.read_quarters("BDO.PS", "ph", EARLY_CLOSE, EARLY_CLOSE, now=AFTER_SESSIONS)
    assert not ph.bars and "BDO.PS" in ph.reason
    monkeypatch.setattr("data.history.local_history_backfill_enabled", lambda: False)
    remote = history.read_quarters("SPY", "us", EARLY_CLOSE, EARLY_CLOSE, now=AFTER_SESSIONS)
    assert not remote.bars and "history owner" in remote.reason


def test_frozen_stream_round_trip_digest_and_write_fence(tmp_path):
    store = ExperimentStore(tmp_path)
    batch, created = store.create({"idempotency_key": "test-stream"}, [])
    assert created
    assert store.frozen_stream(batch, "SPY", "15m") is None
    store.heartbeat(batch, "loading", {})
    stream = history.intraday_stream(quarters(EARLY_CLOSE), EARLY_CLOSE, EARLY_CLOSE,
                                     now=AFTER_SESSIONS, symbol="SPY")
    digest = store.save_stream(batch, "SPY", stream)
    assert store.save_stream(batch, "SPY", stream) == digest
    assert store.frozen_stream(batch, "SPY", "15m", expected_digest=digest) == stream
    with pytest.raises(ValueError, match="digest"):
        store.frozen_stream(batch, "SPY", "15m", expected_digest="mismatch")
    with pytest.raises(Conflict, match="Cannot save"):
        store.save_stream(batch, "SPY", FrozenStream(interval="15m"))
    store.cancel(batch)
    with pytest.raises(Conflict, match="Cannot save"):
        store.save_stream(batch, "SPY", FrozenStream(interval="1h"))
