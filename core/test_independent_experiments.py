"""Acceptance tests for the independent experiment input and execution path."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.experiments.store import Conflict, ExperimentStore
from core.independent_experiments import cli, history
from core.independent_experiments.contracts import FrozenStream, Interval, RunInputs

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
    hours = history.aggregate(complete, "1h", normal, normal, now=AFTER_SESSIONS).bars
    nested = tuple(hour for hour in hours if full.opened_at <= hour.opened_at < full.closed_at)
    assert [hour.opened_at for hour in nested] == list(range(full.opened_at, full.closed_at, 3600))
    assert nested[-1].closed_at == full.closed_at
    assert (nested[0].open, max(hour.high for hour in nested),
            min(hour.low for hour in nested), nested[-1].close) == (full.open, full.high, full.low, full.close)
    assert max(hour.available_at for hour in nested) == full.available_at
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


def fixture_inputs(number: str) -> RunInputs:
    return RunInputs.model_validate_json((FIXTURES / f"{number}.json").read_bytes())


def raw_daily(inputs: RunInputs) -> list[dict]:
    return [{"ts": bar.opened_at, "date": str(bar.session_date), "interval": "1d", **{
        key: getattr(bar, key) for key in history.CANDLE_FIELDS
    }} for bar in inputs.stream("1d").bars]


def test_406_poster_and_replay():
    import numpy as np

    from core.independent_experiments import exp_406_ema_panels as program

    inputs = fixture_inputs("406")
    output = program.run(inputs, cancelled=lambda: False)
    result = output["custom_chart"]
    names = ["ema-10-50", "ema-8-21", "ema-10-50-or-100", "ema-20-50"]
    assert [panel["id"] for panel in result["panels"]] == names
    panels = {panel["id"]: panel for panel in result["panels"]}
    assert [series["name"] for series in panels[names[2]]["lines"]] == ["EMA 10", "EMA 50", "EMA 100"]
    assert [series["color"] for series in panels[names[2]]["lines"]] == ["#3366ff", "#ffe85d", "#ff244e"]
    assert program._cross(np.array([1., 2., 2., 3.]), np.array([1., 1., 2., 2.])).tolist() == [False, True, False, True]
    entry = next(row for row in output["signals"] if row["date"] == str(inputs.start_date))
    assert entry["variant"] == names[2] and entry["status"] == "entry-queued"
    assert entry["evidence"]["price_above_100"] and not entry["evidence"]["crossed_up"]
    first_visible_index = next(i for i, bar in enumerate(inputs.stream("1d").bars) if inputs.includes(bar))
    first = inputs.stream("1d").bars[first_visible_index]
    assert panels[names[2]]["lines"][0]["data"][0]["value"] == pytest.approx(130 - 30*(9/11)**3)
    assert entry["first_known_at"] == first.closed_at
    assert all(not any(marker["time"] == first.opened_at for marker in panels[name]["markers"])
               for name in names if name != names[2])
    trades = [trade for trade in output["trades"] if trade["variant"] == names[2]]
    gap = trades[0]
    closed, = [trade for trade in trades if trade["exit_reason"] == "signal-next-open"]
    wick = next(trade for trade in trades if trade["exit_reference_price"] == trade["stop_loss"])
    assert gap["signal_time"] == entry["first_known_at"] < gap["entry_time"]
    bars_by_day = {str(bar.session_date): bar for bar in inputs.stream("1d").bars}
    gap_bar = bars_by_day[gap["exit_date"]]
    assert gap["exit_reason"] == wick["exit_reason"] == "stop-loss"
    assert gap["exit_reference_price"] == gap_bar.open < gap["stop_loss"]
    assert gap["exit_time"] == gap["exit_trigger"]["first_known_at"] == gap_bar.opened_at
    wick_bar = bars_by_day[wick["exit_date"]]
    assert wick["exit_reference_price"] == wick["stop_loss"] < wick_bar.open
    assert wick["exit_time"] == wick_bar.closed_at
    assert wick["exit_trigger"]["first_known_at"] == wick_bar.available_at
    assert all(trade["stop_loss"] == pytest.approx(trade["entry_price"] * .97) for trade in output["trades"])
    assert output["evidence"]["execution"]["stop_loss_pct"] == .03
    assert closed["exit_trigger"]["crossed_down"] and closed["exit_trigger"]["price_above_100"]
    assert closed["exit_trigger"]["first_known_at"] < closed["exit_time"]
    assert any(row["variant"] == names[2] and row["status"] == "suppressed" for row in output["signals"])
    comparison = [row for row in output["signals"] if row["variant"] == program.FILTERED_PANEL]
    assert comparison and all(row["evidence"]["crossed_up"] and row["evidence"]["price_above_100"]
                              for row in comparison if row["status"] == "entry-queued")
    reentry, = [row for row in output["signals"] if row["variant"] == names[2]
                and row["status"] == "entry-queued" and row["date"] == closed["exit_date"]]
    assert reentry["evidence"]["price_above_100"] and not reentry["evidence"]["crossed_up"]
    assert closed["exit_time"] < reentry["first_known_at"]
    for fill in [row for row in output["logs"] if row["status"] == "filled"]:
        assert fill["first_known_at"] == fill["timestamp"] == fill["time"]


def test_406_crosses_are_independent_and_or_accepts_cross_below_ema100():
    import numpy as np

    from core.independent_experiments.exp_406_ema_panels import _panels

    close = np.array([100., 100., 100., 100., 110., 110.])
    averages = {
        8: np.array([101., 102., 100., 100., 100., 100.]),
        10: np.array([101., 102., 102., 100., 100., 100.]),
        20: np.array([101., 101., 101., 102., 102., 100.]),
        21: np.full(6, 101.),
        50: np.full(6, 101.),
        100: np.full(6, 105.),
    }
    assert {panel.name: (np.flatnonzero(panel.entry).tolist(), np.flatnonzero(panel.exit).tolist())
            for panel in _panels(close, averages)} == {
        "ema-10-50": ([1], [3]),
        "ema-8-21": ([1], [2]),
        "ema-10-50-or-100": ([1, 4, 5], [3]),
        "ema-20-50": ([3], [5]),
    }


def test_406_cli_direct_selected_and_all_share_result(tmp_path, monkeypatch):
    from core.experiments import adapters, replay
    from core.experiments.contracts import BatchRequest
    from core.experiments.service import ExperimentService
    from core.independent_experiments import exp_406_ema_panels as program
    from core.independent_experiments.contracts import canonical_json

    inputs = fixture_inputs("406")
    original = replay.variants
    ordinary = []

    def legacy(number, frame):
        assert number != 406, "406 must not use numeric dispatch"
        ordinary.append(number)
        return original(number, frame)

    monkeypatch.setattr(replay, "variants", legacy)
    monkeypatch.setattr(adapters, "variants", legacy)
    store = ExperimentStore(tmp_path)
    service = ExperimentService(store, enumerate_symbols=lambda *_: [inputs.symbol], loader=lambda *_: raw_daily(inputs))
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date, symbols=[inputs.symbol],
                           source_ids=[program.SOURCE_ID], idempotency_key="selected")
    direct = _assert_cli_parity(program, "406")
    selected = service.submit(request, background=False)
    assert selected["state"] == "completed"
    assert not ordinary
    assert canonical_json(store.result(selected["id"], program.SOURCE_ID, inputs.symbol)) == direct
    mixed = service.submit(request.model_copy(update={"source_ids": [], "idempotency_key": "mixed"}), background=False)
    assert mixed["state"] == "completed-with-blockers"
    assert len([source for source in mixed["sources"] if source["id"] == program.SOURCE_ID]) == 1
    assert 40 in ordinary
    assert canonical_json(store.result(mixed["id"], program.SOURCE_ID, inputs.symbol)) == direct
    assert store.frozen_stream(mixed["id"], inputs.symbol, "1d") == inputs.stream("1d")


def test_406_last_bar_decision_remains_unfilled_and_warmup_is_explicit():
    from core.independent_experiments.exp_406_ema_panels import run

    fixture = fixture_inputs("406")
    end = fixture.start_date
    stream = fixture.stream("1d").through(end, fixture.session_tz)
    prefix = fixture.model_copy(update={"end_date": end, "streams": (stream,)})
    result = run(prefix, cancelled=lambda: False)
    assert any(row["status"] == "entry-queued" for row in result["signals"])
    assert not result["trades"] and not result["positions"]
    assert any(row["status"] == "unfilled" for row in result["logs"])
    shallow = stream.model_copy(update={"bars": stream.bars[-20:]})
    result = run(prefix.model_copy(update={"streams": (shallow,)}), cancelled=lambda: False)
    assert result["custom_chart"]
    assert not result["signals"] and result["performance"] is None
    assert {variant["status"] for variant in result["variants"].values()} == {"insufficient-history"}


def _assert_cli_parity(module, number):
    import os
    import subprocess
    import sys
    from tempfile import TemporaryDirectory

    from core.independent_experiments.contracts import canonical_json

    inputs = fixture_inputs(number)
    expected = canonical_json(module.run(inputs, cancelled=lambda: False))
    command = [sys.executable, "-m", module.__name__, "--input", str(FIXTURES / f"{number}.json")]
    with TemporaryDirectory(prefix="experiment-cli-") as working:
        completed = subprocess.run(command, check=True, text=True, capture_output=True, cwd=working,
                                   env={"PATH": os.defpath, "PYTHONPATH": str(FIXTURES.parents[2])})
    assert completed.stderr == "" and completed.stdout.strip() == expected
    return expected


def _change_bar(inputs, interval, opened_at, **changes):
    stream = inputs.stream(interval)
    bars = tuple(type(bar).model_validate({**bar.model_dump(), **changes})
                 if bar.opened_at == opened_at else bar for bar in stream.bars)
    edited = stream.model_copy(update={"bars": bars})
    return inputs.model_copy(update={"streams": tuple(edited if s.interval == interval else s for s in inputs.streams)})


def test_110_pine_signals():
    from core.independent_experiments import exp_110_prior_day_box as program

    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    # Upper-edge shooting stars: small body, long upper wick, short lower wick.
    inputs = _change_bar(inputs, "15m", opening, open=121, high=125, low=119.3, close=120)
    inputs = _change_bar(inputs, "15m", opening + 900, open=120, high=125, low=118.3, close=119)
    output = program.run(inputs, cancelled=lambda: False)
    signals = output["signals"]
    assert [(row["time"], row["action"]) for row in signals[:2]] == [(opening, "SELL"), (opening + 900, "SELL")]
    assert signals[0]["evidence"]["volume_sma20"] == pytest.approx((19 * 90 + 91) / 20)
    assert signals[0]["first_known_at"] == opening + 900
    variant = output["variants"]["daily-range-reversal"]
    assert variant["kind"] == "trades" and variant["status"] == "completed"
    # The session opened outside yesterday's range. Its raw Pine markers still appear.
    assert not output["trades"] and variant["funnel"]["raw"] == 0
    panel, = output["custom_chart"]["panels"]
    assert panel["midpoint_style"] == "dashed" and panel["daily_pairs"]["continuous_box"]
    assert panel["markers"][0]["text"] == "Bearish Reversal"
    assert panel["daily_pairs"]["snapshots"][0]["developing"]["close"] == 120
    equal = program.run(_change_bar(inputs, "15m", opening, volume=90), cancelled=lambda: False)
    assert all(row["time"] != opening for row in equal["signals"])
    _assert_cli_parity(program, "110")


def test_110_pine_patterns():
    from core.independent_experiments.exp_110_prior_day_box import _patterns

    base = fixture_inputs("110").stream("15m").bars[0]

    def bar(o, h, l, c):
        return base.model_copy(update={"open": o, "high": h, "low": l, "close": c})

    assert _patterns(bar(100, 103, 99, 103), None, None) == ([], [])
    assert _patterns(bar(102, 103, 96, 103), None, None) == ([], [])
    assert _patterns(bar(102, 110, 90, 103), None, None) == ([], ["shooting-star"])
    assert _patterns(bar(98, 104, 98, 98), None, None) == ([], ["shooting-star"])
    prev, earlier = bar(100, 103, 98, 102), bar(101, 102, 99, 100)
    assert _patterns(bar(103, 104, 100, 104), prev, earlier) == (["three-bar-bull"], [])
    assert _patterns(bar(98, 98, 96, 97), prev, earlier) == ([], ["three-bar-bear"])
    assert _patterns(bar(102.5, 104, 101.5, 102.5), prev, earlier) == ([], ["shooting-star"])


@pytest.fixture
def program(number):
    from core.independent_experiments import exp_056_rolling_z, exp_145_z_trend

    return {"056": exp_056_rolling_z, "145": exp_145_z_trend}[number]


@pytest.mark.parametrize("number", ["056", "145"])
def test_z_population_reversion_and_causality(number, program):
    inputs = fixture_inputs(number)
    output = program.run(inputs, cancelled=lambda: False)
    rows = output["custom_chart"]["panels"][0]["oscillator"]["table"]["rows"]
    flat, = [row for row in rows if row["time"] == inputs.stream("4h").bars[49].opened_at]
    spike, = [row for row in rows if row["time"] == inputs.stream("4h").bars[50].opened_at]
    assert not rows[0]["ready"]
    assert flat["ready"] and flat["readings"]["raw_z"] == flat["readings"]["z"] == 0
    assert spike["readings"]["raw_z"] == pytest.approx(7)
    assert spike["readings"]["z"] == pytest.approx(3.5)
    assert spike["metrics"][1]["value"] == pytest.approx(3.5)
    histogram = output["custom_chart"]["panels"][0]["oscillator"]["histogram"]["data"]
    spike_column, = [point["value"] for point in histogram if point["time"] == spike["time"]]
    assert spike_column == pytest.approx(10.5 if number == "056" else 3.5)
    contexts = {r["variant"]: r for r in output["signals"]}
    short = contexts["z-reversion-short"]["evidence"]
    long = contexts["z-reversion-long"]["evidence"]
    assert short["z"] > 2 and short["momentum"] < 0
    assert long["z"] < -2 and long["momentum"] > 0
    position, = output["positions"]
    assert position["variant"] == "z-reversion-long" and position["entry_time"] >= position["signal_time"]
    borrowed = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    trade, = program.run(borrowed, cancelled=lambda: False)["trades"]
    assert trade["variant"] == "z-reversion-short" and trade["entry_time"] < trade["exit_time"]
    assert trade["exit_trigger"]["z_exit"] == "zero-objective" and trade["exit_trigger"]["trigger_z"] == 0
    assert trade["exit_trigger"]["z"] < 0 and trade["exit_time"] >= trade["exit_trigger"]["first_known_at"]
    last = inputs.stream("4h").bars[-1]
    future = _change_bar(inputs, "4h", last.opened_at, close=last.low)
    updated = program.run(future, cancelled=lambda: False)["custom_chart"]["panels"][0]["oscillator"]["table"]["rows"]
    assert updated[:-1] == rows[:-1]
    _assert_cli_parity(program, number)


@pytest.mark.parametrize("number", ["056", "145"])
def test_z_divergence_waits_for_pivot_confirmation(number, program):
    run = program.run
    inputs = fixture_inputs(number)
    bars = inputs.stream("4h").bars
    inputs = _change_bar(inputs, "4h", bars[51].opened_at, high=112)
    inputs = _change_bar(inputs, "4h", bars[54].opened_at, high=113)
    inputs = _change_bar(inputs, "4h", bars[66].opened_at, low=84)
    output = run(inputs, cancelled=lambda: False)
    guides = output["custom_chart"]["panels"][0]["guides"]
    high = next(guide for guide in guides if guide["kind"] == "highs")
    low = next(guide for guide in guides if guide["kind"] == "lows")
    for guide, indices, side in ((high, (51, 54), 1), (low, (63, 66), -1)):
        first, last = indices
        assert [anchor["time"] for anchor in guide["price"]] == [bars[first].opened_at, bars[last].opened_at]
        assert [anchor["time"] for anchor in guide["z"]] == [bars[first].opened_at, bars[last].opened_at]
        assert side * (guide["price"][1]["value"] - guide["price"][0]["value"]) > 0
        assert side * (guide["z"][1]["value"] - guide["z"][0]["value"]) < 0
        assert guide["first_known_at"] == bars[last + 1].available_at
        assert any(row["action"] == "OBSERVE" and row["evidence"] == guide for row in output["logs"])
        end = bars[last].session_date
        prefix = inputs.model_copy(update={"end_date": end,
            "streams": tuple(stream.through(end, inputs.session_tz) for stream in inputs.streams)})
        earlier_guides = run(prefix, cancelled=lambda: False)["custom_chart"]["panels"][0]["guides"]
        assert all(item["price"][-1]["time"] != bars[last].opened_at for item in earlier_guides)


def _assert_optional_momentum_confirmation(inputs, run):
    bars = inputs.stream("4h").bars
    inputs = _change_bar(inputs, "4h", bars[51].opened_at, high=112)
    inputs = _change_bar(inputs, "4h", bars[54].opened_at, high=116, close=114)
    inputs = _change_bar(inputs, "4h", bars[66].opened_at, low=80, close=85)
    output = run(inputs, cancelled=lambda: False)
    panel = output["custom_chart"]["panels"][0]
    readings = {row["time"]: row["readings"] for row in panel["oscillator"]["table"]["rows"]}
    for index in (54, 66):
        guide, = [g for g in panel["guides"] if g["price"][-1]["time"] == bars[index].opened_at]
        assert guide["momentum"] == [
            {"time": anchor["time"], "value": readings[anchor["time"]]["momentum"]}
            for anchor in guide["price"]
        ]
        assert guide["momentum_confirms"] is True

    changed = _change_bar(inputs, "4h", bars[54].opened_at, close=110)
    guides = run(changed, cancelled=lambda: False)["custom_chart"]["panels"][0]["guides"]
    assert next(g for g in guides if g["kind"] == "highs")["momentum_confirms"] is False


def test_056_divergence_records_optional_momentum_confirmation():
    from core.independent_experiments.exp_056_rolling_z import run

    _assert_optional_momentum_confirmation(fixture_inputs("056"), run)


def test_056_video_readings_and_exact_z_exits():
    from dataclasses import replace

    from core.independent_experiments import exp_056_rolling_z as exp
    from core.independent_experiments.output import result
    from core.independent_experiments.z_math import rolling_scores

    inputs = fixture_inputs("056")
    inputs = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    settings = exp.PRESETS["baseline"]
    points = rolling_scores(inputs.stream("4h").bars[:50], settings, lambda: False)
    hours = []
    # Feed displayed oscillator readings to the decision layer. The source OHLC tape is unavailable.
    scores = [2.04, 2.07, 2.08, 2.12, 2.06, 2.0, 0.0, -2.53, -2.23, -2.14, -2.5, -2.0, 1.35, 2.0, 2.25]
    bars = inputs.stream("4h").bars[50:50 + len(scores)]
    hourly = {bar.closed_at: bar for bar in inputs.stream("1h").bars}
    for index, (bar, z) in enumerate(zip(bars, scores, strict=True)):
        prev = points[-1]
        momentum = z - prev.z
        candle = bar.model_copy(update={"open": 100., "high": 101., "low": 99., "close": 100.})
        point = replace(prev, bar=candle, z=z, momentum=momentum, acceleration=momentum - prev.momentum)
        points.append(point)
        if index >= len(bars) - 3:
            hours.append(replace(point, bar=hourly[bar.closed_at], z=2.43))

    for index, momentum, change in ((4, -.06, -.10), (9, .09, -.21)):
        point = points[50 + index]
        assert (point.momentum, point.acceleration) == pytest.approx((momentum, change))
    output = result(inputs, exp.SOURCE, exp.REQUIREMENTS, (), ())
    exp._trade_rules(inputs, output, points, hours, settings, lambda: False)
    entries = [(s["variant"], s["time"]) for s in output["signals"] if s["status"] == "entry-queued"]
    assert ("z-trend", bars[-1].opened_at) in entries
    # The bar before the highlighted long already qualified. No repeat entry on the pictured bar.
    assert {(name, t) for name, t in entries if "reversion" in name} == {
        ("z-reversion-long", bars[8].opened_at), ("z-reversion-short", bars[4].opened_at)}
    trades = {trade["variant"]: trade for trade in output["trades"]}
    for name, index, trigger, level in (("z-reversion-short", 6, "zero-objective", 0),
                                         ("z-reversion-long", 10, "adverse-boundary", -2.5)):
        trade = trades[name]
        assert trade["exit_trigger"]["z_exit"] == trigger
        assert trade["exit_trigger"]["z"] == trade["exit_trigger"]["trigger_z"] == level
        assert trade["exit_trigger"]["first_known_at"] == bars[index].available_at
        assert trade["exit_time"] == bars[index + 1].opened_at
    aligned, = [row for row in output["logs"] if row["status"] == "aligned-extremes"]
    assert aligned["evidence"]["z_4h"] == 2.25 and aligned["evidence"]["z_1h"] == 2.43


def test_056_alignment_chart_contains_the_completed_four_hour_reference_before_sample():
    from core.independent_experiments.exp_056_rolling_z import run

    inputs = fixture_inputs("056")
    prior, first = inputs.stream("4h").bars[50:52]
    inputs = inputs.model_copy(update={"start_date": first.session_date})
    output = run(inputs, cancelled=lambda: False)
    observation = next(row for row in output["logs"] if row["status"] == "aligned-extremes")
    evidence = observation["evidence"]
    assert prior.available_at <= observation["first_known_at"] < first.available_at
    assert evidence["4h_time"] == prior.opened_at and evidence["4h_first_known_at"] == prior.available_at
    chart = output["custom_chart"]
    assert prior.opened_at in {bar["time"] for bar in chart["candles"]["4h"]}
    table = chart["panels"][0]["oscillator"]["table"]["rows"]
    reference, = [row for row in table if row["time"] == prior.opened_at]
    assert reference["readings"]["z"] == evidence["z_4h"] > evidence["extreme_z"]
    assert all(signal["date"] >= str(first.session_date) for signal in output["signals"])


@pytest.mark.parametrize("borrow_rate", [0.0, 0.12])
def test_056_batch_charges_requested_short_borrow(borrow_rate):
    from core.experiments.catalog import catalog
    from core.experiments.contracts import BatchRequest
    from core.independent_experiments.invocation import invoke

    inputs = fixture_inputs("056")
    source = next(s for s in catalog() if s["number"] == 56)
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date, short_policy="assume-borrow",
                           borrow_rate=borrow_rate, idempotency_key="056-borrow")
    output = invoke(source, inputs.symbol, inputs.streams, request, cancelled=lambda: False)
    assert output["evidence"]["execution"]["borrow_rate"] == borrow_rate
    short, = [trade for trade in output["trades"] if trade["variant"] == "z-reversion-short"]
    days = (date.fromisoformat(short["exit_date"]) - date.fromisoformat(short["entry_date"])).days
    assert days > 0
    assert short["borrow_fee"] == pytest.approx(short["qty"] * short["entry_price"] * days * borrow_rate / 365)


def test_056_reports_why_all_qualifying_entries_were_ineligible():
    from core.independent_experiments.exp_056_rolling_z import run

    inputs = fixture_inputs("056")
    for signal in run(inputs, cancelled=lambda: False)["signals"]:
        inputs = _change_bar(inputs, "4h", signal["time"], volume=0)
    output = run(inputs, cancelled=lambda: False)
    assert {s["action"] for s in output["signals"]} == {"BUY", "SELL"}
    assert output["coverage"]["reason"] == "All qualifying entries were ineligible. No reported signal-bar trades."


def test_145_divergence_records_optional_momentum_confirmation():
    from core.independent_experiments.exp_145_z_trend import run

    _assert_optional_momentum_confirmation(fixture_inputs("145"), run)


@pytest.mark.parametrize("number", ["056", "145"])
def test_z_single_green_column_after_decline_does_not_qualify_trend(number, program):
    run = program.run
    inputs = fixture_inputs(number)
    bar = inputs.stream("4h").bars[53]
    inputs = _change_bar(inputs, "4h", bar.opened_at, close=114, high=115)
    output = run(inputs, cancelled=lambda: False)
    assert not any(row["variant"] == "z-trend" for row in output["signals"])


@pytest.mark.parametrize("number", ["056", "145"])
def test_z_trend_and_adverse_reversion_exit_use_completed_z(number, program):
    run = program.run
    inputs = fixture_inputs(number)
    bars = inputs.stream("4h").bars
    trend_tape = _change_bar(inputs, "4h", bars[52].opened_at, close=114, high=115)
    trend, = [row for row in run(trend_tape, cancelled=lambda: False)["signals"]
              if row["variant"] == "z-trend" and row["status"] == "entry-queued"]
    assert trend["evidence"]["bars_above_one"] == 3 and trend["evidence"]["momentum"] > 0
    assert trend["first_known_at"] == bars[52].available_at

    adverse_tape = _change_bar(inputs, "4h", bars[58].opened_at, close=124, high=125)
    adverse_tape = adverse_tape.model_copy(update={"execution": inputs.execution.model_copy(update={
        "short_policy": "assume-borrow",
    })})
    price_stop, = [trade for trade in run(adverse_tape, cancelled=lambda: False)["trades"]
                   if trade["variant"] == "z-reversion-short"]
    assert price_stop["exit_reason"] == "stop-loss"
    assert price_stop["exit_reference_price"] == price_stop["stop_loss"]
    assert price_stop["stop_loss"] == pytest.approx(price_stop["entry_price"] * 1.03)
    assert price_stop["exit_time"] == bars[58].closed_at

    # Compress the price moves to test the same Z scores without touching the price stop.
    stream = adverse_tape.stream("4h")
    compressed = stream.model_copy(update={"bars": tuple(
        bar.model_copy(update={field: 100 + (getattr(bar, field) - 100) / 10
                               for field in ("open", "high", "low", "close")})
        for bar in stream.bars
    )})
    calm_tape = adverse_tape.model_copy(update={"streams": tuple(
        compressed if item.interval == "4h" else item for item in adverse_tape.streams
    )})
    stopped, = [trade for trade in run(calm_tape, cancelled=lambda: False)["trades"]
                if trade["variant"] == "z-reversion-short"]
    trigger = stopped["exit_trigger"]
    assert trigger["z_exit"] == "adverse-boundary" and trigger["z"] >= trigger["trigger_z"] == 2.5
    assert trigger["first_known_at"] == bars[58].available_at and stopped["exit_time"] == bars[59].opened_at


@pytest.mark.parametrize(("preset", "lookback", "extreme"), [
    ("baseline", 50, 2), ("major-fx", 60, 1.8), ("crypto", 30, 2.5),
    ("gold", 40, 2), ("spy-qqq", 50, 1.6),
])
@pytest.mark.parametrize("number", ["056", "145"])
def test_z_presets_apply_to_the_indicator_and_chart(number, program, preset, lookback, extreme):
    run = program.run
    inputs = fixture_inputs(number).model_copy(update={"preset": preset})
    output = run(inputs, cancelled=lambda: False)
    assert output["evidence"]["preset"] == preset
    assert output["evidence"]["settings"] == {"lookback": lookback, "smoothing": 3, "extreme": extreme}
    bands = output["custom_chart"]["panels"][0]["oscillator"]["bands"]
    assert (bands["lower"], bands["upper"]) == (-extreme, extreme)


@pytest.mark.parametrize("number", ["056", "145"])
def test_z_confluence_uses_completed_frames(number, program):
    inputs = fixture_inputs(number)
    output = program.run(inputs, cancelled=lambda: False)
    confluence = [row for row in output["logs"] if row["status"] == "aligned-extremes"]
    assert confluence
    assert all(row["first_known_at"] >= row["evidence"]["4h_first_known_at"] for row in confluence)
    first = confluence[0]
    without = inputs.model_copy(update={"streams": (inputs.stream("1h"),)})
    assert not any(row["status"] == "aligned-extremes" for row in program.run(without, cancelled=lambda: False)["logs"])
    bar, = [bar for bar in inputs.stream("4h").bars if bar.available_at == first["evidence"]["4h_first_known_at"]]
    delayed = _change_bar(inputs, "4h", bar.opened_at, available_at=bar.available_at+3600*3)
    assert all(item["time"] != first["time"] or item["evidence"]["4h_first_known_at"] != bar.available_at
               for item in program.run(delayed, cancelled=lambda: False)["logs"] if item["status"] == "aligned-extremes")


def test_z_programs_are_independent(monkeypatch):
    from core.independent_experiments import exp_056_rolling_z as first, exp_145_z_trend as second
    from core.independent_experiments.z_math import Settings

    inputs = fixture_inputs("056")
    one = first.run(inputs, cancelled=lambda: False)
    two = second.run(fixture_inputs("145"), cancelled=lambda: False)
    assert one["source_id"] != two["source_id"] and one["evidence_version"] != two["evidence_version"]
    assert one["evidence"]["video_sha256"] != two["evidence"]["video_sha256"]
    assert one["signals"] == two["signals"]
    first_oscillator = one["custom_chart"]["panels"][0]["oscillator"]
    second_oscillator = two["custom_chart"]["panels"][0]["oscillator"]
    assert first_oscillator["line"] == second_oscillator["line"]
    assert first_oscillator["table"] == second_oscillator["table"]
    assert one["custom_chart"]["frames"] != two["custom_chart"]["frames"]
    monkeypatch.setattr(second, "PRESETS", {**second.PRESETS, "baseline": Settings(40, 2, 1.8)})
    changed = second.run(inputs, cancelled=lambda: False)
    assert changed["custom_chart"]["panels"] != two["custom_chart"]["panels"]
    assert first.run(inputs, cancelled=lambda: False) == one


def test_145_anchored_divergence_and_table():
    from core.independent_experiments import exp_145_z_trend as program
    from core.independent_experiments.contracts import PivotPair

    inputs = fixture_inputs("145")
    first, second = inputs.stream("4h").bars[54:56]
    anchored = _change_bar(inputs, "4h", second.opened_at, high=first.high+1)
    pair = PivotPair(kind="highs", first_opened_at=first.opened_at, second_opened_at=second.opened_at,
                     first_known_at=second.available_at+900)
    anchored = anchored.model_copy(update={"pivot_pairs": (pair,)})
    evaluated = program.run(anchored, cancelled=lambda: False)
    panel, = evaluated["custom_chart"]["panels"]
    guide, = panel["guides"]
    assert guide["divergence"] == "bearish"
    assert guide["first_known_at"] == pair.first_known_at
    assert [p["time"] for p in guide["price"]] == [first.opened_at, second.opened_at]
    assert guide["price"][1]["value"] > guide["price"][0]["value"]
    assert guide["z"][1]["value"] < guide["z"][0]["value"]
    table = panel["oscillator"]["table"]
    assert table["columns"] == ["Metric", "Value", "Trend", "Change"]
    row, = [row for row in table["rows"] if row["time"] == second.opened_at]
    assert row["metrics"][0]["value"] > 0 > row["metrics"][0]["change"]
    assert row["metrics"][1]["value"] == row["metrics"][0]["change"]
    assert guide["momentum_at_pivots"][-1] == row["metrics"][1]["value"]
    assert "frames/24-0252.95s.jpg" in evaluated["custom_chart"]["frames"]
    _assert_cli_parity(program, "145")


def test_353_alignment_chart_and_pullback_trades():
    from core.independent_experiments import exp_353_ema_pullback as program

    inputs = fixture_inputs("353")
    assert program._aligned(3, 2, 1)
    assert not program._aligned(2, 2, 1) and not program._aligned(3, 1, 1)
    evaluated = program.run(inputs, cancelled=lambda: False)
    entry, candidate = evaluated["signals"]
    position, candidate_position = evaluated["positions"]
    assert candidate["variant"] == "bullish-alignment-ema20-exit"
    assert candidate["time"] == entry["time"] and candidate_position["entry_time"] == position["entry_time"]
    assert entry["status"] == "entry-queued" and entry["action"] == "BUY"
    evidence = entry["evidence"]
    assert evidence["prior_alignment"] and evidence["ema50"] <= evidence["pullback_low"] <= evidence["ema20"]
    assert position["entry_time"] >= entry["first_known_at"]
    assert evaluated["performance"]["bullish-alignment"]["net_pnl"] == position["unrealized_pnl"]
    liquidation = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"end_policy": "force-close"})})
    closed, _ = program.run(liquidation, cancelled=lambda: False)["trades"]
    assert closed["exit_reason"] == "end-date-liquidation" and closed["exit_time"] == inputs.stream("1h").bars[-1].closed_at
    panel, = evaluated["custom_chart"]["panels"]
    assert panel["palette"] == {"background": "#050505", "up": "#f8de44", "down": "#ffffff"}
    assert panel["reference_buy_callouts"]["count"] == 3
    assert panel["markers"][0]["time"] == entry["time"]
    assert panel["markers"][0]["text"] == "Research BUY"
    assert [series["color"] for series in panel["lines"]] == ["#58f46d", "#dc38e9", "#a0ffff"]
    first = next(row for row in panel["alignment"] if row["aligned"])
    for period, series in zip((20, 50, 100), panel["lines"], strict=True):
        assert next(row["value"] for row in series["data"] if row["time"] == first["time"]) == pytest.approx(
            100 + 0.75 * (2 / (period + 1)))
    _assert_cli_parity(program, "353")


def test_353_needs_a_pullback_and_exits_on_a_completed_close_below_ema50():
    from core.independent_experiments.exp_353_ema_pullback import run

    inputs = fixture_inputs("353")
    setup, _, failure, following = inputs.stream("1h").bars[112:116]
    no_touch = _change_bar(inputs, "1h", setup.opened_at, low=setup.open)
    no_entry = run(no_touch, cancelled=lambda: False)
    assert all(row["time"] != setup.opened_at for row in no_entry["signals"])
    assert any(row["aligned"] for row in no_entry["custom_chart"]["panels"][0]["alignment"])

    broken = _change_bar(inputs, "1h", failure.opened_at, close=99.9, low=99.6)
    closed, faster = run(broken, cancelled=lambda: False)["trades"]
    assert faster["exit_trigger"]["close_below_ema20"]
    trigger = closed["exit_trigger"]
    assert trigger["alignment"] and trigger["close_below_ema50"] and trigger["close"] < trigger["ema50"]
    assert trigger["first_known_at"] == failure.available_at and closed["exit_time"] == following.opened_at


def test_353_rising_bar_inside_ema_region_requires_an_actual_pullback():
    from core.independent_experiments.exp_353_ema_pullback import run

    inputs = fixture_inputs("353")
    prior, setup = inputs.stream("1h").bars[111:113]
    inputs = _change_bar(inputs, "1h", prior.opened_at, close=100.6)
    for low, expected_buy in ((100.65, False), (100.6, False), (100.55, True)):
        sample = _change_bar(inputs, "1h", setup.opened_at, low=low)
        evaluated = run(sample, cancelled=lambda: False)
        panel, = evaluated["custom_chart"]["panels"]
        fast, mid, _ = (next(p["value"] for p in line["data"] if p["time"] == setup.opened_at)
                        for line in panel["lines"])
        assert mid <= low <= fast < setup.close
        assert any(mark["time"] == setup.opened_at for mark in panel["markers"]) == expected_buy
        assert any(row["time"] == setup.opened_at for row in evaluated["signals"]) == expected_buy


def test_353_falls_back_to_complete_4h_bars_when_1h_is_only_warmup():
    from datetime import timedelta

    from core.independent_experiments.exp_353_ema_pullback import run

    inputs = fixture_inputs("353")
    four_hour = fixture_inputs("056").stream("4h").through(inputs.end_date, inputs.session_tz)
    hourly = inputs.stream("1h").through(inputs.start_date - timedelta(days=1), inputs.session_tz)
    fallback = inputs.model_copy(update={"streams": (hourly, four_hour)})
    output = run(fallback, cancelled=lambda: False)
    assert output["evidence"]["chart_interval"] == "4h"
    assert set(output["custom_chart"]["candles"]) == {"4h"}
    assert output["coverage"]["intervals"]["1h"]["in_range_bars"] == 0
    assert output["coverage"]["reason"] == "Requires 100 completed 4h bars"
    both = inputs.model_copy(update={"streams": (inputs.stream("1h"), four_hour)})
    assert run(both, cancelled=lambda: False)["evidence"]["chart_interval"] == "1h"
    explicit = both.model_copy(update={"preset": "4h"})
    assert run(explicit, cancelled=lambda: False)["custom_chart"] == output["custom_chart"]


def with_fvg_swings(inputs: RunInputs, interval: Interval = "1h") -> RunInputs:
    """Supply confirmed prior swings before the fixture's first formation candle."""
    from core.experiments.history import shift_session

    stream = inputs.stream(interval)
    first = stream.bars[0]
    prior = []
    for i, (low, high) in enumerate([(98., 105.), (98., 106.), (97.5, 104.), (98., 103.)]):
        day = shift_session(inputs.market, first.session_date, i - 4 if interval == "4h" else -1)
        opening, _ = history.cash_bounds(inputs.market, day)
        start = opening if interval == "4h" else opening + (i + 2) * 3600
        end = start + first.closed_at - first.opened_at
        prior.append(first.model_copy(update={"session_date": day, "opened_at": start,
                                              "closed_at": end, "available_at": end,
                                              "low": low, "high": high, "open": 99., "close": 100.}))
    extended = stream.model_copy(update={"bars": (*prior, *stream.bars)})
    return inputs.model_copy(update={"streams": tuple(extended if s.interval == interval else s for s in inputs.streams)})


