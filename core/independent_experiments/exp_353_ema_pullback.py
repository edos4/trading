"""Nemo Fx Pro’s bullish EMA alignment and source pullback examples."""
from __future__ import annotations

from typing import Callable

from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, line, marker, result
from indicators._math import ema

SOURCE_ID = "353-nemo-fx-pro-1W8y63Jqeg"
REQUIREMENTS: tuple[Interval, ...] = ("1h", "4h")
SOURCE = {
    "id": SOURCE_ID, "version": "353-ema-pullback-v2", "code_sha256": file_digest(__file__),
    "video_sha256": "f56173e60538c3fef7924e2db5211649ed11f12ba5b6ac1aa2a413a89cf359e5",
    "writeup_sha256": "13a4d932d60a0a07edd4f48287e3e9d9af8c8f7e70c39b3f0d41dd58a2b4295b",
    "example_instrument": "Unspecified",
}
FRAME = "frames/00-0000.00s.jpg"
PERIODS = (20, 50, 100)
COLORS = ("#58f46d", "#dc38e9", "#a0ffff")
EVIDENCE = (
    evidence_row("353.alignment", "Verified", FRAME,
                 "EMA20 > EMA50 > EMA100. Use 1h and higher.", "_aligned", "test_353_alignment_chart_and_pullback_trades"),
    evidence_row("353.chart", "Verified", FRAME,
                 "Yellow up, white down against black. Green EMA20, purple EMA50 and cyan EMA100. Gold BUY circles mark the illustrated pullbacks.",
                 "run", "test_353_alignment_chart_and_pullback_trades"),
    evidence_row("353.trigger", "Unresolved", "Missing rules and evidence limits",
                 "Pullback trigger, rejection, tolerated penetration, source price, stop, target and sizing unspecified. BUY circles remain in the original source view.",
                 "run", "test_353_alignment_chart_and_pullback_trades"),
    evidence_row("353.price", "Execution convention", "How to use or reproduce it",
                 "Completed closes seed the EMA curves. The replay buys a qualified pullback and exits on a failed alignment or a close below EMA50.",
                 "run", "test_353_alignment_chart_and_pullback_trades"),
)
ASSUMPTIONS = ("Close input, recursive EMA seeded at the first available close.",
               "Use 1h when available or a complete 4h stream. A 4h preset explicitly chooses the latter.",
               "After 100 completed bars, require bullish alignment on two consecutive bars. "
               "The first green candle that touches EMA20, stays above EMA50 and closes above EMA20 queues a long.",
               "Exit when bullish alignment fails, price closes below EMA50, or after 20 sessions.",
               EXECUTION_ASSUMPTION,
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
    states, markers = [], []
    entries, exits = {}, {}
    was_aligned = was_pullback = False
    start = next((i for i, bar in enumerate(bars) if inputs.includes(bar)), len(bars))
    visible = bars[start:]
    for count, (bar, trio) in enumerate(zip(bars, zip(*averages, strict=True), strict=True)):
        if count % 128 == 0 and cancelled():
            raise Cancelled()
        fast, mid, slow = trio
        aligned = _aligned(fast, mid, slow)
        pullback = aligned and was_aligned and mid <= bar.low <= fast < bar.close and bar.close > bar.open
        fresh_pullback = pullback and not was_pullback
        was_aligned, was_pullback = aligned, pullback
        if count < start:
            continue
        states.append({"time": bar.opened_at, "first_known_at": bar.available_at, "aligned": aligned})
        reading = {"ema20": fast, "ema50": mid, "ema100": slow, "alignment": aligned}
        if fresh_pullback and count >= 99:
            entries[bar.opened_at] = (1, reading)
            markers.append(marker(bar, "BUY setup", "#ffdc57", shape="circle", position="belowBar"))
        if not aligned or bar.close < mid:
            exits[bar.opened_at] = reading
    reason = stream.reason or f"No {interval} bars inside the evaluation dates for {inputs.symbol}"
    trades = trade_panel("bullish-alignment", bars, entries, exits=exits, warmup=99, hold_sessions=20)
    replay_intraday(inputs, output, bars, [trades], cancelled=cancelled)
    if not output["performance"]:
        output["coverage"]["reason"] = reason if not visible else f"Requires 100 completed {interval} bars"
    if not visible:
        return output
    panel = {"id": "bullish-alignment", "title": "EMA 20 / EMA 50 / EMA 100", "interval": interval,
             "palette": {"background": "#050505", "up": "#f8de44", "down": "#ffffff"},
             "lines": [line(f"EMA {period}", color, visible, values[start:])
                       for period, color, values in zip(PERIODS, COLORS, averages, strict=True)],
             "alignment": states, "markers": markers, "reference_buy_callouts": {"frame": FRAME, "count": 3}}
    output["custom_chart"] = chart_spec(output, layout="price", frames=[FRAME],
                                        series={interval: candles(visible)}, panels=[panel])
    output["evidence"]["chart_interval"] = interval
    output["result_kinds"].append("chart")
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
