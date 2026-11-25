"""Trade Empire 056’s four-hour Rolling Z-score research applications."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict
from typing import Callable

from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, observation, result, study
from core.independent_experiments.z_math import Settings, ZPoint, divergence_guides, oscillator, rolling_scores

SOURCE_ID = "056-trade-empire-19ovVRNftK"
REQUIREMENTS: tuple[Interval, ...] = ("4h", "1h")
SOURCE = {
    "id": SOURCE_ID, "version": "056-rolling-z-v1", "code_sha256": file_digest(__file__),
    "video_sha256": "55ae753d464464ccd27507828891b80a04308b156148e1f5f8de62a3a56427bf",
    "writeup_sha256": "b5069b6991f8468514cfb11bd82d82d3121c7020a3d7b9b3d3e44769f0039b98",
    "example_instrument": "EUR/USD (4h)",
}
FORMULA = "frames/11-0115.95s.jpg"
PANE = "frames/07-0073.79s.jpg"
TABLE = "frames/16-0168.65s.jpg"
PRESETS = {
    "baseline": Settings(50, 3, 2),
    "major-fx": Settings(60, 3, 1.8),
    "crypto": Settings(30, 3, 2.5),
    "gold": Settings(40, 3, 2),
    "spy-qqq": Settings(50, 3, 1.6),
}
EVIDENCE = (
    evidence_row("056.formula", "Verified", FORMULA + " and video 117.25–117.78s",
                 "Close SMA, population deviation, zero fallback, EMA3 and first difference.",
                 "rolling_scores", "test_056_population_reversion_and_causality"),
    evidence_row("056.reversion", "Verified", "Application 1: mean reversion",
                 "Short above +2 with negative momentum, long below −2 with positive momentum. Zero first objective and adverse ±2.5 in Z units.",
                 "_reversion", "test_056_population_reversion_and_causality"),
    evidence_row("056.divergence", "Unresolved", "Applications 2 and 3",
                 "Lower price lows with higher Z lows are called bearish. Compare corresponding price and Z highs/lows. Pivot selection, confirmation and orders are unspecified.",
                 "run", "test_056_population_reversion_and_causality"),
    evidence_row("056.trend", "Verified", "Applications 2 and 3",
                 "Bullish strength above +1 with positive columns. 1h/4h same-direction extremes are a separate check.",
                 "_trend", "test_z_confluence_uses_completed_frames"),
    evidence_row("056.trend.orders", "Unresolved", "Applications 2 and 3",
                 "No number of consecutive readings or position exit is given.",
                 "_trend", "test_056_population_reversion_and_causality"),
    evidence_row("056.fills", "Unresolved", "Application 1: mean reversion",
                 "Z exits do not define a price or a broker order. Entry fills, conversion to price, timing and sizing are unspecified.",
                 "run", "test_056_population_reversion_and_causality"),
    evidence_row("056.presets", "Alternative", "Baseline and market-specific settings stated",
                 "50/3/±2 baseline, FX 60/3/±1.8, crypto 30/±2.5, gold 40/±2, SPY/QQQ 50/±1.6.",
                 "PRESETS", "test_z_programs_are_independent"),
    evidence_row("056.panes", "Verified", PANE + " and " + TABLE,
                 "Price above a synchronized signed Z and momentum pane. Dashed zero, colored bands and Metric/Value/Trend/Change table.",
                 "oscillator", "test_056_population_reversion_and_causality"),
)
ASSUMPTIONS = (
    "Pine zero fallback seeds EMA before lookback readiness. Signals wait for a populated window.",
    "Smoothing 3 carries over to crypto, gold and SPY/QQQ presets.",
    "Confluence compares a completed 1h close to the latest 4h reading already available.",
    "The adverse boundary is recorded at ±2.5 Z, and the objective at zero Z.",
)


def _reversion(point: ZPoint, prior: ZPoint | None, threshold: float) -> list[tuple[str, str]]:
    z, m = point.z, point.momentum
    checks = []
    if m is not None and z < -threshold and m > 0:
        checks.append(("BULLISH", "reversion-long-context"))
    if m is not None and z > threshold and m < 0:
        checks.append(("BEARISH", "reversion-short-context"))
    if prior and prior.ready:
        for level in sorted({-2.5, -threshold, 0.0, threshold, 2.5}):
            if prior.z < level <= z or prior.z > level >= z:
                checks.append(("OBSERVE", f"crossed-z-{level:+g}"))
    return checks


def _trend(inputs: RunInputs, output: ExperimentOutput, primary: list[ZPoint],
           hourly: list[ZPoint], extreme: float) -> None:
    streak = 0
    for point in primary:
        streak = streak + 1 if point.ready and point.z > 1 else 0
        if streak and (point.momentum or 0) > 0 and inputs.includes(point.bar):
            output["signals"].append(observation(inputs, point.bar, "z-trend", "OBSERVE", "positive-trend-context",
                                                 {**point.readings(), "bars_above_one": streak}))
    times = [point.bar.available_at for point in primary]
    eligible = 0
    for point in hourly:
        if not point.ready or not inputs.includes(point.bar):
            continue
        previous = bisect_right(times, point.bar.available_at) - 1
        if previous < 0 or not primary[previous].ready:
            continue
        eligible += 1
        higher = primary[previous]
        if min(point.z, higher.z) > extreme or max(point.z, higher.z) < -extreme:
            output["signals"].append(observation(
                inputs, point.bar, "z-confluence", "OBSERVE", "aligned-extremes",
                {"z_1h": point.z, "z_4h": higher.z, "4h_time": higher.bar.opened_at,
                 "4h_first_known_at": higher.bar.available_at}))
    study(output, "z-confluence", eligible, required_bars=PRESETS[inputs.preset].lookback,
          reason="Completed 1h and 4h scores with full lookback are required for confluence")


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
    guides = divergence_guides(inputs, primary)
    guide_times = {anchor["time"] for guide in guides for anchor in guide["price"]}
    visible = [point for point in primary if inputs.includes(point.bar) or point.bar.opened_at in guide_times]
    ready = sum(point.ready and inputs.includes(point.bar) for point in visible)
    prior = None
    for point in primary:
        if point.ready and inputs.includes(point.bar):
            for side, status in _reversion(point, prior, settings.extreme):
                output["signals"].append(observation(inputs, point.bar, "z-reversion", side, status,
                                                     {**point.readings(), "objective_z": 0.0,
                                                      "adverse_z": -2.5 if side == "BULLISH" else 2.5 if side == "BEARISH" else None}))
        prior = point
    _trend(inputs, output, primary, hourly, settings.extreme)
    reason = inputs.stream("4h").reason or f"Requires {settings.lookback} completed 4h bars"
    study(output, "z-reversion", ready, reason=reason, required_bars=settings.lookback)
    study(output, "z-trend", ready, reason=reason, required_bars=settings.lookback)
    if guides:
        for guide in guides:
            output["signals"].append({"symbol": inputs.symbol, "variant": "z-divergence",
                                      "date": guide["date"], "time": guide["price"][-1]["time"],
                                      "first_known_at": guide["first_known_at"], "timestamp": guide["first_known_at"],
                                      "action": "OBSERVE", "status": "anchored-divergence", "evidence": guide})
        study(output, "z-divergence", len(guides))
    if not ready:
        output["coverage"]["reason"] = reason
    if visible:
        panel = {"id": "z-reversion", "title": "Rolling Z-Score Trend", "interval": "4h",
                 "palette": {"background": "#1a223d", "up": "#52e735", "down": "#db3450"},
                 "oscillator": oscillator(visible, settings.extreme), "guides": guides}
        output["custom_chart"] = chart_spec(output, layout="oscillator", frames=[PANE, FORMULA, TABLE],
                                            series={"4h": candles(point.bar for point in visible)}, panels=[panel])
        output["result_kinds"].append("chart")
    if ready:
        output["result_kinds"].extend(["measurements", "signals"])
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
