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
    "id": SOURCE_ID, "version": "353-ema-pullback-v5", "code_sha256": file_digest(__file__),
    "video_sha256": "f56173e60538c3fef7924e2db5211649ed11f12ba5b6ac1aa2a413a89cf359e5",
    "writeup_sha256": "efe5858789ca9583d2a5c673a94e07c560d3fe1973e8a9ac572a40c315fc4ed1",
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
                 "Completed closes seed the EMA curves. A separate research rule queues a long on a qualified pullback and exits on a failed alignment or a close below EMA50.",
                 "run", "test_353_alignment_chart_and_pullback_trades"),
)
ASSUMPTIONS = ("Close input, recursive EMA seeded at the first available close.",
               "Prefer 1h when it has bars in the selected dates. Fall back to complete 4h bars. The 4h preset chooses 4h explicitly.",
               "The pullback replay requires 100 completed bars and bullish alignment on two consecutive bars. "
               "A fresh bullish candle must trade below the previous close, reach the EMA20–EMA50 region without piercing EMA50, and close above EMA20.",
               "Exit when bullish alignment fails, price closes below EMA50, or after 20 sessions.",
               "Research comparison: keep the pullback entry and 20-session cap. Exit on failed alignment or a close below EMA20.",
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
    hourly, four_hour = inputs.stream("1h"), inputs.stream("4h")
    hourly_in_range = bool(hourly.bars and inputs.includes(hourly.bars[-1]))
    four_hour_in_range = bool(four_hour.bars and inputs.includes(four_hour.bars[-1]))
    use_four_hour = inputs.preset == "4h" or not hourly.bars or (four_hour_in_range and not hourly_in_range)
    stream = four_hour if use_four_hour else hourly
    interval = stream.interval
    output["evidence"]["chart_interval"] = interval
    output["timeframes"] = [interval] if stream.bars else []
    bars = stream.bars
    closes = [bar.close for bar in bars]
    averages = [ema(closes, period).tolist() for period in PERIODS]
    states, markers = [], []
    entries, exits, fast_exits = {}, {}, {}
    was_aligned = was_pullback = False
    start = next((i for i, bar in enumerate(bars) if inputs.includes(bar)), len(bars))
    visible = bars[start:]
    for count, (bar, trio) in enumerate(zip(bars, zip(*averages, strict=True), strict=True)):
        if count % 128 == 0 and cancelled():
            raise Cancelled()
        fast, mid, slow = trio
        aligned = _aligned(fast, mid, slow)
        pullback = (aligned and was_aligned and bar.low < bars[count - 1].close
                    and mid <= bar.low <= fast < bar.close and bar.close > bar.open)
        fresh_pullback = pullback and not was_pullback
        was_aligned, was_pullback = aligned, pullback
        if count < start:
            continue
        states.append({"time": bar.opened_at, "first_known_at": bar.available_at, "aligned": aligned})
        reading = {"ema20": fast, "ema50": mid, "ema100": slow, "alignment": aligned}
        if fresh_pullback and count >= 99:
            entries[bar.opened_at] = (1, {**reading, "pullback_low": bar.low, "prior_close": bars[count - 1].close,
                                          "prior_alignment": True})
            markers.append(marker(bar, "Research BUY", "#ffdc57", shape="circle", position="belowBar"))
        below_ema50 = bar.close < mid
        if not aligned or below_ema50:
            exits[bar.opened_at] = {**reading, "close": bar.close, "close_below_ema50": below_ema50}
        if not aligned or bar.close < fast:
            fast_exits[bar.opened_at] = {**reading, "close": bar.close, "close_below_ema20": bar.close < fast}
    reason = stream.reason or f"No {interval} bars inside the evaluation dates for {inputs.symbol}"
    trades = trade_panel("bullish-alignment", bars, entries, exits=exits, warmup=99, hold_sessions=20)
    fast_exit = trade_panel("bullish-alignment-ema20-exit", bars, entries, exits=fast_exits, warmup=99, hold_sessions=20)
    replay_intraday(inputs, output, bars, [trades, fast_exit], cancelled=cancelled)
    if not output["performance"]:
        output["coverage"]["reason"] = reason if not visible else f"Requires 100 completed {interval} bars"
    if not visible:
        return output
    panel = {"id": "bullish-alignment", "title": "EMA 20 / EMA 50 / EMA 100", "interval": interval,
             "trade_variants": [trades.name, fast_exit.name],
             "palette": {"background": "#050505", "up": "#f8de44", "down": "#ffffff"},
             "lines": [line(f"EMA {period}", color, visible, values[start:])
                       for period, color, values in zip(PERIODS, COLORS, averages, strict=True)],
             "alignment": states, "markers": markers, "reference_buy_callouts": {"frame": FRAME, "count": 3}}
    output["custom_chart"] = chart_spec(output, layout="price", frames=[FRAME],
                                        series={interval: candles(visible)}, panels=[panel])
    output["result_kinds"].append("chart")
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
