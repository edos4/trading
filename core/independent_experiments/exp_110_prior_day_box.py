"""LuxAlgo 15-minute prior-day box with the demonstrated rejection settings."""
from __future__ import annotations

from collections import deque
from typing import Callable

from core.experiments.history import shift_session
from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import Bar, ExperimentOutput, Interval, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.history import cash_bounds
from core.independent_experiments.output import (
    candles, chart_spec, evidence_row, file_digest, marker, observation, result,
)

SOURCE_ID = "110-luxalgo-1GkW5e6otC"
REQUIREMENTS: tuple[Interval, ...] = ("15m", "1d")
SOURCE = {
    "id": SOURCE_ID, "version": "110-prior-day-box-v6", "code_sha256": file_digest(__file__),
    "video_sha256": "9f6faeeb9a8816c0c6cf3b02588ce2877a10c976d917f5dc2b4a5d84d567fb9c",
    "writeup_sha256": "f7c9e62cb35acb1be58302be0b54bef6f45d8e369feeecf7319a41718ff78f29",
    "example_instrument": "CME S&P 500 E-mini futures (ES1!, extended hours)",
}
SCRIPT = "frames/19-0100.43s.jpg"
SETTINGS = "frames/23-0121.57s.jpg"
EXAMPLE = "frames/28-0148.00s.jpg"
LATE_EDITOR = "frames/33-0174.43s.jpg"
BULL = "#089981"
BEAR = "#f23645"
PURPLE = "#9c27b0"
EVIDENCE = (
    evidence_row("110.sequence", "Verified", "How to reproduce the illustrated method; 148–159s",
                 "Inside open, midpoint visit, subsequent qualifying edge in the same session.",
                 "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.edges", "Verified", SCRIPT + " lines 24–27, 54–55",
                 "Wick reaches lower or upper 25% (inclusive).", "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.volume.demo", "Verified", SCRIPT + " lines 30–31, 50–58 and " + SETTINGS,
                 "Volume > 2× current-inclusive SMA20. A signal suppresses the next two indices.",
                 "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.candles", "Verified", SCRIPT + " lines 37–47, 54–55",
                 "Directed engulf with inclusive body edges or dominant wick > 2× body and other wick < 0.3× dominant.",
                 "_patterns", "test_110_wicks_and_engulfing"),
    evidence_row("110.wick.sign", "Unresolved", SCRIPT + " line 39",
                 "Visible lower-wick subtraction has reversed sign. The replay uses a positive geometric wick length.",
                 "_patterns", "test_110_wicks_and_engulfing"),
    evidence_row("110.editor", "Unresolved", LATE_EDITOR,
                 "Later editor shows 35% and 1.2×, close-based edges, and conflicts with engulf-only chat.",
                 "SOURCE", "test_110_session_sequence_and_volume"),
    evidence_row("110.target.midpoint", "Alternative", EXAMPLE,
                 "Midpoint objective on demonstrated upper-edge short.", "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.target.two-r", "Alternative", "How to reproduce the illustrated method",
                 "2R objective.", "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.orders", "Unresolved", "Missing rules and interpretation limits; " + EXAMPLE,
                 "Protective stop, risk distance for 2R, sizing and order policy are unspecified.",
                 "run", "test_110_session_sequence_and_volume"),
    evidence_row("110.overlay", "Verified", SETTINGS + " and " + EXAMPLE,
                 "Purple prior box, dotted 50%, paired daily candles, teal/red arrows, 20-bar offset and 30-bar width.",
                 "run", "test_110_session_sequence_and_volume"),
)
ASSUMPTIONS = (
    "The displayed 25%/2× settings and narrated session sequence are used together.",
    "Use the exchange cash session for the selected instrument. Prior daily and 15m inputs share it.",
    "An inclusive inside-open and midpoint touch qualify the sequence. A bar spanning both levels cannot establish both events.",
    "Target the prior-day midpoint. Set the stop 0.1% beyond the farther of the range edge and rejection wick.",
    "For the 2R alternative, calculate the objective at twice the distance between the actual entry fill and the replay stop, before fees.",
    "The midpoint branch requires the close on the entry side of the midpoint. Exit any remaining position at the next session open.",
    "An entry order expires at the end of the session that produced its setup.",
    "A bar touching both stop and target after the open resolves at the stop.",
    EXECUTION_ASSUMPTION,
)