def dale_inputs(*, bearish=False, stacked=True, clustered=True):
    from core.experiments.history import shift_session

    inputs = fixture_inputs("048")
    day = inputs.start_date
    prior = shift_session("us", day, -1)
    history_rows = quarters(prior)
    for row in history_rows:
        row.update(open=99.9, high=100., low=99.9 if clustered else 96., close=100., volume=20000.)
    history_rows[5]["low"] = 96.
    ranges = [(99., 100.), (99., 105.), (104., 109.)]
    if stacked:
        ranges.append((108., 111.))
    ranges.extend([(100., 106.), (98., 101.)])
    rows = quarters(day)[:2 * len(ranges)]
    for i, row in enumerate(rows):
        low, high = ranges[i // 2]
        row.update(open=high, high=high, low=low, close=low, volume=20000.)
    if bearish:
        for row in history_rows + rows:
            row.update(open=250 - row["open"], high=250 - row["low"],
                       low=250 - row["high"], close=250 - row["close"])
    tape = history.intraday_stream(history_rows + rows, prior, day, now=AFTER_SESSIONS, symbol=inputs.symbol)
    return inputs.model_copy(update={"streams": (tape,), "execution": inputs.execution.model_copy(
        update={"short_policy": "assume-borrow"})})


@pytest.mark.parametrize("bearish", [False, True])
@pytest.mark.parametrize("stacked", [False, True])
def test_048_dale_first_edge(bearish, stacked):
    from core.independent_experiments.exp_048_fvg_retest import DALE, run

    inputs = dale_inputs(bearish=bearish, stacked=stacked)
    result = run(inputs, cancelled=lambda: False)
    trade, = result["trades"]
    assert trade["variant"] == DALE
    zone = trade["evidence"]
    assert zone["stack_count"] == 1 + stacked
    assert zone["profile"]["volume_ratio"] >= 1.5
    assert zone["profile"]["profile_end"] == zone["candles"][1]
    assert trade["entry_price"] == zone["limit_price"] == (150 if bearish else 100)
    assert trade["signal_time"] == inputs.stream("15m").bars[-5].available_at
    assert trade["entry_bar_time"] == trade["signal_time"]
    assert zone["gap_width"] == (8 if stacked else 4)
    chart = result["custom_chart"]
    assert any(panel["interval"] == "30m" for panel in chart["panels"])
    assert any(box["zone_id"] == zone["zone_id"] and box["end"] == trade["entry_bar_time"]
               for panel in chart["panels"] if panel["id"] == "fvg-retests" for box in panel["zones"])


@pytest.mark.parametrize("case", ["spent", "late", "missing", "coverage", "profile", "small"])
def test_048_dale_filters_and_freshness(case):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = dale_inputs(stacked=False, clustered=case != "profile")
    tape = inputs.stream("15m")
    bars = list(tape.bars)
    if case == "spent":
        bars[-4] = bars[-4].model_copy(update={"low": 101., "close": 105.})
    elif case == "late":
        bars[-5] = bars[-5].model_copy(update={"available_at": bars[-4].opened_at + 1})
    elif case == "missing":
        del bars[-6]
    elif case == "coverage":
        del bars[-4]
    elif case == "small":
        for i in (-6, -5):
            bars[i] = bars[i].model_copy(update={"low": 100.01, "close": 100.01})
    inputs = inputs.model_copy(update={"streams": (FrozenStream(interval="15m", bars=bars),)})
    result = run(inputs, cancelled=lambda: False)
    assert not result["signals"] and not result["trades"] and not result["positions"]
    events = [row for row in result["logs"] if row["status"].startswith("dale-")]
    if case in {"profile", "small"}:
        zone = events[0]["evidence"]
        assert not zone["qualified"]
        assert (zone["profile"]["volume_ratio"] < 1.5) == (case == "profile")
    elif case == "missing":
        assert not events
    elif case == "coverage":
        assert any(row["status"] == "dale-coverage-gap" for row in events)
    else:
        assert any(row["status"] == ("dale-spent" if case == "spent" else "dale-before-publication")
                   for row in events)


def test_048_geometry_and_later_retests():
    from core.independent_experiments import exp_048_fvg_retest as program

    inputs = with_fvg_swings(fixture_inputs("048"))
    result = program.run(inputs, cancelled=lambda: False)
    first, second, third = inputs.stream("1h").bars[4:7]
    formation = next(row for row in result["logs"] if row["status"] == "gap-formed")
    zone = formation["evidence"]
    assert (zone["gap_low"], zone["gap_high"], zone["midpoint"]) == (100, 104, 102)
    assert formation["first_known_at"] == third.available_at
    assert zone["stop_references"] == {"candle_1": 97, "far_gap_edge": 100}
    assert zone["stop"] is zone["target"] is zone["rejection_rule"] is None
    assert zone["entry_alternatives"] == ["midpoint-limit", "15m-rejection"]
    same = third.model_copy(update={"low": first.high})
    assert not program._gap(first, second, same, "1h")
    events = [row for row in result["logs"] if row.get("evidence", {}).get("zone_id") == zone["zone_id"]
              and row["status"] != "zone-sample-end"]
    assert [row["status"] for row in events] == ["gap-formed", "zone-touch", "midpoint-touch",
                                                 "invalidated", "inverse-zone", "inverse-touch"]
    panels = {panel["id"]: panel for panel in result["custom_chart"]["panels"]}
    formation_box, = [box for box in panels["fvg-1h"]["zones"] if box["zone_id"] == zone["zone_id"]]
    active, inverse = [box for box in panels["fvg-retests"]["zones"] if box["zone_id"] == zone["zone_id"]]
    invalidation = events[3]
    assert formation_box["end"] == inputs.stream("1h").bars[7].opened_at
    assert active["end"] == invalidation["time"]
    assert inverse["start"] == invalidation["first_known_at"] > active["end"]
    assert all(row["time"] >= formation["first_known_at"] for row in events[1:])
    assert any(row["status"] == "gap-formed" and row["action"] == "BEARISH" for row in result["logs"])
    trade, = [row for row in result["trades"] if row["variant"] == "fvg-1h-sweep-bos"]
    assert trade["evidence"]["zone_id"] == zone["zone_id"]
    assert trade["signal_time"] == events[1]["first_known_at"] == trade["entry_time"]
    assert trade["evidence"]["rejection_level"] == zone["gap_high"]
    assert trade["evidence"]["stop_loss"] == pytest.approx(97 * .999)
    assert trade["exit_reason"] == "stop-loss" and trade["stop_loss"] == pytest.approx(trade["entry_price"] * .97)
    marker = next(mark for panel in result["custom_chart"]["panels"] for mark in panel["markers"] if mark["shape"] == "ring")
    assert marker["price"] == 102
    after_formation = inputs.stream("15m").bars[12]
    timing = inputs.stream("15m").model_copy(update={
        "bars": (*inputs.stream("15m").bars[:12], after_formation.model_copy(update={"low": 105.0}))})
    no_touch = inputs.model_copy(update={"streams": (inputs.stream("1h"), timing)})
    incomplete = program.run(no_touch, cancelled=lambda: False)
    states = [row["evidence"] for row in incomplete["logs"] if row["status"] == "zone-sample-end"]
    still_open = next(row for row in states if row["zone_id"] == zone["zone_id"])
    assert not still_open["zone_touched"] and not still_open["invalidated"] and not still_open["midpoint_limit_reached"]
    assert not incomplete["signals"]
    _assert_cli_parity(program, "048")


@pytest.mark.parametrize("bearish", [False, True])
def test_048_requires_middle_candle_displacement(bearish):
    from core.independent_experiments.exp_048_fvg_retest import _gap

    first, middle, third = fixture_inputs("048").stream("1h").bars[:3]
    if bearish:
        first, third = third, first
    opening, closing = (108, 98) if bearish else (98, 108)
    impulse = middle.model_copy(update={"open": opening, "close": closing})
    assert _gap(first, impulse, third, "1h")
    assert _gap(first, impulse.model_copy(update={"open": closing, "close": opening}), third, "1h") is None

    # A session can jump over the outer-wick gap without the middle candle traversing it.
    for low, high in [(97, 103), (101, 110)]:
        opening, closing = (high, low) if bearish else (low, high)
        partial = middle.model_copy(update={"low": low, "high": high, "open": opening, "close": closing})
        assert _gap(first, partial, third, "1h") is None


def test_048_limit_and_rejection_fill_separately():
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    first_return, midpoint_bar = inputs.stream("15m").bars[12:14]
    formation = inputs.stream("1h").bars[6]
    # Keep the zone untouched until the midpoint bar confirms both alternatives.
    inputs = _change_bar(inputs, "15m", first_return.opened_at, low=104.5)
    result = run(inputs, cancelled=lambda: False)
    limit, = [row for row in result["trades"] if row["variant"] == "fvg-1h-midpoint-limit-sweep-bos"]
    assert limit["entry_price"] == limit["entry_reference_price"] == 102
    assert limit["signal_time"] == formation.available_at
    assert limit["entry_bar_time"] == midpoint_bar.opened_at and limit["entry_time"] == midpoint_bar.closed_at
    rejection, = [row for row in result["trades"] if row["variant"] == "fvg-1h-sweep-bos"]
    assert rejection["signal_time"] == midpoint_bar.available_at
    assert rejection["entry_reference_price"] == inputs.stream("15m").bars[14].open

    # A wick crosses the midpoint and the target, but the close does not confirm a reversal.
    no_rejection = _change_bar(inputs, "15m", midpoint_bar.opened_at, low=101, close=101, high=111)
    edited = run(no_rejection, cancelled=lambda: False)
    assert not any(row["variant"] == "fvg-1h-sweep-bos" and row["action"] == "BUY" for row in edited["signals"])
    limit, = edited["trades"]
    assert limit["variant"] == "fvg-1h-midpoint-limit-sweep-bos" and limit["exit_reason"] == "stop-loss"
    assert limit["stop_loss"] == pytest.approx(102 * .97)
    assert limit["exit_time"] > midpoint_bar.closed_at

    marketable = _change_bar(no_rejection, "15m", midpoint_bar.opened_at, open=101, high=106)
    limit, = run(marketable, cancelled=lambda: False)["trades"]
    assert 101 < limit["entry_price"] < 102 and limit["entry_time"] == midpoint_bar.opened_at

    def mirror(bar):
        return bar.model_copy(update={"open": 250 - bar.open, "high": 250 - bar.low,
                                      "low": 250 - bar.high, "close": 250 - bar.close})

    borrowed = no_rejection.model_copy(update={
        "streams": tuple(stream.model_copy(update={"bars": tuple(map(mirror, stream.bars))})
                         for stream in no_rejection.streams),
        "execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"}),
    })
    short, = [trade for trade in run(borrowed, cancelled=lambda: False)["trades"] if trade["action"] == "SELL"]
    assert short["variant"] == "fvg-1h-midpoint-limit-sweep-bos" and short["exit_reason"] == "stop-loss"
    assert short["entry_price"] == short["evidence"]["midpoint"]
    assert short["stop_loss"] == pytest.approx(short["entry_price"] * 1.03)


