"""Trade Empire 056’s four-hour Rolling Z-score research applications."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, observation, result
from core.independent_experiments.z_math import (
    Settings, ZPoint, confirmed_price_pivots, divergence_guides, oscillator, rolling_scores,
)

SOURCE_ID = "056-trade-empire-19ovVRNftK"
REQUIREMENTS: tuple[Interval, ...] = ("4h", "1h")
SOURCE = {
    "id": SOURCE_ID, "version": "056-rolling-z-v7", "code_sha256": file_digest(__file__),
    "video_sha256": "55ae753d464464ccd27507828891b80a04308b156148e1f5f8de62a3a56427bf",
    "writeup_sha256": "e2a4d7c550fd400dbc55c4e39494b96819dccdf72943da50ab07c29ea6190dc5",
    "pine_sha256": file_digest(str(Path(__file__).with_suffix(".pine"))),
    "indicator": "Rolling Z-Score Trend [QuantAlgo] (Pine v6)",
    "example_instrument": "EUR/USD (4h)",
}
FORMULA = "frames/11-0115.95s.jpg"
PANE = "frames/07-0073.79s.jpg"
TABLE = "frames/16-0168.65s.jpg"
DIVERGENCE = "frames/21-0221.36s.jpg"
PRESETS = {
    "baseline": Settings(50, 3, 2),
    "major-fx": Settings(60, 3, 1.8),
    "crypto": Settings(30, 3, 2.5),
    "gold": Settings(40, 3, 2),
    "spy-qqq": Settings(50, 3, 1.6),
}
EVIDENCE = (
    evidence_row("056.formula", "Verified", "Supplied Pine source and video 117.25–117.78s",
                 "Close SMA, population deviation, zero fallback, EMA3 and first difference. Columns plot 3× momentum.",
                 "rolling_scores", "test_z_population_reversion_and_causality"),
    evidence_row("056.reversion", "Verified", "Video 156–202s",
                 "Short example Z +2.06, momentum −0.06. Long example Z −2.14, momentum +0.09. First objective at zero. The speaker describes a stop at 2.5 Z or farther.",
                 "_trade_rules", "test_056_video_readings_and_exact_z_exits"),
    evidence_row("056.divergence", "Unresolved", DIVERGENCE + " and Applications 2 and 3",
                 "Lower price lows with higher Z lows are called bearish. Compare corresponding price and Z highs/lows. Pivot selection, confirmation and orders are unspecified.",
                 "confirmed_price_pivots", "test_z_divergence_waits_for_pivot_confirmation"),
    evidence_row("056.divergence.momentum", "Verified", "Video 223–228s and 240–244s",
                 "Weaker green columns at higher price highs or weaker red columns at lower lows support divergence.",
                 "divergence_guides", "test_056_divergence_records_optional_momentum_confirmation"),
    evidence_row("056.trend", "Verified", "Video 255–285s",
                 "Sustained Z above +1 with strong green columns. The alignment example shows +1.35 on 4h and +2.43 on 1h. Only the hourly reading exceeds +2.",
                 "_trade_rules", "test_z_confluence_uses_completed_frames"),
    evidence_row("056.trend.orders", "Unresolved", "Applications 2 and 3",
                 "The narrator leaves the bar count, minimum column height and trend exit unspecified.",
                 "_trade_rules", "test_z_population_reversion_and_causality"),
    evidence_row("056.fills", "Unresolved", "Application 1: mean reversion",
                 "Z exits do not define a price or a broker order. Entry fills, conversion to price, timing and sizing are unspecified.",
                 "run", "test_z_population_reversion_and_causality"),
    evidence_row("056.presets", "Alternative", "Baseline and market-specific settings stated",
                 "50/3/±2 baseline, FX 60/3/±1.8, crypto 30/±2.5, gold 40/±2, SPY/QQQ 50/±1.6.",
                 "PRESETS", "test_z_programs_are_independent"),
    evidence_row("056.panes", "Verified", PANE + " and " + TABLE,
                 "Price above a synchronized signed Z and momentum pane. Dashed zero, colored bands and Metric/Value/Trend/Change table.",
                 "oscillator", "test_z_population_reversion_and_causality"),
)
ASSUMPTIONS = (
    "Pine zero fallback seeds EMA before lookback readiness. Signals wait for a populated window.",
    "Confluence compares a completed 1h close to the latest 4h reading already available, which can be from the previous session.",
    "Use a fresh turning signal between the selected extreme and the adverse boundary, the greater of 2.5 or the extreme plus 0.5 in absolute Z units. "
    "Exit a reversion on a 4h close at or past zero or the adverse boundary.",
    "Enter trend longs after at least three consecutive closes each above +1 Z with positive momentum. Exit on a close at or below +1. "
    "Use a 20-session time cap for all three variants.",
    "Confluence and divergence are diagnostics. Without supplied anchors, compare successive strict price pivots "
    "against Z on the corresponding bars. Record weaker same-sign momentum columns as optional confirmation. "
    "Each pivot requires one completed neighboring bar on each side.",
    EXECUTION_ASSUMPTION,
)


def _trade_rules(inputs: RunInputs, output: ExperimentOutput, primary: list[ZPoint],
                 hourly: list[ZPoint], settings: Settings, cancelled: Callable[[], bool], *,
                 trend_exit_z: float = 1.0) -> None:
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
            if z <= trend_exit_z:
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
                inputs, point.bar, "z-trend", "OBSERVE", "aligned-extremes",
                {"z_1h": point.z, "z_4h": higher.z, "4h_time": higher.bar.opened_at,
                 "4h_first_known_at": higher.bar.available_at, "extreme_z": settings.extreme}))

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
        raise ValueError(f"Unknown 056 preset {inputs.preset}")
    settings = PRESETS[inputs.preset]
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    output["evidence"].update(preset=inputs.preset, settings=asdict(settings),
                              divergence_relationships=["higher price high / lower Z high", "lower price low / higher Z low"])
    primary = rolling_scores(inputs.stream("4h").bars, settings, cancelled)
    hourly = rolling_scores(inputs.stream("1h").bars, settings, cancelled)
    pivot_inputs = inputs if inputs.pivot_pairs else inputs.model_copy(update={"pivot_pairs": confirmed_price_pivots(primary, cancelled)})
    guides = divergence_guides(pivot_inputs, primary, include_momentum=True)
    _trade_rules(inputs, output, primary, hourly, settings, cancelled)
    referenced_bars = {anchor["time"] for guide in guides for anchor in guide["price"]}
    referenced_bars.update(row["evidence"]["4h_time"] for row in output["logs"]
                           if row["status"] == "aligned-extremes")
    visible = [point for point in primary if inputs.includes(point.bar) or point.bar.opened_at in referenced_bars]
    ready = sum(point.ready and inputs.includes(point.bar) for point in primary)
    if not ready:
        output["coverage"]["reason"] = (
            inputs.stream("4h").reason or
            f"No 4h close inside the evaluation dates with {settings.lookback} completed bars of history"
        )
    elif not output["signals"]:
        output["coverage"]["reason"] = "No entry qualified on the eligible 4h closes."
    elif all(signal.get("reason") == "Borrow inventory unavailable" for signal in output["signals"]):
        output["coverage"]["reason"] = "Only short entries qualified. This run excluded short borrowing."
    elif all(signal["status"] == "ineligible" for signal in output["signals"]):
        reasons = sorted({signal["reason"] for signal in output["signals"]})
        output["coverage"]["reason"] = "All qualifying entries were ineligible. " + ". ".join(reasons) + "."
    elif not output["trades"] and not output["positions"]:
        output["coverage"]["reason"] = "An entry signal qualified, but no order filled. See Logs for execution details."
    for guide in guides:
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
                 "oscillator": {**oscillator(visible, settings.extreme, momentum_scale=3),
                                "style": "quantalgo", "band_limit": 4}, "guides": guides}
        output["custom_chart"] = chart_spec(output, layout="oscillator", frames=[PANE, FORMULA, TABLE, DIVERGENCE],
                                            series={"4h": candles(point.bar for point in visible)}, panels=[panel])
        output["result_kinds"].append("chart")
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