def _patterns(bar: Bar, previous: Bar | None) -> tuple[list[str], list[str]]:
    body = abs(bar.close - bar.open)
    upper = bar.high - max(bar.open, bar.close)
    lower = min(bar.open, bar.close) - bar.low
    bullish = ["hammer"] if lower > 2 * body and upper < 0.3 * lower else []
    bearish = ["shooting-star"] if upper > 2 * body and lower < 0.3 * upper else []
    if previous is not None:
        if bar.close > bar.open and previous.close < previous.open and bar.open <= previous.close and bar.close >= previous.open:
            bullish.append("bullish-engulfing")
        if bar.close < bar.open and previous.close > previous.open and bar.open >= previous.close and bar.close <= previous.open:
            bearish.append("bearish-engulfing")
    return bullish, bearish


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    bars = inputs.stream("15m").bars
    daily = {bar.session_date: bar for bar in inputs.stream("1d").bars}
    visible, markers, zones, daily_pairs = [], [], [], []
    entries, two_r_entries = {}, {}
    recent: deque[float] = deque(maxlen=20)
    last_signal = -3
    previous = None
    prior = None
    midpoint_bar = None
    session_open = None
    developing = {}
    ready = 0
    previous_reference = None
    full_session_prefix = False
    for index, bar in enumerate(bars):
        if index % 128 == 0 and cancelled():
            raise Cancelled()
        recent.append(bar.volume)
        if previous is None or previous.session_date != bar.session_date:
            prior = daily.get(shift_session(inputs.market, bar.session_date, -1))
            bounds = cash_bounds(inputs.market, bar.session_date)
            session_open = bar.open if bounds and bar.opened_at == bounds[0] else None
            full_session_prefix = session_open is not None
            midpoint_bar = None
            developing = {"open": bar.open, "high": bar.high, "low": bar.low, "close": bar.close}
            previous_reference = None
        elif previous is not None:
            developing.update(high=max(developing["high"], bar.high), low=min(developing["low"], bar.low), close=bar.close)
            full_session_prefix = full_session_prefix and previous.closed_at == bar.opened_at
        adjacent = previous if previous and previous.closed_at == bar.opened_at else None
        previous = bar
        if not inputs.includes(bar):
            continue
        visible.append(bar)
        displayed = {"time": bar.opened_at, "first_known_at": bar.available_at,
                     "developing": dict(developing), "session_open_known": session_open is not None,
                     "complete_so_far": full_session_prefix}
        daily_pairs.append(displayed)
        if prior is None or prior.available_at > bar.opened_at or prior.high <= prior.low:
            continue
        low, high = prior.low, prior.high
        midpoint = (low + high) / 2
        quarter = (high - low) / 4
        displayed["previous"] = {name: getattr(prior, name) for name in ("open", "high", "low", "close")}
        displayed["midpoint"] = midpoint
        displayed["reference_session"] = str(prior.session_date)
        if previous_reference is None:
            previous_reference = {"start": bar.opened_at, "end": bar.opened_at, "low": low,
                                  "high": high, "middle": midpoint, "color": PURPLE,
                                  "first_known_at": prior.available_at}
            zones.append(previous_reference)
        previous_reference["end"] = bar.opened_at
        if len(recent) == 20 and session_open is not None:
            ready += 1
        if session_open is None or not low <= session_open <= high:
            continue
        visits_midpoint = bar.low <= midpoint <= bar.high
        bullish_edge = bar.low <= low + quarter
        bearish_edge = bar.high >= high - quarter
        if midpoint_bar is None:
            if visits_midpoint:
                midpoint_bar = bar
                markers.append(marker(bar, "50% visit", PURPLE, price=midpoint))
                if bullish_edge or bearish_edge:
                    output["logs"].append(observation(inputs, bar, "box-edge-rejection", "OBSERVE", "ambiguous",
                                                       {"midpoint": midpoint}, reason="First midpoint and edge share one bar"))
            continue
        if (midpoint_bar.available_at > bar.opened_at or len(recent) != 20
                or 20 * bar.volume <= 2 * sum(recent) or index - last_signal < 3):
            continue
        bullish, bearish = _patterns(bar, adjacent)
        bull, bear = bool(bullish_edge and bullish), bool(bearish_edge and bearish)
        if bull == bear:
            if bull:
                output["logs"].append(observation(inputs, bar, "box-edge-rejection", "OBSERVE", "ambiguous",
                                                   {"midpoint": midpoint}, reason="Both directed patterns qualify on one bar"))
            continue
        last_signal = index
        direction = 1 if bull else -1
        stop = min(low, bar.low) * .999 if bull else max(high, bar.high) * 1.001
        reading = {
            "prior_high": high, "prior_low": low, "midpoint": midpoint,
            "midpoint_visit_time": midpoint_bar.available_at, "session_open": session_open,
            "edge": low + quarter if bull else high - quarter, "volume": bar.volume,
            "volume_sma20": sum(recent) / 20, "patterns": bullish if bull else bearish,
            "stop_loss": stop, "take_profit": midpoint,
        }
        if (midpoint - bar.close) * direction > 0:
            entries[bar.opened_at] = (direction, reading)
        else:
            output["logs"].append(observation(inputs, bar, "box-edge-rejection", "OBSERVE",
                                               "target-already-reached", reading,
                                               reason="Rejection closed at or beyond the midpoint target"))
        two_r_entries[bar.opened_at] = (direction, {**reading, "take_profit": None, "target_r": 2.0})
        markers.append(marker(bar, "Lower-edge signal" if bull else "Upper-edge signal", BULL if bull else BEAR,
                              shape="triangleUp" if bull else "triangleDown",
                              position="belowBar" if bull else "aboveBar",
                              price=bar.low if bull else bar.high))
    reason = (inputs.stream("15m").reason if not visible else
              "A completed prior daily bar, session opening bar and 20 volumes are required")
    if ready:
        panel = trade_panel("box-edge-rejection", bars, entries, bracket=True, hold_sessions=1,
                            entry_same_session=True)
        two_r = trade_panel("box-edge-rejection-2r", bars, two_r_entries, bracket=True, hold_sessions=1,
                            entry_same_session=True)
        replay_intraday(inputs, output, bars, [panel, two_r], cancelled=cancelled)
    if not output["performance"]:
        output["coverage"]["reason"] = reason or "No executable 15m bars in the selected dates"
    if visible:
        panel = {"id": "box-edge-rejection", "title": "Prior-day range reversals", "interval": "15m",
                 "trade_variants": ["box-edge-rejection", "box-edge-rejection-2r"],
                 "show_trade_bracket": True,
                 "palette": {"background": "#111111", "up": "#eeeeee", "down": "#646571"},
                 "zones": zones, "markers": markers, "midpoint_style": "dotted",
                 "midpoint_color": PURPLE + "80",
                 "daily_pairs": {"offset": 20, "width": 30, "border": PURPLE, "up": BULL, "down": BEAR,
                                 "snapshots": daily_pairs}}
        output["custom_chart"] = chart_spec(output, layout="price", frames=[SCRIPT, SETTINGS, EXAMPLE, LATE_EDITOR],
                                            series={"15m": candles(visible)}, panels=[panel])
        output["result_kinds"].append("chart")
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