@pytest.mark.parametrize("bearish", [False, True])
@pytest.mark.parametrize("delayed", [False, True])
def test_048_target_uses_only_the_leg_before_the_first_return(bearish, delayed):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    *prior, first, second, third = inputs.stream("1h").bars[:7]
    quarters = list(inputs.stream("15m").bars[:17])
    hourly = (*prior, first, second.model_copy(update={"high": 118.}), third)
    quarters[6] = quarters[6].model_copy(update={"high": 118.})
    # The leg peaks at 120. The first shallow touch and the subsequent midpoint
    # rejection have higher wicks whose intrabar timing is unknown.
    for i, (o, h, l, c) in enumerate([
        (109, 116, 107, 114), (114, 120, 109, 112), (112, 126, 103, 103.5),
        (103.5, 144, 101, 103), (103, 122, 101, 118),
    ], 12):
        quarters[i] = quarters[i].model_copy(update={"open": o, "high": h, "low": l, "close": c})
    if delayed:
        quarters[13] = quarters[13].model_copy(update={"available_at": quarters[14].opened_at + 1})
    if bearish:
        def mirror(bar):
            return bar.model_copy(update={"open": 250 - bar.open, "high": 250 - bar.low,
                                          "low": 250 - bar.high, "close": 250 - bar.close})
        hourly = tuple(map(mirror, hourly))
        quarters = list(map(mirror, quarters))
    tape = inputs.model_copy(update={
        "streams": (FrozenStream(interval="1h", bars=hourly), FrozenStream(interval="15m", bars=quarters)),
        "execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow", "participation": 0.1}),
    })
    output = run(tape, cancelled=lambda: False)
    anchor = quarters[12 if delayed else 13]
    assert {t["variant"] for t in output["trades"]} == {"fvg-1h-sweep-bos", "fvg-1h-midpoint-limit-sweep-bos"}
    for trade in output["trades"]:
        assert trade["exit_reason"] == "setup-target"
        assert trade["take_profit"] == (anchor.low if bearish else anchor.high)
        assert trade["evidence"]["target_bar"] == anchor.opened_at
        assert trade["evidence"]["target_known_at"] == anchor.available_at <= quarters[14].opened_at


