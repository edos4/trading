"""The Xau Cartel’s timestamped fair-value-gap geometry and return events."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from core.experiments.history import shift_session
from core.experiments.replay import Cancelled
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import Bar, ExperimentOutput, INTERVAL_SECONDS, Interval, RunInputs
from core.independent_experiments.execution import EXECUTION_ASSUMPTION, replay_intraday, trade_panel
from core.independent_experiments.history import cash_bounds
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, marker, observation, result

SOURCE_ID = "048-the-xau-cartel-1E25NS4grY"
REQUIREMENTS: tuple[Interval, ...] = ("4h", "1h", "15m")
SOURCE = {
    "id": SOURCE_ID, "version": "048-fvg-retest-v7", "code_sha256": file_digest(__file__),
    "video_sha256": "85ff8a81454f8105098fe1c133c39d1c23cb7dd0cbe9c8887fb19ec189fdaf4b",
    "writeup_sha256": "d61cfccc5178944227492fc7dcd88f9e945d4655570f24bb4b0300967813e9d0",
    "example_instrument": "Gold lesson (illustrated examples)",
}
FORMATION = "frames/04-0021.11s.jpg"
TOUCH = "frames/10-0052.78s.jpg"
INVERSE = "frames/14-0073.89s.jpg"
QUALITY = "frames/17-0089.72s.jpg"
INTERVALS = "frames/19-0100.27s.jpg"
ENTRY = "frames/21-0110.83s.jpg"
FRAMES = [FORMATION, TOUCH, INVERSE, QUALITY, INTERVALS, ENTRY]
GOLD, PURPLE, RED, TEAL = "#ffdc57", "#b182ed", "#ff4961", "#19f4b4"
EVIDENCE = (
    evidence_row("048.geometry", "Verified", FORMATION + " and video 140.50s",
                 "Candle 2 drives across the space between the strictly separated outer wicks.",
                 "_gap", "test_048_geometry_and_later_retests"),
    evidence_row("048.midpoint", "Verified", TOUCH,
                 "Purple IMBALANCE zone, dashed gold 50% line, later midpoint retest ring.",
                 "_track", "test_048_geometry_and_later_retests"),
    evidence_row("048.inverse", "Verified", INVERSE + " and video 140.50s",
                 "Red bearish gap, close through the far side flips original zone, inverse support shown teal.",
                 "_track", "test_048_geometry_and_later_retests"),
    evidence_row("048.formation", "Alternative", INTERVALS,
                 "4h or 1h candle formation and 15m timing.",
                 "run", "test_048_geometry_and_later_retests"),
    evidence_row("048.entry.midpoint", "Alternative", ENTRY,
                 "Midpoint limit shown at 50%, executable separately from rejection.", "_track", "test_048_limit_and_rejection_fill_separately"),
    evidence_row("048.entry.rejection", "Alternative", "How to identify and use the demonstrated bullish case",
                 "15m confirmation after the return.", "_track", "test_048_limit_and_rejection_fill_separately"),
    evidence_row("048.rejection", "Unresolved", "Additional rules and evaluation",
                 "No numerical rejection or inverse-trade trigger. Geometric observations cannot identify an executable order.",
                 "_track", "test_048_geometry_and_later_retests"),
    evidence_row("048.fresh", "Verified", "video 91.00s",
                 "The zone is labeled fresh while untouched. Both entry alternatives use its first return.",
                 "_track", "test_048_only_the_first_visit_can_trigger_entries"),
    evidence_row("048.target", "Verified", ENTRY,
                 "The long target is the circled high of the displacement leg before its pullback.",
                 "_track", "test_048_target_uses_only_the_leg_before_the_first_return"),
    evidence_row("048.context", "Unresolved", QUALITY,
                 "Displacement strength, the swept swing, the subsequent structure break and trend alignment "
                 "have no mechanical thresholds or swing-selection rules. They remain discretionary.",
                 "_gap", "test_048_geometry_and_later_retests"),
    evidence_row("048.stop", "Unresolved", ENTRY + " and video 140.50s",
                 "Detailed stop below candle 1, recap beyond the gap. Buffer and recent-high selection are unspecified. Risk and target boxes require their actual levels.",
                 "_gap", "test_048_geometry_and_later_retests"),
)
ASSUMPTIONS = (
    "Three consecutive completed candles from the declared 4h or 1h stream. "
    "Candle 2 must close in the displacement direction and span the gap with its range.",
    "Use the first return after candle 3 becomes available. One visit can span several 15m bars. "
    "A close or subsequent open back outside the near edge ends entry eligibility. "
    "Missing 15m coverage after formation leaves freshness unknown and blocks new entries.",
    "Separate books for a resting 50% limit and a 15m rejection. A rejection must close back through the midpoint after reaching it, "
    "or back beyond the near edge after a shallower return. The bearish branch mirrors the bullish rules and requires assumed borrow.",
    "The limit book attempts the first executable midpoint return after formation. Fill at an eligible opening price or at the limit. "
    "A wick-only fill is recorded at the bar close. On that bar a stop can fill, while the target waits for a later bar. "
    "Shared-cash admission for a limit uses the first observed executable touch.",
    "The replay uses the detailed candle-1 stop reference with a 0.1% buffer. "
    "At the first return, freeze the high (shorts: low) of candle 3 and subsequent pre-return 15m bars "
    "available by the return bar's open. "
    "Skip a rejection if its bar touches the stop or closes at or beyond the target. Exit after at most 20 sessions.",
    "If a bar confirms multiple zones of the same timeframe, use the most recently formed zone. "
    "A close beyond the far edge invalidates the setup. Inverse zones remain chart annotations.",
    EXECUTION_ASSUMPTION,
)


def _gap(first: Bar, second: Bar, third: Bar, interval: Interval) -> dict | None:
    if first.high < third.low and second.close > second.open:
        lower, upper, side, stop = first.high, third.low, "BULLISH", first.low
    elif third.high < first.low and second.close < second.open:
        lower, upper, side, stop = third.high, first.low, "BEARISH", first.high
    else:
        return None
    if second.low > lower or second.high < upper:
        return None
    return {"zone_id": f"{interval}-{third.opened_at}", "direction": side,
            "formed_at": third.available_at, "formation": interval, "timing": "15m",
            "candles": [bar.opened_at for bar in (first, second, third)],
            "gap_low": lower, "gap_high": upper, "midpoint": (lower + upper) / 2,
            "gap_width": upper - lower, "displacement_body": abs(second.close - second.open),
            "displacement_range": second.high - second.low,
            "stop_references": {"candle_1": stop, "far_gap_edge": lower if side == "BULLISH" else upper},
            "stop": None, "target": None, "sweep_anchor": None, "structure_break_anchor": None,
            "quality": "First return required. Displacement strength, sweep, structure break and trend are discretionary.",
            "entry_alternatives": ["midpoint-limit", "15m-rejection"],
            "rejection_rule": None}


def _consecutive(inputs: RunInputs, left: Bar, right: Bar, interval: Interval) -> bool:
    if left.session_date == right.session_date:
        return left.closed_at == right.opened_at
    if shift_session(inputs.market, left.session_date, 1) != right.session_date:
        return False
    previous = cash_bounds(inputs.market, left.session_date)
    following = cash_bounds(inputs.market, right.session_date)
    return bool(previous and following and right.opened_at == following[0]
                and previous[1] - left.closed_at < INTERVAL_SECONDS[interval])


def _return_bracket(third: Bar, timing: tuple[Bar, ...], start: int, first_return: int,
                    bull: bool, stop: float) -> dict:
    anchor = third
    # The return candle's favorable wick may have occurred after the fill.
    for i in range(start, first_return):
        candidate = timing[i]
        if candidate.available_at > timing[first_return].opened_at:
            break
        if (bull and candidate.high > anchor.high) or (not bull and candidate.low < anchor.low):
            anchor = candidate
    return {"stop_loss": stop, "take_profit": anchor.high if bull else anchor.low,
            "target_bar": anchor.opened_at, "target_known_at": anchor.available_at}


def _track(inputs: RunInputs, output: ExperimentOutput, zone: dict, third: Bar, timing: tuple[Bar, ...],
           timestamps: list[int], variant: str, entries: dict[int, tuple[int, dict]], limit_entries: dict[int, tuple[int, dict]],
           stop: float, cancelled: Callable[[], bool]) -> tuple[list[dict], list[dict], bool]:
    lower, upper, midway = zone["gap_low"], zone["gap_high"], zone["midpoint"]
    bull = zone["direction"] == "BULLISH"
    overlays, markers = [], []
    start = bisect_left(timestamps, zone["formed_at"])
    if start == len(timing):
        return overlays, markers, False
    leg_start = bisect_left(timestamps, third.closed_at, hi=start)
    first = timing[start]
    original = {"start": first.opened_at, "end": timing[-1].opened_at, "low": lower, "high": upper,
                "middle": midway, "label": "IMBALANCE" if bull else "BEARISH FVG",
                "color": PURPLE if bull else RED, "first_known_at": zone["formed_at"]}
    original["zone_id"] = zone["zone_id"]
    overlays.append(original)
    touched = midpoint_touched = inverse_touched = entry_triggered = limit_reached = False
    inverse_start: int | None = None
    side = 1 if bull else -1
    near = upper if bull else lower
    entry_eligible = True
    bracket = None
    settled_before_window = False
    for index in range(leg_start, len(timing)):
        bar = timing[index]
        if index % 256 == 0 and cancelled():
            raise Cancelled()
        overlap = bar.high >= lower and bar.low <= upper
        if inverse_start is not None:
            if index >= inverse_start and overlap:
                inverse_touched = True
                settled_before_window = bar.session_date < inputs.start_date
                if inputs.includes(bar):
                    output["logs"].append(observation(inputs, bar, variant, "OBSERVE", "inverse-touch", zone))
                    markers.append(marker(bar, "Inverse retest", RED if bull else TEAL,
                                          shape="ring", price=min(upper, max(lower, bar.open))))
                break
            continue
        adverse = bar.low if bull else bar.high
        if entry_eligible:
            previous = third if index == leg_start else timing[index - 1]
            if not _consecutive(inputs, previous, bar, "15m"):
                entry_eligible = False
                if index >= start and inputs.includes(bar):
                    output["logs"].append(observation(inputs, bar, variant, "OBSERVE", "entry-coverage-gap", zone,
                                                       reason="Missing 15m bars prevent verifying the first return"))
            elif touched and (bar.open - near) * side > 0:
                entry_eligible = False
        if index < start:
            # A return before the formation was published consumes freshness.
            if (adverse - near) * side <= 0:
                entry_eligible = False
            continue
        if overlap and not touched:
            touched = True
            if inputs.includes(bar):
                output["logs"].append(observation(inputs, bar, variant, zone["direction"], "zone-touch", zone))
        touches_midpoint = bar.low <= midway <= bar.high
        if not midpoint_touched and touches_midpoint:
            midpoint_touched = True
            if inputs.includes(bar):
                output["logs"].append(observation(inputs, bar, variant, zone["direction"], "midpoint-touch", zone))
                markers.append(marker(bar, "50%", GOLD, shape="ring", price=midway))
        if entry_eligible and bracket is None and (adverse - near) * side <= 0:
            bracket = _return_bracket(third, timing, leg_start, index, bull, stop)
        if entry_eligible and bracket is not None and bar.volume > 0:
            if not limit_reached and (adverse - midway) * side <= 0:
                limit_reached = True
                if inputs.includes(bar):
                    order_session = datetime.fromtimestamp(zone["formed_at"], ZoneInfo(inputs.session_tz)).date()
                    limit_entries[bar.opened_at] = (side, {
                        **zone, **bracket, "entry_rule": "midpoint limit", "limit_price": midway,
                        "armed_at": zone["formed_at"], "order_session": str(order_session),
                    })
            rejection_level = midway if touches_midpoint else near
            if (not entry_triggered and overlap and (bar.close - rejection_level) * side > 0
                    and (adverse - stop) * side > 0 and (bracket["take_profit"] - bar.close) * side > 0):
                entry_triggered = True
                if inputs.includes(bar):
                    entries[bar.opened_at] = (side, {
                        **zone, **bracket, "entry_rule": "15m rejection", "rejection_level": rejection_level,
                    })
        if touched and (bar.close - near) * side > 0:
            entry_eligible = False
        if (bull and bar.close < lower) or (not bull and bar.close > upper):
            original["end"] = bar.opened_at
            inverse_start = bisect_left(timestamps, bar.available_at, lo=index + 1)
            if inverse_start < len(timing):
                overlays.append({**original, "start": timestamps[inverse_start], "end": timing[-1].opened_at,
                                 "label": "INVERSE RESISTANCE" if bull else "INVERSE SUPPORT",
                                 "color": RED if bull else TEAL, "first_known_at": bar.available_at})
            if inputs.includes(bar):
                output["logs"].append(observation(inputs, bar, variant, "OBSERVE", "invalidated", zone))
                output["logs"].append(observation(inputs, bar, variant, "OBSERVE", "inverse-zone", zone))
    final = timing[-1]
    tracked_in_window = inputs.includes(final) and not settled_before_window
    if tracked_in_window:
        output["logs"].append(observation(inputs, final, variant, "OBSERVE", "zone-sample-end",
                                           {**zone, "zone_touched": touched, "midpoint_touched": midpoint_touched,
                                            "midpoint_limit_reached": limit_reached, "invalidated": inverse_start is not None,
                                            "inverse_retested": inverse_touched}))
    for item in markers:
        item["zone_id"] = zone["zone_id"]
    return overlays, markers, tracked_in_window


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    timing = inputs.stream("15m").bars
    timestamps = [bar.opened_at for bar in timing]
    panels, series = [], {}
    trade_panels = []
    palette = {"background": "#080808", "up": TEAL, "down": RED}
    retest_zones, retest_markers = [], []
    origins = [bar.opened_at for bar in timing if inputs.includes(bar)]
    for interval in ("4h", "1h"):
        bars = inputs.stream(interval).bars
        formation_opens = [bar.opened_at for bar in bars]
        name = f"fvg-{interval}"
        zones, numbers = [], []
        entries, limit_entries = {}, {}
        visible = {bar.opened_at: bar for bar in bars if inputs.includes(bar)}
        eligible = 0
        for i, (first, second, third) in enumerate(zip(bars, bars[1:], bars[2:])):
            if i % 128 == 0 and cancelled():
                raise Cancelled()
            in_range = inputs.includes(third)
            if not _consecutive(inputs, first, second, interval) or not _consecutive(inputs, second, third, interval):
                continue
            eligible += int(in_range)
            zone = _gap(first, second, third, interval)
            if not zone:
                continue
            bull = zone["direction"] == "BULLISH"
            stop = first.low * .999 if bull else first.high * 1.001
            before = len(output["logs"])
            overlays, touches, tracked_in_window = _track(inputs, output, zone, third, timing, timestamps, name,
                                                          entries, limit_entries, stop, cancelled)
            if not in_range and not tracked_in_window and len(output["logs"]) == before:
                continue
            eligible += int(not in_range)
            origins.append(first.opened_at)
            for n, bar in enumerate((first, second, third), 1):
                visible[bar.opened_at] = bar
                label = marker(bar, str(n), GOLD, shape="number", price=bar.low if n < 3 else bar.high)
                label.update(first_known_at=third.available_at, zone_id=zone["zone_id"])
                numbers.append(label)
            formation_end = bars[-1].opened_at
            if overlays:
                # Use a timestamp on the formation chart for the last tracked 15m candle.
                last_active = bars[bisect_right(formation_opens, overlays[0]["end"]) - 1]
                formation_end = last_active.opened_at
                visible[formation_end] = last_active
            zones.append({"start": second.opened_at, "end": formation_end, "low": zone["gap_low"],
                          "high": zone["gap_high"], "middle": zone["midpoint"],
                          "label": "IMBALANCE" if zone["direction"] == "BULLISH" else "BEARISH FVG",
                          "color": PURPLE if zone["direction"] == "BULLISH" else RED,
                          "first_known_at": zone["formed_at"], "zone_id": zone["zone_id"]})
            if in_range:
                event = observation(inputs, third, name, zone["direction"], "gap-formed", zone)
                output["logs"].insert(before, event)
                if not timing or bisect_left(timestamps, zone["formed_at"]) == len(timing):
                    output["logs"].append(observation(inputs, third, name, "OBSERVE", "retest-unavailable",
                                                       {"zone_id": zone["zone_id"], "affected_interval": "15m"},
                                                       reason=inputs.stream("15m").reason or "No later 15m bars"))
                    output["logs"].append(observation(inputs, third, name, "OBSERVE", "zone-sample-end",
                                                       {**zone, "zone_touched": None, "midpoint_touched": None, "midpoint_limit_reached": None,
                                                        "invalidated": None, "inverse_retested": None}))
            retest_zones.extend({**item, "label": f"{interval} {item['label']}"} for item in overlays)
            retest_markers.extend(touches)
        if eligible and any(inputs.includes(bar) for bar in timing):
            trade_panels.append(trade_panel(name, timing, entries, bracket=True, hold_sessions=20))
            trade_panels.append(trade_panel(f"{name}-midpoint-limit", timing, limit_entries, bracket=True,
                                            hold_sessions=20, limit_entries=True))
        if visible:
            series[interval] = candles(visible[stamp] for stamp in sorted(visible))
            panels.append({"id": name, "title": f"{interval} formation", "interval": interval, "trade_variants": [],
                           "palette": palette, "zones": zones, "markers": numbers, "midpoint_color": GOLD})
    if origins and timing:
        beginning = min(origins)
        series["15m"] = candles(bar for bar in timing if bar.opened_at >= beginning)
        panels.append({"id": "fvg-retests", "title": "15m gap returns and inverse zones", "interval": "15m",
                       "trade_variants": [panel.name for panel in trade_panels], "show_trade_bracket": True,
                       "palette": palette, "zones": retest_zones, "markers": retest_markers, "midpoint_color": GOLD})
    panels.sort(key=lambda panel: len(series[panel["interval"]]) < 3)
    if panels:
        output["custom_chart"] = chart_spec(output, layout="price", frames=FRAMES, series=series, panels=panels)
        output["result_kinds"].append("chart")
    replay_intraday(inputs, output, timing, trade_panels, cancelled=cancelled)
    if not output["performance"]:
        output["coverage"]["reason"] = ("No 15m execution bars in the selected dates"
                                        if not any(inputs.includes(bar) for bar in timing)
                                        else "No qualifying consecutive 4h or 1h formation history")
    output["signals"].sort(key=lambda row: row["first_known_at"])
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
