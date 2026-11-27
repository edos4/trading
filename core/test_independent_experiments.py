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
    closed, = output["trades"]
    assert closed["signal_time"] == entry["first_known_at"] < closed["entry_time"]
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


def test_110_session_sequence_and_volume():
    from core.independent_experiments import exp_110_prior_day_box as program

    inputs = fixture_inputs("110")
    output = program.run(inputs, cancelled=lambda: False)
    opening, _ = history.cash_bounds("us", inputs.start_date)
    first, later = [row for row in output["signals"] if row["variant"] == "box-edge-rejection"]
    candidate = next(row for row in output["signals"] if row["variant"] == "box-edge-rejection-2r")
    assert candidate["time"] == first["time"]
    setup = candidate["evidence"]
    assert setup["target_r"] == 2 and setup["take_profit"] is None
    assert [first["time"], later["time"]] == [opening+2700, opening+6300]
    assert first["action"] == "SELL" and first["status"] == "ineligible"
    reading = dict(first["evidence"])
    assert reading.pop("patterns") == ["bearish-engulfing"]
    assert reading == pytest.approx({
        "prior_high": 120.0, "prior_low": 100.0, "midpoint": 110.0, "midpoint_visit_time": opening+1800,
        "session_open": 112.0, "edge": 115.0, "volume": 191.0, "volume_sma20": 95.05,
        "stop_loss": 120.12, "take_profit": 110.0,
    })
    assert not output["trades"] and output["performance"]["box-edge-rejection"]["net_pnl"] == 0
    panel, = output["custom_chart"]["panels"]
    assert (panel["daily_pairs"]["offset"], panel["daily_pairs"]["width"]) == (20, 30)
    assert panel["daily_pairs"]["snapshots"][3]["midpoint"] == 110
    assert panel["daily_pairs"]["snapshots"][3]["developing"]["high"] == 116
    assert panel["daily_pairs"]["snapshots"][8]["developing"]["high"] == 125
    equality = _change_bar(inputs, "15m", first["time"], volume=190)
    assert all(row["time"] != first["time"] for row in program.run(equality, cancelled=lambda: False)["signals"])
    delayed = _change_bar(inputs, "15m", opening + 900, available_at=first["time"] + 1)
    assert all(row["time"] != first["time"] for row in program.run(delayed, cancelled=lambda: False)["signals"])
    no_midpoint = _change_bar(inputs, "15m", opening+900, low=111)
    reordered = program.run(no_midpoint, cancelled=lambda: False)
    assert all(row["time"] != first["time"] for row in reordered["signals"])
    assert any(row["status"] == "ambiguous" and row["time"] == first["time"] for row in reordered["logs"])
    for offset in (2700, 3600, 4500, 6300, 7200):
        no_midpoint = _change_bar(no_midpoint, "15m", opening + offset, low=111)
    assert not program.run(no_midpoint, cancelled=lambda: False)["signals"]
    outside_open = _change_bar(inputs, "15m", opening, open=121, high=121)
    assert not program.run(outside_open, cancelled=lambda: False)["signals"]
    _assert_cli_parity(program, "110")


def test_110_wicks_and_engulfing():
    from core.independent_experiments import exp_110_prior_day_box as program
    from core.independent_experiments.contracts import Bar

    baseline = fixture_inputs("110").stream("15m").bars[0].model_dump()

    def bar(open_, high, low, close):
        return Bar.model_validate(dict(baseline, open=open_, high=high, low=low, close=close))

    assert program._patterns(bar(102, 103, 97, 103), None) == (["hammer"], [])
    assert program._patterns(bar(102, 103, 100, 103), None) == ([], [])
    assert program._patterns(bar(103, 108, 102, 102), None) == ([], ["shooting-star"])
    assert "bullish-engulfing" in program._patterns(bar(102, 104, 101, 104), bar(104, 105, 101, 102))[0]
    assert "bearish-engulfing" in program._patterns(bar(104, 105, 102, 102), bar(102, 104, 101, 104))[1]