@pytest.mark.parametrize("departure", ["close", "open", "missing bar"])
def test_048_only_the_first_visit_can_trigger_entries(departure):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    hourly = inputs.stream("1h").model_copy(update={"bars": inputs.stream("1h").bars[:7]})
    bars = list(inputs.stream("15m").bars[:15])
    # On a shallow first touch, a close above the objective cannot confirm an entry.
    bars[12] = bars[12].model_copy(update={"low": 103., "close": 111. if departure == "close" else 103.5})
    bars[13] = bars[13].model_copy(update={"open": 106. if departure == "open" else 103.5})
    if departure == "missing bar":
        del bars[12]
    output = run(inputs.model_copy(update={"streams": (hourly, FrozenStream(interval="15m", bars=bars))}),
                 cancelled=lambda: False)
    assert not output["signals"] and not output["trades"] and not output["positions"]
    assert any(row["status"] == "midpoint-touch" for row in output["logs"])
    assert any(row["status"] == "entry-coverage-gap" for row in output["logs"]) == (departure == "missing bar")


@pytest.mark.parametrize("already_touched", [False, True])
def test_048_delayed_formation_requires_an_untouched_gap(already_touched):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    first, second, third = inputs.stream("1h").bars[4:7]
    third = third.model_copy(update={"available_at": third.closed_at + 1})
    hourly = FrozenStream(interval="1h", bars=(*inputs.stream("1h").bars[:4], first, second, third))
    prior = inputs.stream("15m").bars[12]
    if not already_touched:
        inputs = _change_bar(inputs, "15m", prior.opened_at, low=105.)
    output = run(inputs.model_copy(update={"streams": (hourly, inputs.stream("15m"))}), cancelled=lambda: False)
    if already_touched:
        assert not output["signals"]
    else:
        assert len(output["trades"]) == 2
        assert all(t["take_profit"] == prior.high and t["entry_time"] > third.available_at for t in output["trades"])


