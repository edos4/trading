"""Nemo Fx Pro’s bullish EMA alignment and source pullback examples."""
from __future__ import annotations

from typing import Callable

from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, line, observation, result, study
from indicators._math import ema

SOURCE_ID = "353-nemo-fx-pro-1W8y63Jqeg"
REQUIREMENTS: tuple[Interval, ...] = ("1h", "4h")
SOURCE = {
    "id": SOURCE_ID, "version": "353-ema-alignment-v1", "code_sha256": file_digest(__file__),
    "video_sha256": "f56173e60538c3fef7924e2db5211649ed11f12ba5b6ac1aa2a413a89cf359e5",
    "writeup_sha256": "13a4d932d60a0a07edd4f48287e3e9d9af8c8f7e70c39b3f0d41dd58a2b4295b",
    "example_instrument": "Unspecified",
}
FRAME = "frames/00-0000.00s.jpg"
PERIODS = (20, 50, 100)
COLORS = ("#58f46d", "#dc38e9", "#a0ffff")
EVIDENCE = (
    evidence_row("353.alignment", "Verified", FRAME,
                 "EMA20 > EMA50 > EMA100. Use 1h and higher.", "_aligned", "test_353_alignment_chart_and_no_orders"),
    evidence_row("353.chart", "Verified", FRAME,
                 "Yellow up, white down against black. Green EMA20, purple EMA50 and cyan EMA100. Gold BUY circles mark the illustrated pullbacks.",
                 "run", "test_353_alignment_chart_and_no_orders"),
    evidence_row("353.trigger", "Unresolved", "Missing rules and evidence limits",
                 "Pullback trigger, rejection, tolerated penetration, source price, stop, target and sizing unspecified. BUY circles remain in the original source view.",
                 "run", "test_353_alignment_chart_and_no_orders"),
    evidence_row("353.price", "Execution convention", "How to use or reproduce it",
                 "Completed closes seed all three EMA curves. No monetary replay.",
                 "run", "test_353_alignment_chart_and_no_orders"),
)
ASSUMPTIONS = ("Close input, recursive EMA seeded at the first available close.",
               "Use 1h when available or a complete 4h stream. A 4h preset explicitly chooses the latter.",
               "The source viewer preserves the original BUY examples.")


def _aligned(fast: float, mid: float, slow: float) -> bool:
    return bool(fast > mid > slow)


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    if inputs.preset not in {"baseline", "4h"}:
        raise ValueError(f"Unknown 353 preset {inputs.preset}")
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    interval = "4h" if inputs.preset == "4h" or not inputs.stream("1h").bars else "1h"
    stream = inputs.stream(interval)
    output["timeframes"] = [interval] if stream.bars else []
    bars = stream.bars
    closes = [bar.close for bar in bars]
    averages = [ema(closes, period).tolist() for period in PERIODS]
    states = []
    start = next((i for i, bar in enumerate(bars) if inputs.includes(bar)), len(bars))
    visible = bars[start:]
    for count, (bar, trio) in enumerate(zip(bars, zip(*averages, strict=True), strict=True)):
        if count % 128 == 0 and cancelled():
            raise Cancelled()
        aligned = _aligned(*trio)
        if count < start:
            continue
        states.append({"time": bar.opened_at, "first_known_at": bar.available_at, "aligned": aligned})
        if aligned:
            output["signals"].append(observation(inputs, bar, "bullish-alignment", "OBSERVE", "bullish-alignment",
                                                 {**{f"ema{p}": v for p, v in zip(PERIODS, trio, strict=True)},
                                                  "alignment": True,
                                                  "reason": "The lesson leaves the pullback order trigger unspecified"}))
    reason = stream.reason or f"No {interval} bars inside the evaluation dates for {inputs.symbol}"
    study(output, "bullish-alignment", len(visible), reason=reason)
    if not visible:
        output["coverage"]["reason"] = reason
        return output
    panel = {"id": "bullish-alignment", "title": "EMA 20 / EMA 50 / EMA 100", "interval": interval,
             "palette": {"background": "#050505", "up": "#f8de44", "down": "#ffffff"},
             "lines": [line(f"EMA {period}", color, visible, values[start:])
                       for period, color, values in zip(PERIODS, COLORS, averages, strict=True)],
             "alignment": states, "reference_buy_callouts": {"frame": FRAME, "count": 3}}
    output["custom_chart"] = chart_spec(output, layout="price", frames=[FRAME],
                                        series={interval: candles(visible)}, panels=[panel])
    output["evidence"]["chart_interval"] = interval
    output["result_kinds"].extend(["chart", "measurements", "signals"])
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
