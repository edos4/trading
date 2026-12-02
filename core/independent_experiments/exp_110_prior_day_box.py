"""Daily Range Reversal Strategy v4 observations and tutorial trade replay.

This Source Code Form is subject to the terms of the Mozilla Public License,
v. 2.0. https://mozilla.org/MPL/2.0/
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Callable

from core.experiments.history import shift_session
from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import Bar, ExperimentOutput, Interval, Market, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.history import cash_bounds
from core.independent_experiments.output import (
    candles, chart_spec, evidence_row, file_digest, marker, observation, result,
)

SOURCE_ID = "110-luxalgo-1GkW5e6otC"
REQUIREMENTS: tuple[Interval, ...] = ("15m", "1d")
SOURCE = {
    "id": SOURCE_ID, "version": "110-pine-v4-video-replay-7", "code_sha256": file_digest(__file__),
    "video_sha256": "9f6faeeb9a8816c0c6cf3b02588ce2877a10c976d917f5dc2b4a5d84d567fb9c",
    "writeup_sha256": "c70287ac838deacb8c1e7a04c2bb06a73eee57f479ea5faf46337586d9c1dabd",
    "pine_sha256": file_digest(str(Path(__file__).with_name("exp_110_daily_range_reversal.pine"))),
    "indicator": "Daily Range Reversal Strategy v4 (Pine v6)",
}
PURPLE = "#9c27b0"
BULL = "#089981"
BEAR = "#f23645"
EVIDENCE = (
    evidence_row("110.signal", "Verified", "Supplied Pine v4: bullSignal and bearSignal",
                 "Independent outer-quarter pattern signals on volume above the current-inclusive SMA20.",
                 "run", "test_110_pine_signals"),
    evidence_row("110.pattern", "Verified", "Supplied Pine v4: Hammer / Star and 3-Bar Reversal",
                 "0.2 wick ratio and strict three-bar reversals.",
                 "_patterns", "test_110_pine_patterns"),
    evidence_row("110.wick.sign", "Verified", "Supplied Pine v4: lowerWick = low - min(open, close)",
                 "The signed lower wick is nonpositive on valid candles. Only three-bar reversals can signal long.",
                 "_patterns", "test_110_pine_patterns"),
    evidence_row("110.entries", "Verified", "Video 20–54s and 117–145s; writeup steps 1–3",
                 "Open within the prior range, visit its midpoint, then look for an elevated-volume reversal at the appropriate edge.",
                 "run", "test_110_video_trade_filters"),
    evidence_row("110.video.pattern", "Verified", "Video 100.43s editor and 121.57s settings",
                 "Body engulfing or a wick pattern, outer quarter tested by low/high, strict 2× SMA20 volume, "
                 "and a three-bar cooldown after any indicator signal. The on-screen wick formula is signed with a 0.3 ratio.",
                 "_video_patterns", "test_110_video_trade_targets"),
    evidence_row("110.lesson.wick", "Execution convention", "Video 38–54s and 117–124s; writeup step 3",
                 "Trades measure the lower wick as a positive length so a long lower wick can qualify as the taught hammer. "
                 "Both pin-bar directions use the on-screen 2× body and 0.3 opposing-wick ratios.",
                 "_video_patterns", "test_110_lesson_wick_patterns"),
    evidence_row("110.entry.side", "Execution convention", "Video 20–37s and 132–145s; writeup steps 1–3",
                 "The candle must reach the outer quarter. Both the signal close and next-open fill must stay below the midpoint "
                 "for a long or above it for a short.",
                 "run", "test_110_next_open_at_midpoint_rejects_both_entries"),
    evidence_row("110.stop", "Execution convention", "Video 148s short bracket and writeup step 4",
                 "The example stop sits near the rejection high inside the box. Use the signal wick plus a 0.1% buffer.",
                 "run", "test_110_video_trade_targets"),
    evidence_row("110.exits", "Alternative", "Video 145–153s and writeup step 4",
                 "The midpoint and twice the initial risk are alternative profit targets.",
                 "run", "test_110_video_trade_targets"),
    evidence_row("110.exit.timing", "Execution convention", "Video 145–153s and writeup step 4",
                 "The lesson gives a stop and target without a time exit. Once filled, the bracket stays active across sessions.",
                 "run", "test_110_bracket_stays_active_across_sessions"),
)
ASSUMPTIONS = (
    "Use 15-minute cash-session bars. The active daily candle develops from available bars.",
    "Multi-bar patterns require consecutive cash-session candles, including across scheduled session breaks.",
    "Pine v4 observations use the supplied expressions, including the signed lower wick and volume above SMA20.",
    "Trade entries use body engulfing and positive wick lengths with strict volume above 2× SMA20 and a three-bar cooldown. "
    "Each qualifying indicator signal starts the cooldown. After an inside open and an earlier confirmed midpoint touch, "
    "the signal wick must reach the matching outer quarter. Both the signal close and the entry fill must stay on its side of the midpoint.",
    "Replay the midpoint and 2R objectives independently. Place the stop 0.1% beyond the rejection wick. "
    "Price 2R from the actual fill. Expire unfilled entry orders at session end. Once filled, keep the original stop "
    "and target active across sessions, subject to the selected end-of-backtest policy. Simultaneous opposing signals are ambiguous.",
    EXECUTION_ASSUMPTION,
)


def _adjacent(market: Market, left: Bar, right: Bar) -> bool:
    if left.session_date == right.session_date:
        return left.closed_at == right.opened_at
    if shift_session(market, right.session_date, -1) != left.session_date:
        return False
    left_session = cash_bounds(market, left.session_date)
    right_session = cash_bounds(market, right.session_date)
    return bool(left_session and right_session and left.closed_at == left_session[1]
                and right.opened_at == right_session[0])


def _wick_patterns(bar: Bar, ratio: float, *, signed_lower: bool = False) -> tuple[list[str], list[str]]:
    body = abs(bar.close - bar.open)
    upper = bar.high - max(bar.open, bar.close)
    lower = min(bar.open, bar.close) - bar.low
    if signed_lower:
        lower = -lower
    bullish = ["hammer"] if lower > body * 2 and upper < lower * ratio else []
    bearish = ["shooting-star"] if upper > body * 2 and lower < upper * ratio else []
    return bullish, bearish


def _patterns(bar: Bar, previous: Bar | None, earlier: Bar | None) -> tuple[list[str], list[str]]:
    bullish, bearish = _wick_patterns(bar, .2, signed_lower=True)
    if previous is not None and earlier is not None:
        if previous.low < earlier.low and bar.close > previous.high:
            bullish.append("three-bar-bull")
        if previous.high > earlier.high and bar.close < previous.low:
            bearish.append("three-bar-bear")
    return bullish, bearish


def _video_patterns(bar: Bar, previous: Bar | None) -> tuple[list[str], list[str]]:
    bullish, bearish = _wick_patterns(bar, .3)
    if previous is not None:
        if (bar.close > bar.open and previous.close < previous.open
                and bar.open <= previous.close and bar.close >= previous.open):
            bullish.append("bullish-engulfing")
        if (bar.close < bar.open and previous.close > previous.open
                and bar.open >= previous.close and bar.close <= previous.open):
            bearish.append("bearish-engulfing")
    return bullish, bearish


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    output["evidence_version"] = SOURCE["pine_sha256"]
    bars = inputs.stream("15m").bars
    daily = {bar.session_date: bar for bar in inputs.stream("1d").bars}
    visible, markers, zones, snapshots = [], [], [], []
    entries: dict[int, tuple[int, dict]] = {}
    two_r_entries: dict[int, tuple[int, dict]] = {}
    last_video_signal = 0
    volumes: deque[float] = deque(maxlen=20)
    ready = False
    prior: Bar | None = None
    for i, bar in enumerate(bars):
        if i % 128 == 0 and cancelled():
            raise Cancelled()
        volumes.append(bar.volume)
        previous = bars[i - 1] if i else None
        if previous is None or previous.session_date != bar.session_date:
            prior = daily.get(shift_session(inputs.market, bar.session_date, -1))
            bounds = cash_bounds(inputs.market, bar.session_date)
            complete = bool(bounds and bar.opened_at == bounds[0])
            session_open = bar.open if complete else None
            first_touch = None
            developing = {key: getattr(bar, key) for key in ("open", "high", "low", "close")}
            zone = None
        else:
            complete = complete and previous.closed_at == bar.opened_at
            developing.update(high=max(developing["high"], bar.high), low=min(developing["low"], bar.low),
                              close=bar.close)
        in_window = inputs.includes(bar)
        if in_window:
            visible.append(bar)
            snapshot = {"time": bar.opened_at, "first_known_at": bar.available_at,
                        "developing": developing.copy(), "complete_so_far": complete}
            snapshots.append(snapshot)
        if prior is None or prior.available_at > bar.opened_at:
            continue
        low, high = prior.low, prior.high
        midpoint = low + (high - low) * .5
        quarter = (high - low) * .25
        at_lower_edge, at_upper_edge = bar.low <= low + quarter, bar.high >= high - quarter
        average = sum(volumes) / 20 if len(volumes) == 20 else None
        neighbor = previous if previous is not None and _adjacent(inputs.market, previous, bar) else None
        video_signals = []
        if average is not None and bar.volume > 2 * average and i - last_video_signal >= 3:
            video_bull, video_bear = _video_patterns(bar, neighbor)
            if video_bull and at_lower_edge:
                video_signals.append((1, video_bull))
            if video_bear and at_upper_edge:
                video_signals.append((-1, video_bear))
            if video_signals:
                last_video_signal = i
        if not in_window:
            continue
        snapshot.update(previous={key: getattr(prior, key) for key in ("open", "high", "low", "close")},
                        midpoint=midpoint, reference_session=str(prior.session_date))
        if zone is None:
            zone = {"start": bar.opened_at, "low": low, "high": high, "middle": midpoint,
                    "color": PURPLE, "first_known_at": prior.available_at}
            zones.append(zone)
        zone["end"] = bar.opened_at
        inside = high > low and session_open is not None and low <= session_open <= high
        confirmed_touch = first_touch is not None and first_touch <= bar.opened_at
        if inside and first_touch is None and bar.low <= midpoint <= bar.high:
            first_touch = bar.available_at
            markers.append(marker(bar, "Midpoint visit", PURPLE, price=midpoint))
        if average is None:
            continue
        ready = True
        if bar.volume <= average:
            continue
        earlier = bars[i - 2] if i >= 2 else None
        if earlier is not None and (neighbor is None or not _adjacent(inputs.market, earlier, neighbor)):
            earlier = None
        bull, bear = _patterns(bar, neighbor, earlier)
        reading = {"prior_low": low, "prior_high": high, "volume": bar.volume, "volume_sma20": average}
        for patterns, qualifies, action, label, color, shape, position, price in (
            (bull, at_lower_edge, "BUY", "Bullish Reversal", BULL, "triangleUp", "belowBar", bar.low),
            (bear, at_upper_edge, "SELL", "Bearish Reversal", BEAR, "triangleDown", "aboveBar", bar.high),
        ):
            if patterns and qualifies:
                output["signals"].append(observation(inputs, bar, "pine-reversal", action, "observed",
                                                     {**reading, "patterns": patterns}))
                markers.append(marker(bar, label, color, shape=shape, position=position, price=price))
        if not video_signals or not inside or not confirmed_touch:
            continue
        if len(video_signals) == 2:
            output["logs"].append(observation(inputs, bar, "daily-range-reversal", "OBSERVE", "ambiguous",
                                              {"prior_low": low, "prior_high": high},
                                              reason="Bullish and bearish reversals on one bar"))
            continue
        (direction, patterns), = video_signals
        if (midpoint - bar.close) * direction <= 0:
            output["logs"].append(observation(inputs, bar, "daily-range-reversal", "OBSERVE",
                                              "midpoint-setup-skipped",
                                              {**reading, "patterns": patterns, "midpoint": midpoint,
                                               "signal_close": bar.close},
                                              reason="Reversal closed at the midpoint or on the opposite side of the box"))
            continue
        stop = bar.low * .999 if direction > 0 else bar.high * 1.001
        trade = {**reading, "patterns": patterns, "session_open": session_open, "midpoint_visit_time": first_touch,
                 "midpoint": midpoint, "signal_close": bar.close, "reference_session": str(prior.session_date),
                 "stop_loss": stop, "take_profit": midpoint}
        markers.append(marker(bar, "Video long setup" if direction > 0 else "Video short setup",
                              BULL if direction > 0 else BEAR, shape="circle",
                              position="belowBar" if direction > 0 else "aboveBar",
                              price=bar.low if direction > 0 else bar.high))
        two_r_entries[bar.opened_at] = (direction, {**trade, "take_profit": None, "target_r": 2.0,
                                                   "entry_price_boundary": midpoint})
        entries[bar.opened_at] = (direction, trade)
    reason = (inputs.stream("15m").reason or inputs.stream("1d").reason or
              "A prior daily candle and 20 volume bars are required")
    output["result_kinds"] = ["chart", "signals"]
    if ready:
        panels = [trade_panel(name, bars, setups, bracket=True, entry_same_session=True)
                  for name, setups in (("daily-range-reversal", entries), ("daily-range-reversal-2r", two_r_entries))]
        replay_intraday(inputs, output, bars, panels, cancelled=cancelled)
    else:
        output["coverage"]["reason"] = reason
    if visible:
        panel = {"id": "daily-range-reversal", "title": SOURCE["indicator"], "interval": "15m",
                 "trade_variants": ["daily-range-reversal", "daily-range-reversal-2r"], "show_trade_bracket": True,
                 "palette": {"background": "#111111", "up": "#eeeeee", "down": "#646571"},
                 "zones": zones, "markers": markers, "midpoint_style": "dashed", "midpoint_color": PURPLE + "80",
                 "daily_pairs": {"offset": 20, "width": 30, "border": PURPLE, "up": BULL, "down": BEAR,
                                 "continuous_box": True, "snapshots": snapshots}}
        output["custom_chart"] = chart_spec(output, layout="price", frames=[], series={"15m": candles(visible)},
                                            panels=[panel])
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