@pytest.mark.parametrize("scenario", ["confirmed", "overlap", "weak-body", "missing", "late"])
def test_048_confirmation_gates_both_entry_books(scenario):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    bars = list(inputs.stream("15m").bars)
    bars[12] = bars[12].model_copy(update={"low": 104.5})
    hourly = list(inputs.stream("1h").bars[4:7])
    if scenario == "overlap":
        bars[5] = bars[5].model_copy(update={"low": 101.})
    elif scenario == "weak-body":
        hourly[1] = hourly[1].model_copy(update={"high": 120.})
        bars[6] = bars[6].model_copy(update={"high": 120.})
    elif scenario == "missing":
        del bars[5]
    elif scenario == "late":
        published = hourly[2].available_at + 1
        for i in range(7, 12):
            bars[i] = bars[i].model_copy(update={"available_at": published})
    tape = inputs.model_copy(update={"streams": (FrozenStream(interval="1h", bars=(*inputs.stream("1h").bars[:4], *hourly)),
                                                 FrozenStream(interval="15m", bars=bars))})
    result = run(tape, cancelled=lambda: False)
    formation, = [row for row in result["logs"] if row["status"] == "gap-formed"]
    confirmation = formation["evidence"]["confirmation"]
    assert confirmation["interval"] == "15m"
    if scenario == "confirmed":
        assert confirmation["status"] == "confirmed"
        assert {trade["variant"] for trade in result["trades"]} == {"fvg-1h-sweep-bos", "fvg-1h-midpoint-limit-sweep-bos"}
    else:
        assert confirmation["status"] == ("rejected" if scenario in {"overlap", "weak-body"} else "unavailable")
        assert not result["signals"] and not result["trades"] and not result["positions"]
    assert any(row["status"] == "midpoint-touch" for row in result["logs"])


@pytest.mark.parametrize("bearish", [False, True])
@pytest.mark.parametrize("scenario", ["qualified", "no-sweep", "no-break", "late-pivot"])
def test_048_sweep_bos_required(bearish, scenario):
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = with_fvg_swings(fixture_inputs("048"))
    *prior, first, middle, third = inputs.stream("1h").bars[:7]
    if scenario == "no-sweep":
        first = first.model_copy(update={"low": 97.5})
    elif scenario == "no-break":
        prior[1] = prior[1].model_copy(update={"high": middle.close})
    elif scenario == "late-pivot":
        prior[-1] = prior[-1].model_copy(update={"available_at": first.opened_at + 1})

    quarters = list(inputs.stream("15m").bars)
    quarters[12] = quarters[12].model_copy(update={"low": 104.5})
    hourly = (*prior, first, middle, third)
    if bearish:
        def mirror(bar):
            return bar.model_copy(update={"open": 250 - bar.open, "high": 250 - bar.low,
                                          "low": 250 - bar.high, "close": 250 - bar.close})
        hourly = tuple(map(mirror, hourly))
        quarters = list(map(mirror, quarters))
    tape = inputs.model_copy(update={
        "streams": (FrozenStream(interval="1h", bars=hourly), FrozenStream(interval="15m", bars=quarters)),
        "execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"}),
    })
    result = run(tape, cancelled=lambda: False)
    zone = next(row["evidence"] for row in result["logs"]
                if row["status"] == "gap-formed" and row["time"] == third.opened_at)
    context = zone["setup_context"]
    assert context["qualified"] == (scenario == "qualified")
    variants = {row["variant"] for row in result["trades"]}
    expected = {"fvg-1h-sweep-bos", "fvg-1h-midpoint-limit-sweep-bos"}
    assert set(result["variants"]) == expected
    assert variants == (expected if scenario == "qualified" else set())
    if scenario != "qualified":
        assert not result["signals"] and not result["positions"]
    if scenario == "qualified":
        assert context["sweep_anchor"]["time"] == prior[2].opened_at
        assert context["structure_break_anchor"]["time"] == prior[1].opened_at
        assert context["sweep_at"] == first.opened_at and context["break_at"] == middle.opened_at