def test_110_final_bar_setup_expires_before_the_next_session():
    from core.experiments.history import shift_session
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    for offset in (2700, 4500, 6300):
        inputs = _change_bar(inputs, "15m", opening + offset, volume=90)
    end = shift_session("us", inputs.start_date, 1)
    next_open, _ = history.cash_bounds("us", end)
    stream = inputs.stream("15m")
    final = stream.bars[-1].model_copy(update={"open": 116., "high": 119., "low": 110.,
                                              "close": 111., "volume": 200.})
    next_bar = final.model_copy(update={"session_date": end, "opened_at": next_open,
                                        "closed_at": next_open + 900, "available_at": next_open + 900,
                                        "open": 113., "high": 114., "low": 112., "close": 113.})
    extended = inputs.model_copy(update={"end_date": end,
        "streams": (stream.model_copy(update={"bars": (*stream.bars[:-1], final, next_bar)}), inputs.stream("1d")),
        "execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    output = run(extended, cancelled=lambda: False)
    assert len(output["signals"]) == 2
    assert all(row["status"] == "entry-queued" and row["first_known_at"] == final.closed_at
               for row in output["signals"])
    expired = [row for row in output["logs"] if row["status"] == "expired"]
    assert len(expired) == 2
    assert all(row["signal_time"] == final.closed_at and row["timestamp"] == next_open for row in expired)
    assert not output["positions"] and not output["trades"]


@pytest.mark.parametrize("mirror", [False, True])
def test_110_opposite_edges_can_both_fill_to_the_midpoint(mirror):
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    inputs = _change_bar(inputs, "15m", opening + 6300, volume=90)
    if mirror:
        streams = tuple(stream.model_copy(update={"bars": tuple(bar.model_copy(update={
            "open": 220 - bar.open, "high": 220 - bar.low, "low": 220 - bar.high, "close": 220 - bar.close,
        }) for bar in stream.bars)}) for stream in inputs.streams)
        inputs = inputs.model_copy(update={"streams": streams})
    inputs = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={
        "short_policy": "assume-borrow", "participation": 0.1, "position_notional": 500,
    })})
    output = run(inputs, cancelled=lambda: False)
    closed, = [row for row in output["trades"] if row["variant"] == "box-edge-rejection"]
    assert closed["action"] == ("BUY" if mirror else "SELL")
    assert closed["entry_time"] == opening + 3600
    assert closed["exit_reason"] == "setup-target" and closed["exit_reference_price"] == 110
    panel, = output["custom_chart"]["panels"]
    assert panel["show_trade_bracket"]
    assert panel["midpoint_style"] == "dotted" and panel["midpoint_color"] == "#9c27b080"
    two_r, = [row for kind in ("trades", "positions") for row in output[kind]
              if row["variant"] == "box-edge-rejection-2r"]
    assert two_r["take_profit"] == pytest.approx(
        two_r["entry_price"] + 2 * (two_r["entry_price"] - two_r["stop_loss"]))
    assert set(panel["trade_variants"]) == {closed["variant"], two_r["variant"]}


def test_110_two_r_can_qualify_after_midpoint_target_has_passed():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs = fixture_inputs("110")
    opening, _ = history.cash_bounds("us", inputs.start_date)
    rejection = opening + 2700
    inputs = _change_bar(inputs, "15m", rejection, low=109, close=109)
    output = run(inputs, cancelled=lambda: False)
    assert [row["variant"] for row in output["signals"] if row["time"] == rejection] == [
        "box-edge-rejection-2r"]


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
    histogram = {point["time"]: point for point in panel["oscillator"]["histogram"]["data"]}
    for index in (54, 66):
        guide, = [g for g in panel["guides"] if g["price"][-1]["time"] == bars[index].opened_at]
        assert guide["momentum"] == [histogram[anchor["time"]] for anchor in guide["price"]]
        assert guide["momentum_confirms"] is True

    changed = _change_bar(inputs, "4h", bars[54].opened_at, close=110)
    guides = run(changed, cancelled=lambda: False)["custom_chart"]["panels"][0]["guides"]
    assert next(g for g in guides if g["kind"] == "highs")["momentum_confirms"] is False


