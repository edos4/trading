"""Trade Empire 145’s own four-hour Rolling Z-Score Trend lesson."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict
from typing import Callable

from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, observation, result
from core.independent_experiments.z_math import (
    Settings, ZPoint, confirmed_price_pivots, divergence_guides, oscillator, rolling_scores,
)

SOURCE_ID = "145-trade-empire-1NmDLGezkV"
REQUIREMENTS: tuple[Interval, ...] = ("4h", "1h")
SOURCE = {
    "id": SOURCE_ID, "version": "145-z-trend-v5", "code_sha256": file_digest(__file__),
    "video_sha256": "0491eef6da2e2495e74b58d753f0745ebf3950d7b4a5031e577ce4275f41c341",
    "writeup_sha256": "9a5b8633527c4d7a71e9904181d4ac897e0fb4591a4a04d4271d9cf7355de1ae",
    "example_instrument": "EUR/USD (4h)",
}
FORMULA = "frames/11-0115.94s.jpg"
PANE = "frames/07-0073.78s.jpg"
TABLE = "frames/15-0158.09s.jpg"
TREND_TABLE = "frames/24-0252.95s.jpg"
DIVERGENCE = "frames/21-0221.33s.jpg"
PRESETS = {
    "baseline": Settings(50, 3, 2),
    "major-fx": Settings(60, 3, 1.8),
    "crypto": Settings(30, 3, 2.5),
    "gold": Settings(40, 3, 2),
    "spy-qqq": Settings(50, 3, 1.6),
}
EVIDENCE = (
    evidence_row("145.formula", "Verified", FORMULA + " and video 117.25–117.78s",
                 "Close SMA, population deviation, zero fallback, EMA3 and first difference.",
                 "rolling_scores", "test_z_population_reversion_and_causality"),
    evidence_row("145.reversion", "Verified", "How to use or reproduce the lesson, item 2",
                 "Short above +2 with negative momentum, long below −2 with positive momentum. Zero first objective and adverse ±2.5 in Z units.",
                 "_trade_rules", "test_z_population_reversion_and_causality"),
    evidence_row("145.divergence", "Unresolved", DIVERGENCE + " and How to use or reproduce the lesson, item 3",
                 "The narration calls lower price lows with higher Z lows bearish. The writeup identifies that pattern as bullish divergence. Pivot selection, confirmation and orders are unspecified.",
                 "confirmed_price_pivots", "test_z_divergence_waits_for_pivot_confirmation"),
    evidence_row("145.divergence.momentum", "Verified", "Video 223–228s and 240–244s",
                 "Weaker green momentum at higher highs or weaker red momentum at lower lows supports divergence.",
                 "divergence_guides", "test_145_divergence_records_optional_momentum_confirmation"),
    evidence_row("145.trend", "Verified", "How to use or reproduce the lesson, items 3–4",
                 "Bullish strength above +1 with positive columns. 1h/4h same-direction extremes are a separate check.",
                 "_trade_rules", "test_z_confluence_uses_completed_frames"),
    evidence_row("145.trend.orders", "Unresolved", "How to use or reproduce the lesson, items 3–4",
                 "No number of consecutive readings or position exit is given.",
                 "_trade_rules", "test_z_trend_and_adverse_reversion_exit_use_completed_z"),
    evidence_row("145.fills", "Unresolved", "How to use or reproduce the lesson, item 2",
                 "Z exits do not define a price or a broker order. Entry fills, conversion to price, timing and sizing are unspecified.",
                 "_trade_rules", "test_z_trend_and_adverse_reversion_exit_use_completed_z"),
    evidence_row("145.presets", "Alternative", "Formula and alternative presets",
                 "50/3/±2 baseline, FX 60/3/±1.8, crypto 30/±2.5, gold 40/±2, SPY/QQQ 50/±1.6.",
                 "PRESETS", "test_z_presets_apply_to_the_indicator_and_chart"),
    evidence_row("145.panes", "Verified", PANE + ", " + TABLE + " and " + TREND_TABLE,
                 "Price above a synchronized signed Z and momentum pane. The 252.95s table shows positive Z with negative change and negative momentum with positive change.",
                 "oscillator", "test_145_anchored_divergence_and_table"),
)
ASSUMPTIONS = (
    "Pine zero fallback seeds EMA before lookback readiness. Signals wait for a populated window.",
    "Smoothing 3 carries over to crypto, gold and SPY/QQQ presets.",
    "Confluence compares a completed 1h close to the latest 4h reading already available.",
    "Use a fresh turning signal between the selected extreme and the adverse boundary, the greater of 2.5 or the extreme plus 0.5 in absolute Z units. "
    "Exit a reversion on a 4h close at or past zero or the adverse boundary.",
    "Enter trend longs after three consecutive completed bars each above +1 Z with positive momentum. Exit on a close at or below +1. "
    "Use a 20-session time cap for all three variants.",
    "Confluence and divergence are diagnostics. Without supplied anchors, compare successive strict price pivots "
    "against Z on the corresponding bars. Each pivot requires one completed neighboring bar on each side. "
    "Weaker same-sign momentum at the second pivot provides optional confirmation.",
    EXECUTION_ASSUMPTION,
)


def _trade_rules(inputs: RunInputs, output: ExperimentOutput, primary: list[ZPoint],
                 hourly: list[ZPoint], settings: Settings, cancelled: Callable[[], bool]) -> None:
    bars = tuple(point.bar for point in primary)
    long_entries, short_entries, trend_entries = {}, {}, {}
    long_exits, short_exits, trend_exits = {}, {}, {}
    adverse = max(2.5, settings.extreme + .5)
    trend_streak = 0
    previous = (False, False, False)
    for point in primary:
        if not point.ready:
            continue
        z, momentum = point.z, point.momentum or 0.0
        trend_streak = trend_streak + 1 if z > 1 and momentum > 0 else 0
        qualifies = (-adverse < z < -settings.extreme and momentum > 0,
                     settings.extreme < z < adverse and momentum < 0,
                     trend_streak >= 3)
        if inputs.includes(point.bar):
            at = point.bar.opened_at
            reading = point.readings()
            if qualifies[0] and not previous[0]:
                long_entries[at] = (1, {**reading, "objective_z": 0.0, "adverse_z": -adverse})
            if qualifies[1] and not previous[1]:
                short_entries[at] = (-1, {**reading, "objective_z": 0.0, "adverse_z": adverse})
            if qualifies[2] and not previous[2]:
                trend_entries[at] = (1, {**reading, "bars_above_one": trend_streak})
            if z >= 0:
                long_exits[at] = {**reading, "z_exit": "zero-objective", "trigger_z": 0.0}
            elif z <= -adverse:
                long_exits[at] = {**reading, "z_exit": "adverse-boundary", "trigger_z": -adverse}
            if z <= 0:
                short_exits[at] = {**reading, "z_exit": "zero-objective", "trigger_z": 0.0}
            elif z >= adverse:
                short_exits[at] = {**reading, "z_exit": "adverse-boundary", "trigger_z": adverse}
            if z <= 1:
                trend_exits[at] = reading
        previous = qualifies

    times = [point.bar.available_at for point in primary]
    for point in hourly:
        if not point.ready or not inputs.includes(point.bar):
            continue
        index = bisect_right(times, point.bar.available_at) - 1
        if index < 0 or not primary[index].ready:
            continue
        higher = primary[index]
        if min(point.z, higher.z) > settings.extreme or max(point.z, higher.z) < -settings.extreme:
            output["logs"].append(observation(
                inputs, point.bar, "z-confluence", "OBSERVE", "aligned-extremes",
                {"z_1h": point.z, "z_4h": higher.z, "4h_time": higher.bar.opened_at,
                 "4h_first_known_at": higher.bar.available_at}))

    panels = [trade_panel(name, bars, entries, exits=exits, warmup=settings.lookback - 1, hold_sessions=20)
              for name, entries, exits in (
                  ("z-reversion-long", long_entries, long_exits),
                  ("z-reversion-short", short_entries, short_exits),
                  ("z-trend", trend_entries, trend_exits),
              )]
    replay_intraday(inputs, output, bars, panels, cancelled=cancelled)


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    if inputs.preset not in PRESETS:
        raise ValueError(f"Unknown 145 preset {inputs.preset}")
    settings = PRESETS[inputs.preset]
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    output["evidence"].update(preset=inputs.preset, settings=asdict(settings),
                              divergence_relationships=["higher price high / lower Z high", "lower price low / higher Z low"])
    primary = rolling_scores(inputs.stream("4h").bars, settings, cancelled)
    hourly = rolling_scores(inputs.stream("1h").bars, settings, cancelled)
    pivot_inputs = inputs if inputs.pivot_pairs else inputs.model_copy(update={
        "pivot_pairs": confirmed_price_pivots(primary, cancelled),
    })
    guides = divergence_guides(pivot_inputs, primary, include_momentum=True)
    guide_times = {anchor["time"] for guide in guides for anchor in guide["price"]}
    visible = [point for point in primary if inputs.includes(point.bar) or point.bar.opened_at in guide_times]
    _trade_rules(inputs, output, primary, hourly, settings, cancelled)
    ready = sum(point.ready and inputs.includes(point.bar) for point in primary)
    if not ready:
        output["coverage"]["reason"] = (
            inputs.stream("4h").reason or
            f"No 4h close inside the evaluation dates with {settings.lookback} completed bars of history"
        )
    elif not output["signals"]:
        output["coverage"]["reason"] = "No entry qualified on the eligible 4h closes."
    elif all(signal["status"] == "ineligible" for signal in output["signals"]):
        output["coverage"]["reason"] = "Only short entries qualified. This run excluded short borrowing."
    elif not output["trades"] and not output["positions"]:
        output["coverage"]["reason"] = "An entry signal qualified, but no order filled. See Logs for execution details."
    for guide in guides:
        guide["divergence"] = "bearish" if guide["kind"] == "highs" else "bullish"
        guide["momentum_at_pivots"] = [anchor["value"] for anchor in guide["momentum"]]
        output["logs"].append({"symbol": inputs.symbol, "variant": "z-divergence",
                               "date": guide["date"], "time": guide["price"][-1]["time"],
                               "first_known_at": guide["first_known_at"], "timestamp": guide["first_known_at"],
                               "action": "OBSERVE", "status": "anchored-divergence", "evidence": guide})
    if not output["performance"]:
        output["coverage"]["reason"] = (inputs.stream("4h").reason
                                        or f"Requires {settings.lookback} completed 4h bars")
    if visible:
        panel = {"id": "z-reversion", "title": "Rolling Z-Score Trend", "interval": "4h",
                 "palette": {"background": "#1a223d", "up": "#52e735", "down": "#db3450"},
                 "trade_variants": ["z-reversion-long", "z-reversion-short", "z-trend"],
                 "oscillator": oscillator(visible, settings.extreme), "guides": guides}
        output["custom_chart"] = chart_spec(output, layout="oscillator", frames=[PANE, FORMULA, TABLE, DIVERGENCE, TREND_TABLE],
                                            series={"4h": candles(point.bar for point in visible)}, panels=[panel])
        output["result_kinds"].append("chart")
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