def test_048_4h_formation_cannot_use_a_15m_bar_before_it_is_known():
    from core.experiments.history import shift_session
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = fixture_inputs("048")
    formations = []
    for offset, bar in enumerate(inputs.stream("1h").bars[:3], -2):
        day = shift_session("us", inputs.start_date, offset)
        opened, _ = history.cash_bounds("us", day)
        formations.append(bar.model_copy(update={"session_date": day, "opened_at": opened,
                                                  "closed_at": opened + 14400, "available_at": opened + 14400}))
    four_hour = FrozenStream(interval="4h", bars=tuple(formations))
    tape = with_fvg_swings(inputs.model_copy(update={"streams": (four_hour, inputs.stream("15m"))}), "4h")
    armed = formations[-1].available_at
    tape = _change_bar(tape, "15m", armed, open=98, high=99)
    unconfirmed = run(tape, cancelled=lambda: False)
    assert not unconfirmed["signals"] and not unconfirmed["trades"]
    middle = formations[1]
    hours = []
    for i, bar in enumerate(inputs.stream("15m").bars[4:8]):
        opening = middle.opened_at + i * 3600
        hours.append(bar.model_copy(update={"session_date": middle.session_date, "opened_at": opening,
                                            "closed_at": opening + 3600, "available_at": opening + 3600}))
    tape = tape.model_copy(update={"streams": (*tape.streams, FrozenStream(interval="1h", bars=hours))})
    result = run(tape, cancelled=lambda: False)
    # The hourly confirmation stream also supplies 1h formations.
    assert set(result["variants"]) == {
        "fvg-1h-sweep-bos", "fvg-1h-midpoint-limit-sweep-bos",
        "fvg-4h-sweep-bos", "fvg-4h-midpoint-limit-sweep-bos",
    }
    trade, = result["trades"]
    assert trade["variant"] == "fvg-4h-midpoint-limit-sweep-bos" and trade["signal_time"] == armed
    assert trade["entry_time"] == armed and trade["entry_reference_price"] == 98
    assert trade["evidence"]["confirmation"]["interval"] == "1h"
    assert all(row["time"] >= armed for row in result["signals"])


@pytest.mark.parametrize("number", ["048", "056", "110", "145", "353", "406"])
def test_selected_service_uses_the_same_standalone_result(tmp_path, monkeypatch, number):
    from core.experiments.contracts import BatchRequest
    from core.experiments.service import ExperimentService
    from core.independent_experiments.contracts import canonical_json
    from core.independent_experiments.registry import PROGRAMS

    inputs = fixture_inputs(number)
    key, = [identity for identity in PROGRAMS if identity.startswith(number + "-")]
    store = ExperimentStore(tmp_path)

    def forbidden(*_):
        pytest.fail("Selected native execution called the legacy numeric dispatcher")

    monkeypatch.setattr("core.experiments.adapters.variants", forbidden)
    monkeypatch.setattr("core.experiments.replay.variants", forbidden)
    service = ExperimentService(
        store, enumerate_symbols=lambda *_: [inputs.symbol], loader=lambda *_: raw_daily(inputs),
        stream_loader=lambda symbol, market, intervals, **_: tuple(inputs.stream(interval) for interval in intervals))
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                           source_ids=[key], symbols=[inputs.symbol], idempotency_key="native")
    batch = service.submit(request, background=False)
    assert batch["state"] == "completed"
    assert batch["progress"]["custom_workers"] == batch["progress"]["scan_workers"] == 1
    assert batch["progress"]["ordinary_workers"] == 0
    saved = store.result(batch["id"], key, inputs.symbol)
    assert canonical_json(saved) == canonical_json(PROGRAMS[key](inputs, cancelled=lambda: False))
    assert batch["progress"]["stream_digests"][inputs.symbol] == saved["input_digests"]

    service.stream_loader = service.loader = forbidden
    retest = service.submit(request.model_copy(update={"history_batch_id": batch["id"], "idempotency_key": "frozen"}),
                            background=False)
    assert retest["state"] == "completed"
    assert store.result(retest["id"], key, inputs.symbol) == saved


def test_unsupported_custom_market_blocks_legacy_trade_fallback(tmp_path):
    from core.experiments.contracts import BatchRequest
    from core.experiments.service import ExperimentService

    def forbidden(*_):
        pytest.fail("A blocked custom folder attempted to load history")

    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=forbidden, loader=forbidden)
    source_ids = [source["id"] for source in service.catalog()
                  if source["number"] in {48, 56, 110, 145, 353}]
    assert len(source_ids) == 5
    request = BatchRequest(market="ph", start_date="2021-06-01", end_date="2021-11-30",
                           source_ids=source_ids, idempotency_key="unsupported-custom-market")
    batch = service.submit(request, background=False)

    assert batch["state"] == "completed-with-blockers"
    for source_id in source_ids:
        detail = service.detail(batch["id"], source_id)
        assert detail["run"]["state"] == "blocked"
        assert detail["source"]["native"]["label"] == "custom code"
        assert detail["source"]["blocker"] == "Custom code is unavailable for the selected market"


def test_intraday_cash_portfolio_recycles_fills_from_the_same_symbol_and_session(tmp_path):
    from analysis.experiment_portfolio import cash_portfolios
    from core.experiments.contracts import BatchRequest
    from core.independent_experiments.execution import replay_intraday, trade_panel
    from core.independent_experiments.exp_048_fvg_retest import SOURCE
    from core.independent_experiments.output import result

    inputs = fixture_inputs("048")
    execution = inputs.execution.model_copy(update={"initial_capital": 10000, "position_notional": 10000,
                                                    "slippage_pct": 0, "txn_cost_pct": 0})
    inputs = inputs.model_copy(update={"execution": execution})
    bars = tuple(bar.model_copy(update={"open": price, "high": price + 1, "low": price - 1, "close": price})
                 for bar, price in zip(inputs.stream("15m").bars[:8], (100, 100, 100, 102, 100, 100, 100, 104), strict=True))
    name = "same-session"
    panel = trade_panel(name, bars, {bars[0].opened_at: (1, {}), bars[4].opened_at: (1, {})},
                        exits={bars[2].opened_at: {}, bars[6].opened_at: {}})
    output = result(inputs, SOURCE, ("15m",), (), ())
    replay_intraday(inputs, output, bars, [panel], cancelled=lambda: False)
    assert len(output["trades"]) == 2 and not output["positions"]
    store = ExperimentStore(tmp_path)
    store.save_result("batch", SOURCE["id"], inputs.symbol, output)
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                           idempotency_key="intraday-cash", **execution.model_dump())
    account = cash_portfolios(store, "batch", SOURCE["id"], [name], request)[name]
    assert account["closed"] == 2 and account["skipped_cash"] == 0
    assert account["realized_pnl"] == 600


def test_cash_limited_review_marks_only_held_trades_and_counts_reserved_cash():
    from analysis.experiment_portfolio import DECISION, ENTRY, EXIT, _allocate_events
    from core.experiments.contracts import BatchRequest

    day = date(2025, 1, 2)
    request = BatchRequest(start_date=day, end_date=day, idempotency_key="mark-test",
                           initial_capital=100, position_notional=100)
    fill = {"symbol": "AAA", "qty": 1, "entry_price": 100, "entry_fee": 0, "exit_price": 95, "fees": 0}
    skipped = {**fill, "symbol": "BBB", "exit_price": 1000}
    events = [(1, 1, ("AAA", 1), DECISION, None), (1, 1, ("BBB", 1), DECISION, None),
              (3, 2, ("AAA", 1), ENTRY, fill), (3, 2, ("BBB", 1), ENTRY, skipped),
              (6, 0, ("AAA", 1), EXIT, fill), (6, 0, ("BBB", 1), EXIT, skipped),
              (7, 1, ("AAA", 7), DECISION, None)]
    account = _allocate_events(events, request, marks={2: {"AAA": 1}, 4: {"AAA": 120}, 5: {"AAA": 80}})
    assert account["skipped_cash"] == 2
    assert account["ending_equity"] == 95
    assert account["max_drawdown_cash"] == 40
    assert account["max_drawdown_pct"] == pytest.approx(100 / 3)


def test_056_forward_plan_freezes_complete_future_sessions_and_rejects_early_scoring():
    import sqlite3

    from core.experiments.store import packed
    from scripts.review_experiment_056 import experiment, freeze, forward_review

    stream = fixture_inputs("056").stream("4h")
    assert len(stream.bars) >= 50
    last = stream.bars[-1].session_date
    daily = FrozenStream(interval="1d", bars=stream.bars)
    request = {"start_date": str(stream.bars[0].session_date), "end_date": str(last),
               "idempotency_key": "seed"}
    now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE batches(id TEXT, request BLOB, progress BLOB, state TEXT)")
        db.execute("CREATE TABLE experiment_streams(batch TEXT, symbol TEXT, interval TEXT, payload BLOB)")
        db.execute("INSERT INTO batches VALUES (?, ?, ?, 'completed')",
                   ("seed", packed(request), packed({"effective_last_session": str(last), "dataset_sha256": "seed-digest"})))
        db.executemany("INSERT INTO experiment_streams VALUES ('seed', ?, ?, ?)", [
            ("AAA", "4h", packed(stream.model_dump(mode="json"))),
            ("AAA", "1d", packed(daily.model_dump(mode="json"))),
            ("BBB", "4h", packed(stream.model_dump(mode="json"))),
        ])
        plan = freeze(db, "seed", 2, now=now)
        assert plan["batch_request"]["symbols"] == ["AAA"]
        assert plan["batch_request"]["source_ids"] == [experiment.SOURCE_ID]
        assert plan["batch_request"]["start_date"] == "2026-12-01"
        assert plan["batch_request"]["end_date"] == "2026-12-02"
        assert "BBB" in plan["excluded_at_registration"]
        with pytest.raises(ValueError, match="registered sample ends"):
            forward_review(db, "missing", plan, now=now)
        forward_request = plan["batch_request"]
        bars = []
        for day in (date(2026, 12, 1), date(2026, 12, 2)):
            opened, _ = history.cash_bounds("us", day)
            closed = opened + 14_400
            bars.append(stream.bars[-1].model_copy(update={
                "session_date": day, "opened_at": opened, "closed_at": closed, "available_at": closed,
            }))
        db.execute("INSERT INTO batches VALUES (?, ?, ?, 'completed')",
                   ("forward", packed(forward_request),
                    packed({"effective_last_session": "2026-12-02", "dataset_sha256": "forward-digest"})))
        for interval in ("4h", "1d"):
            tape = FrozenStream(interval=interval, bars=tuple(bars))
            db.execute("INSERT INTO experiment_streams VALUES ('forward', 'AAA', ?, ?)",
                       (interval, packed(tape.model_dump(mode="json"))))
        outcome = forward_review(db, "forward", plan, now=datetime(2026, 12, 3, tzinfo=timezone.utc))
        assert not outcome["missing_forward_data"]
        assert set(plan["variants"]).issubset(outcome["results"])
        for name in plan["variants"]:
            assert outcome["results"][name]["cash_limited"]["initial_capital"] == 100_000


def test_056_source_confirmation_does_not_read_late_or_prior_session_hour():
    from dataclasses import replace

    from core.independent_experiments.z_math import ZPoint
    from scripts.review_experiment_056_source import confirmation

    inputs = fixture_inputs("056")
    primary = inputs.stream("4h").bars[55]
    hourly = inputs.stream("1h").bars
    before = next(bar for bar in hourly if bar.closed_at == primary.closed_at - 3600)
    same_close = next(bar for bar in hourly if bar.closed_at == primary.closed_at)
    prior = next(bar for bar in reversed(hourly) if bar.session_date < primary.session_date)
    point = ZPoint(primary, True, None, None, 2.5, 2.5, 0.1, None)
    weak = replace(point, bar=before, z=1.9)
    delayed = same_close.model_copy(update={"available_at": primary.available_at + 1})
    strong = replace(point, bar=delayed)
    assert confirmation(point, [weak, strong], [before.available_at, delayed.available_at], 2.0) is None
    assert confirmation(point, [replace(strong, bar=prior)], [prior.available_at], 2.0) is None
    aligned = confirmation(point, [replace(strong, bar=same_close)], [same_close.available_at], 2.0)
    assert aligned == {"z_1h": 2.5, "1h_first_known_at": same_close.available_at, "extreme_z": 2.0}