def test_056_divergence_records_optional_momentum_confirmation():
    from core.independent_experiments.exp_056_rolling_z import run

    _assert_optional_momentum_confirmation(fixture_inputs("056"), run)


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
    stopped, = [trade for trade in run(adverse_tape, cancelled=lambda: False)["trades"]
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
    assert one["custom_chart"]["panels"][0]["oscillator"] == two["custom_chart"]["panels"][0]["oscillator"]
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

    broken = _change_bar(inputs, "1h", failure.opened_at, close=99.9, low=99.4)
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


def test_048_geometry_and_later_retests():
    from core.independent_experiments import exp_048_fvg_retest as program

    inputs = fixture_inputs("048")
    result = program.run(inputs, cancelled=lambda: False)
    first, second, third = inputs.stream("1h").bars[:3]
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
    assert formation_box["end"] == inputs.stream("1h").bars[3].opened_at
    assert active["end"] == invalidation["time"]
    assert inverse["start"] == invalidation["first_known_at"] > active["end"]
    assert all(row["time"] >= formation["first_known_at"] for row in events[1:])
    assert any(row["status"] == "gap-formed" and row["action"] == "BEARISH" for row in result["logs"])
    trade, = [row for row in result["trades"] if row["variant"] == "fvg-1h"]
    assert trade["evidence"]["zone_id"] == zone["zone_id"]
    assert trade["signal_time"] == events[1]["first_known_at"] == trade["entry_time"]
    assert trade["evidence"]["rejection_level"] == zone["gap_high"]
    assert trade["exit_reason"] == "setup-stop" and trade["stop_loss"] == pytest.approx(97 * .999)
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

    inputs = fixture_inputs("048")
    first_return, midpoint_bar = inputs.stream("15m").bars[12:14]
    formation = inputs.stream("1h").bars[2]
    result = run(inputs, cancelled=lambda: False)
    limit, = [row for row in result["trades"] if row["variant"] == "fvg-1h-midpoint-limit"]
    assert limit["entry_price"] == limit["entry_reference_price"] == 102
    assert limit["signal_time"] == formation.available_at
    assert limit["entry_bar_time"] == midpoint_bar.opened_at and limit["entry_time"] == midpoint_bar.closed_at

    # A wick crosses the midpoint and the target, but the close does not confirm a reversal.
    no_rejection = _change_bar(inputs, "15m", first_return.opened_at, low=104.5)
    no_rejection = _change_bar(no_rejection, "15m", midpoint_bar.opened_at, low=101, close=101, high=111)
    edited = run(no_rejection, cancelled=lambda: False)
    assert not any(row["variant"] == "fvg-1h" and row["action"] == "BUY" for row in edited["signals"])
    limit, = edited["trades"]
    assert limit["variant"] == "fvg-1h-midpoint-limit" and limit["exit_reason"] == "setup-stop"
    assert limit["exit_time"] > midpoint_bar.closed_at

    marketable = _change_bar(no_rejection, "15m", midpoint_bar.opened_at, open=101, high=106)
    limit, = run(marketable, cancelled=lambda: False)["trades"]
    assert 101 < limit["entry_price"] < 102 and limit["entry_time"] == midpoint_bar.opened_at

    borrowed = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    short, = run(borrowed, cancelled=lambda: False)["positions"]
    assert short["variant"] == "fvg-1h-midpoint-limit" and short["action"] == "SELL"
    assert short["entry_price"] == short["evidence"]["midpoint"]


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
    tape = inputs.model_copy(update={"streams": (four_hour, inputs.stream("15m"))})
    armed = formations[-1].available_at
    tape = _change_bar(tape, "15m", armed, open=98, high=99)
    result = run(tape, cancelled=lambda: False)
    assert set(result["variants"]) == {"fvg-4h", "fvg-4h-midpoint-limit"}
    trade, = result["trades"]
    assert trade["variant"] == "fvg-4h-midpoint-limit" and trade["signal_time"] == armed
    assert trade["entry_time"] == armed and trade["entry_reference_price"] == 98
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
    assert evaluated["variants"]["fvg-1h"]["status"] == "completed"


def test_110_marks_missing_session_bars_and_respects_market_eligibility():
    from core.independent_experiments.exp_110_prior_day_box import run

    inputs = fixture_inputs("110")
    intraday = inputs.stream("15m")
    open_stamp = history.cash_bounds("us", inputs.start_date)[0]
    incomplete = intraday.model_copy(update={"bars": tuple(
        bar for bar in intraday.bars if bar.opened_at != open_stamp)})
    partial = inputs.model_copy(update={"streams": (incomplete, inputs.stream("1d"))})
    evaluated = run(partial, cancelled=lambda: False)
    assert not evaluated["signals"]
    pairs = evaluated["custom_chart"]["panels"][0]["daily_pairs"]["snapshots"]
    assert not any(row["complete_so_far"] for row in pairs)

    borrowed = inputs.model_copy(update={"execution": inputs.execution.model_copy(update={"short_policy": "assume-borrow"})})
    borrowed_output = run(borrowed, cancelled=lambda: False)
    assert borrowed_output["signals"][0]["status"] == "entry-queued"
    closed, = [row for row in borrowed_output["trades"] if row["variant"] == "box-edge-rejection"]
    assert closed["action"] == "SELL" and closed["entry_time"] >= closed["signal_time"]

    def ph_bar(bar, *, daily=False):
        us_open, _ = history.cash_bounds("us", bar.session_date)
        ph_open, ph_close = history.cash_bounds("ph", bar.session_date)
        offset = ph_open - us_open
        closed = ph_close if daily else bar.closed_at + offset
        return bar.model_copy(update={"opened_at": bar.opened_at + offset, "closed_at": closed, "available_at": closed})

    ph_quarters = tuple(ph_bar(bar) for bar in intraday.bars
                        if (bar.opened_at - history.cash_bounds("us", bar.session_date)[0]) // 900 in
                        {*range(10), *range(14, 22)})
    ph_daily = tuple(ph_bar(bar, daily=True) for bar in inputs.stream("1d").bars)
    ph = RunInputs(market="ph", symbol="BDO.PS", session_tz="Asia/Manila", calendar="pse-cash-v1",
                   start_date=inputs.start_date, end_date=inputs.end_date, execution=borrowed.execution,
                   streams=(FrozenStream(interval="1d", bars=ph_daily), FrozenStream(interval="15m", bars=ph_quarters)))
    ph_output = run(ph, cancelled=lambda: False)
    assert ph_output["signals"][0]["reason"] == "PH book is long-only"
    assert ph_output["trades"] == []