def test_056_source_reversion_requires_locate_known_at_signal_and_charges_frozen_rate():
    from core.experiments.contracts import BatchRequest
    from scripts.review_experiment_056_source import BorrowTape, Locate, StudyExecution, evaluate

    inputs = fixture_inputs("056").model_copy(update={"symbol": "QQQ"})
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date, borrow_rate=.12,
                           idempotency_key="056-locate")
    inputs = inputs.model_copy(update={"execution": StudyExecution(borrow_rate=.12, short_policy="assume-borrow")})
    expiry = inputs.stream("4h").bars[-1].available_at + 86400
    locate = Locate(inputs.stream("4h").bars[0].opened_at, expiry, 1000, .10)
    output, blocked = evaluate(inputs, request, BorrowTape([locate]), include_trend=False, include_etf=True)
    assert not blocked
    short, = [trade for trade in output["trades"] if trade["variant"] == "reversion-lesson-short"]
    expected = short["qty"] * short["entry_price"] * .12
    elapsed = (date.fromisoformat(short["exit_date"]) - date.fromisoformat(short["entry_date"])).days
    assert short["borrow_fee"] == pytest.approx(expected * elapsed / 365)
    assert short["exit_trigger"]["z_exit"] == "zero-objective"
    assert short["evidence"]["borrow_known_at"] <= short["signal_time"]

    late = Locate(short["signal_time"] + 1, expiry, 1000, .10)
    late_output, blocked = evaluate(inputs, request, BorrowTape([late]), include_trend=False, include_etf=True)
    assert blocked["reversion-lesson-short"] == 1
    assert all(trade["variant"] != "reversion-lesson-short" for trade in late_output["trades"])
    assert BorrowTape([locate, late]).at(short["signal_time"], short["entry_time"], 1001, .12) is None
    assert BorrowTape([locate]).at(short["signal_time"], short["entry_time"], 1, .09) is None


def _mixed_tape():
    from core.independent_experiments.contracts import Bar

    early = fixture_inputs("406")
    box = fixture_inputs("110")
    zscore = fixture_inputs("056")
    gaps = fixture_inputs("048")
    day = date(2025, 11, 24)

    def move(bar):
        opening, _ = history.cash_bounds("us", day)
        offset = opening - history.cash_bounds("us", gaps.start_date)[0]
        return Bar.model_validate({
            **bar.model_dump(), "session_date": day, "opened_at": bar.opened_at + offset,
            "closed_at": bar.closed_at + offset, "available_at": bar.available_at + offset})

    streams = {interval: FrozenStream(
        interval=interval, bars=(*zscore.stream(interval).bars, *(move(bar) for bar in gaps.stream(interval).bars)))
        for interval in ("1h", "4h")}
    streams["15m"] = FrozenStream(interval="15m", bars=(
        *(move(bar) for bar in gaps.stream("15m").bars), *box.stream("15m").bars))
    streams["1d"] = FrozenStream(interval="1d", bars=(*early.stream("1d").bars, *box.stream("1d").bars))
    return early.start_date, box.end_date, streams


def _mixed_service(tmp_path, total_threads=20, symbols=("SPY",), workers=1):
    from core.experiments.contracts import BatchRequest
    from core.experiments.service import ExperimentService

    start, end, streams = _mixed_tape()
    reads = []

    def load(symbol, market, intervals, **_):
        reads.append((symbol, market, intervals))
        return tuple(streams[interval] for interval in intervals)

    daily = [dict(bar.model_dump(), date=str(bar.session_date), ts=bar.opened_at, interval="1d")
             for bar in streams["1d"].bars]
    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=lambda *_: list(symbols),
                                loader=lambda *_: daily, total_threads=total_threads, workers=workers,
                                stream_loader=load)
    request = BatchRequest(start_date=start, end_date=end, symbols=list(symbols), idempotency_key="mixed")
    return service, request, reads


def test_all_folders_save_deterministically_across_worker_counts(tmp_path):
    from core.independent_experiments.registry import PROGRAMS

    one, request, reads = _mixed_service(tmp_path / "one", symbols=("SPY", "QQQ"))
    baseline = one.submit(request, background=False)
    assert reads[0] == ("SPY", "us", ("15m", "1d", "1h", "4h"))
    assert baseline["state"] == "completed-with-blockers"
    assert baseline["progress"]["custom_workers"] == 6
    assert baseline["progress"]["scan_workers"] == 1
    assert baseline["progress"]["scan_mode"] == "single-process"
    expected = {s["id"] for s in baseline["sources"] if "native" in s}
    assert expected == PROGRAMS.keys()
    assert len(baseline["runs"]) == 449 and len(expected) == 6
    assert any(r["source"].startswith("442-") and r["state"] == "blocked" for r in baseline["runs"])

    many, request, _ = _mixed_service(tmp_path / "many", symbols=("SPY", "QQQ"), workers=2)
    parallel = many.submit(request, background=False)
    assert parallel["state"] == baseline["state"]
    assert parallel["progress"]["scan_workers"] == 2
    assert parallel["progress"]["scan_mode"] == "process-pool"
    assert parallel["progress"]["custom_workers"] == 6
    for source in parallel["sources"]:
        identity = source["id"]
        if source["availability"] == "ready":
            assert list(many.store.results(parallel["id"], identity)) == list(one.store.results(baseline["id"], identity))
        if identity in expected or identity.startswith("040-"):
            rows = many.store.evidence(parallel["id"], identity, "signals")["rows"]
            assert rows == one.store.evidence(baseline["id"], identity, "signals")["rows"]
    assert parallel["progress"]["dataset_sha256"] == baseline["progress"]["dataset_sha256"]
    assert parallel["progress"]["stream_digests"] == baseline["progress"]["stream_digests"]
    assert many.submit(request, background=False)["id"] == parallel["id"]


def test_mixed_failure_and_missing_intervals_are_scoped(tmp_path, monkeypatch):
    from core.independent_experiments.registry import PROGRAMS

    failing, = [key for key in PROGRAMS if key.startswith("110-")]
    healthy, = [key for key in PROGRAMS if key.startswith("406-")]
    original = PROGRAMS[failing]

    def fault(inputs, *, cancelled):
        if inputs.symbol == "SPY":
            raise RuntimeError("110 probe failure")
        return original(inputs, cancelled=cancelled)

    monkeypatch.setitem(PROGRAMS, failing, fault)
    service, request, _ = _mixed_service(tmp_path, symbols=("A", "SPY", "QQQ"))
    original_loader = service.stream_loader

    def scoped(symbol, market, intervals, **kwargs):
        streams = original_loader(symbol, market, intervals, **kwargs)
        if symbol == "A":
            return tuple(FrozenStream(interval=s.interval, reason=f"No {s.interval} for {symbol}")
                         if s.interval == "15m" else s for s in streams)
        return streams

    service.stream_loader = scoped
    batch = service.submit(request, background=False)
    assert batch["state"] == "failed"
    run = next(row for row in batch["runs"] if row["source"] == failing)
    assert run["state"] == "failed" and run["error"] == "RuntimeError: 110 probe failure"
    first = service.store.result(batch["id"], failing, "A")
    assert first["coverage"]["intervals"]["15m"]["reason"] == "No 15m for A"
    with pytest.raises(KeyError):
        service.store.result(batch["id"], failing, "QQQ")
    assert all(service.store.result(batch["id"], healthy, symbol)["custom_chart"] for symbol in ("A", "SPY", "QQQ"))


def test_cancellation_fences_a_late_module_and_allows_retry(tmp_path, monkeypatch):
    from threading import Event

    from core.independent_experiments.registry import PROGRAMS

    identity, = [key for key in PROGRAMS if key.startswith("406-")]
    original = PROGRAMS[identity]
    entered, release = Event(), Event()

    def slow(inputs, *, cancelled):
        entered.set()
        assert release.wait(timeout=5)
        return original(inputs, cancelled=lambda: False)

    monkeypatch.setitem(PROGRAMS, identity, slow)
    service, request, _ = _mixed_service(tmp_path)
    request = request.model_copy(update={"source_ids": [identity]})
    batch = service.submit(request)
    thread = service._threads[batch["id"]]
    assert entered.wait(5)
    service.store.cancel(batch["id"])
    release.set()
    thread.join(5)
    assert not thread.is_alive() and service.snapshot(batch["id"])["state"] == "cancelled"
    with pytest.raises(KeyError):
        service.store.result(batch["id"], identity, "SPY")
    assert service.submit(request, background=False)["id"] == batch["id"]
    retried = service.submit(request.model_copy(update={"idempotency_key": "retry"}), background=False)
    assert retried["state"] == "completed"


def test_selected_module_saves_each_symbol_once(tmp_path, monkeypatch):
    from core.independent_experiments.registry import PROGRAMS

    identity, = [key for key in PROGRAMS if key.startswith("406-")]
    original = PROGRAMS[identity]
    seen = []

    def inspect(inputs, *, cancelled):
        seen.append(inputs.symbol)
        return original(inputs, cancelled=cancelled)

    monkeypatch.setitem(PROGRAMS, identity, inspect)
    service, request, reads = _mixed_service(tmp_path, symbols=("SPY", "QQQ"))
    ordinary = next(source["id"] for source in service.catalog() if source["number"] == 40)
    batch = service.submit(request.model_copy(update={"source_ids": [identity, ordinary]}), background=False)
    assert batch["state"] == "completed"
    assert batch["progress"]["custom_workers"] == 1
    assert batch["progress"]["ordinary_workers"] == 1
    assert seen == ["SPY", "QQQ"]
    assert [row[0] for row in reads] == ["SPY", "QQQ"]
    rows = service.store.evidence(batch["id"], identity, "signals", limit=500)["rows"]
    assert [symbol for symbol in dict.fromkeys(row["symbol"] for row in rows)] == ["SPY", "QQQ"]


def test_184_keeps_legacy_gap_dispatch_and_workspace(tmp_path):
    from core.experiments.seeds import reviewed_python
    from core.experiments.contracts import BatchRequest
    from core.experiments.service import ExperimentService

    rows = raw_daily(fixture_inputs("406"))[:8]
    prices = ((98, 100, 97, 99), (99, 110, 99, 108), (108, 111, 104, 107),
              (107, 108, 101, 103), (104, 107, 102, 106))
    for row, (opening, hi, lo, close) in zip(rows, prices):
        row.update(open=opening, high=hi, low=lo, close=close)
    store = ExperimentStore(tmp_path)
    service = ExperimentService(store, enumerate_symbols=lambda *_: ["SPY"], loader=lambda *_: rows)
    source = next(s for s in service.catalog() if s["number"] == 184)
    assert "native" not in source
    workspace = service.open_workspace(source["id"])
    revision = store.revision(source["id"], workspace.baseline_id)
    assert revision.pins.adapter_version == source["adapter_version"]
    assert revision.bundle.strategy_py == reviewed_python(184)
    request = BatchRequest(start_date=rows[0]["date"], end_date=rows[-1]["date"], source_ids=[source["id"]],
                           idempotency_key="historical-184")
    batch = service.submit(request, background=False)
    saved = store.result(batch["id"], source["id"], "SPY")
    assert any(row["variant"] == "gap-midpoint-retest" and row["status"] == "entry-queued"
               for row in saved["signals"])
    assert "custom_chart" not in saved and batch["progress"].get("scan_mode") != "mixed-threaded"


def test_training_prefix_does_not_disclose_holdout_interval_availability():
    from core.experiments.catalog import catalog
    from core.experiments.contracts import BatchRequest
    from core.independent_experiments.exp_056_rolling_z import SOURCE_ID
    from core.independent_experiments.invocation import invoke

    fixture = fixture_inputs("056")
    higher = fixture.stream("4h")
    no_holdout = FrozenStream(interval="4h", reason="Provider returned no complete bars")
    source = next(row for row in catalog() if row["id"] == SOURCE_ID)
    request = BatchRequest(start_date=higher.bars[0].session_date.replace(month=1, day=1),
                           holdout_start=higher.bars[0].session_date, end_date=fixture.end_date,
                           idempotency_key="no-holdout-leak")
    with_bar = invoke(source, fixture.symbol, (higher, fixture.stream("1h")), request, cancelled=lambda: False)
    without_bar = invoke(source, fixture.symbol, (no_holdout, fixture.stream("1h")), request, cancelled=lambda: False)
    assert with_bar.pop("holdout") != without_bar.pop("holdout")
    assert with_bar == without_bar
    assert with_bar["coverage"]["intervals"]["4h"]["reason"] == "No completed 4h bars through 2025-01-01"


def test_048_retains_live_pre_window_zone_origin_bars():
    from core.independent_experiments.exp_048_fvg_retest import run

    inputs = fixture_inputs("048")
    after = date(2025, 11, 28)
    prior_timing = inputs.stream("15m")
    day = history.intraday_stream(quarters(after), after, after, now=AFTER_SESSIONS, symbol=inputs.symbol)
    later = tuple(bar.model_copy(update={"open": 110., "high": 111., "low": 109., "close": 110.})
                  for bar in day.bars)
    combined = prior_timing.model_copy(update={"bars": (*prior_timing.bars, *later)})
    window = inputs.model_copy(update={"start_date": after, "end_date": after,
                                       "streams": (inputs.stream("1h"), combined)})
    evaluated = run(window, cancelled=lambda: False)
    chart = evaluated["custom_chart"]
    states = [row for row in evaluated["logs"] if row["status"] == "zone-sample-end"]
    assert states and {row["evidence"]["direction"] for row in states} == {"BEARISH"}
    assert not states[0]["evidence"]["inverse_retested"]
    assert all(bar["time"] < later[0].opened_at for bar in chart["candles"]["1h"])
    assert [marker["text"] for marker in chart["panels"][0]["markers"]] == ["1", "2", "3"]
    assert evaluated["variants"]["fvg-1h-sweep-bos"]["status"] == "completed"


def qualified_box_inputs():
    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    # Prior box 100–120. Touch 110, then engulf the preceding body at the lower edge.
    for i, (o, h, l, c, v) in enumerate([
        (111, 112, 110, 111, 90), (105, 106, 103, 104, 90), (104, 108, 104, 105, 400),
        (106, 109, 105, 108, 90), (108, 122, 107, 115, 90),
    ]):
        inputs = _change_bar(inputs, "15m", opening + 900 * i, open=o, high=h, low=l, close=c, volume=v)
    return inputs, opening


def test_110_video_trade_targets():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    output = run(inputs, cancelled=lambda: False)
    queued = [row for row in output["signals"] if row["status"] == "entry-queued"]
    assert len(queued) == 2
    assert all(row["time"] == opening + 1800 and row["evidence"]["patterns"] == ["bullish-engulfing"]
               for row in queued)
    assert not any(row["variant"] == "pine-reversal" and row["time"] == opening + 1800
                   for row in output["signals"])
    trades = {row["variant"]: row for row in output["trades"]}
    midpoint, two_r = trades["daily-range-reversal"], trades["daily-range-reversal-2r"]
    assert midpoint["entry_time"] == two_r["entry_time"] == opening + 2700
    assert midpoint["stop_loss"] == pytest.approx(104 * .999) and midpoint["take_profit"] == 110
    assert two_r["take_profit"] == pytest.approx(3 * two_r["entry_price"] - 2 * two_r["stop_loss"])
    for name, trade in trades.items():
        assert trade["pnl"] > 0 and trade["exit_reason"] == "setup-target"
        assert output["performance"][name] == {"net_pnl": trade["pnl"], "win_rate": 1.0}


@pytest.mark.parametrize("ohlc, expected", [
    ((103, 104.5, 99.5, 104), (["hammer"], [])),
    ((117, 120.5, 115.5, 116), ([], ["shooting-star"])),
    ((117, 120.5, 114.5, 116), ([], [])),
])
def test_110_lesson_wick_patterns(ohlc, expected):
    from core.independent_experiments.exp_110_prior_day_box import _video_patterns

    bar = fixture_inputs("110").stream("15m").bars[0]
    candle = bar.model_copy(update=dict(zip(("open", "high", "low", "close"), ohlc, strict=True)))
    assert _video_patterns(candle, None) == expected


def test_110_lesson_hammer_can_open_a_long():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    signal_open = opening + 1800
    inputs = _change_bar(inputs, "15m", signal_open, open=103, high=104.5, low=99.5, close=104)
    output = run(inputs, cancelled=lambda: False)
    trades = [trade for trade in output["trades"] if trade["signal_time"] == signal_open + 900]
    assert len(trades) == 2
    assert all(trade["action"] == "BUY" and trade["evidence"]["patterns"] == ["hammer"] for trade in trades)


@pytest.mark.parametrize("close", [110, 111])
def test_110_signal_at_or_across_midpoint_is_skipped_in_both_books(close):
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    signal_open = opening + 1800
    inputs = _change_bar(inputs, "15m", signal_open, open=104, high=112, low=104, close=close)
    output = run(inputs, cancelled=lambda: False)
    assert not any(row["status"] == "entry-queued" and row["time"] == signal_open for row in output["signals"])
    skipped, = [row for row in output["logs"] if row["status"] == "midpoint-setup-skipped"]
    assert skipped["time"] == signal_open and skipped["evidence"]["patterns"] == ["bullish-engulfing"]


def test_110_next_open_at_midpoint_rejects_both_entries():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    fill_time = opening + 2700
    inputs = _change_bar(inputs, "15m", fill_time, open=110, high=110)
    output = run(inputs, cancelled=lambda: False)
    rejected = [row for row in output["logs"] if row["status"] == "rejected" and row["time"] == fill_time]
    assert {row["variant"] for row in rejected} == {"daily-range-reversal", "daily-range-reversal-2r"}
    assert all(row["reason"] == "Open outside setup levels" for row in rejected)


def test_110_stop_losses_count_in_win_rate():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    # Enough entry-bar capacity to fill both the entry and its protective stop.
    inputs = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={
        "position_notional": 150, "participation": .1})})
    inputs = _change_bar(inputs, "15m", opening + 2700, low=102)
    output = run(inputs, cancelled=lambda: False)
    assert len(output["trades"]) == 2
    for trade in output["trades"]:
        assert trade["exit_reason"] == "setup-stop" and trade["pnl"] < 0
        assert output["performance"][trade["variant"]] == {"net_pnl": trade["pnl"], "win_rate": 0.0}


def test_110_bracket_stays_active_across_sessions():
    from core.experiments.history import shift_session
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    stream = inputs.stream("15m")
    bars = tuple(bar.model_copy(update={"open": 108., "high": 109., "low": 107., "close": 108., "volume": 1000.})
                 if bar.opened_at >= opening + 3600 else bar for bar in stream.bars)
    tape = inputs.model_copy(update={"streams": (stream.model_copy(update={"bars": bars}), inputs.stream("1d"))})
    result = run(tape, cancelled=lambda: False)
    assert not result["trades"] and len(result["positions"]) == 2

    next_session = shift_session(inputs.market, inputs.end_date, 1)
    following = history.intraday_stream(quarters(next_session), next_session, next_session,
                                       now=AFTER_SESSIONS, symbol=inputs.symbol)
    first, second = following.bars[:2]
    first = first.model_copy(update={"open": 108., "high": 109., "low": 107., "close": 108., "volume": 90.})
    second = second.model_copy(update={"open": 108., "high": 112., "low": 107., "close": 111., "volume": 90.})
    extended = stream.model_copy(update={"bars": (*bars, first, second)})
    tape = tape.model_copy(update={"end_date": next_session, "streams": (extended, inputs.stream("1d"))})
    result = run(tape, cancelled=lambda: False)
    assert not result["positions"] and len(result["trades"]) == 2
    assert all(trade["exit_reason"] == "setup-target" and trade["exit_time"] == second.closed_at
               for trade in result["trades"])


@pytest.mark.parametrize("offset, changes", [
    (0, {"open": 121, "high": 121}), (0, {"low": 111}), (1800, {"volume": 190}),
])
def test_110_video_trade_filters(offset, changes):
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    inputs = _change_bar(inputs, "15m", opening + offset, **changes)
    signals = run(inputs, cancelled=lambda: False)["signals"]
    assert not any(row["status"] == "entry-queued" for row in signals)


def test_110_three_bar_observation_does_not_open_a_video_trade():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    inputs = _change_bar(inputs, "15m", opening + 1800, open=105, high=108, low=104, close=107)
    signals = run(inputs, cancelled=lambda: False)["signals"]
    signal, = [row for row in signals if row["time"] == opening + 1800]
    assert signal["variant"] == "pine-reversal" and signal["evidence"]["patterns"] == ["three-bar-bull"]


@pytest.mark.parametrize("open_, close", [(104, 105), (105, 107)], ids=["engulfing", "three-bar"])
def test_110_multi_bar_reversals_require_adjacent_candles(open_, close):
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    missing = opening + 1800
    signal_time = opening + 2700
    inputs = _change_bar(inputs, "15m", signal_time, open=open_, high=108, low=104, close=close, volume=400)
    stream = inputs.stream("15m")
    partial = stream.model_copy(update={"bars": tuple(bar for bar in stream.bars if bar.opened_at != missing),
                                        "missing_bars": stream.missing_bars + 1})
    inputs = inputs.model_copy(update={"streams": (partial, inputs.stream("1d"))})
    output = run(inputs, cancelled=lambda: False)
    assert not any(row["time"] == signal_time for row in output["signals"])


def test_110_video_signal_before_midpoint_confirmation_starts_cooldown():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    # This shooting star touches the midpoint on its own bar, so it starts
    # the indicator cooldown without opening a trade.
    inputs = _change_bar(inputs, "15m", opening, high=117, close=112, volume=400)
    signals = run(inputs, cancelled=lambda: False)["signals"]
    assert not any(row["status"] == "entry-queued" for row in signals)


def test_110_video_bearish_engulfing_opens_a_short():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs, opening = qualified_box_inputs()
    for bar in inputs.stream("15m").bars:
        if opening <= bar.opened_at <= opening + 3600:
            inputs = _change_bar(inputs, "15m", bar.opened_at, open=220 - bar.open,
                                 high=220 - bar.low, low=220 - bar.high, close=220 - bar.close)
    inputs = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    trades = [trade for trade in run(inputs, cancelled=lambda: False)["trades"]
              if trade["signal_time"] == opening + 2700]
    assert len(trades) == 2
    assert all(trade["action"] == "SELL" and trade["entry_time"] == opening + 2700
               and trade["evidence"]["patterns"] == ["bearish-engulfing"] for trade in trades)


def test_110_partial_session_and_simultaneous_plotshapes():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    stream = inputs.stream("15m")
    partial = stream.model_copy(update={"bars": tuple(b for b in stream.bars if b.opened_at != opening)})
    inputs = inputs.model_copy(update={"streams": (partial, inputs.stream("1d"))})
    inputs = _change_bar(inputs, "15m", opening + 1800, open=107, high=110, low=104, close=108)
    inputs = _change_bar(inputs, "15m", opening + 2700, open=111, high=115, low=105, close=112)
    output = run(inputs, cancelled=lambda: False)
    panel, = output["custom_chart"]["panels"]
    assert not any(row["complete_so_far"] for row in panel["daily_pairs"]["snapshots"])
    assert [row["action"] for row in output["signals"] if row["time"] == opening + 2700] == ["BUY", "SELL"]
