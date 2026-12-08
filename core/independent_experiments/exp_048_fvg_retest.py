"""Fair-value-gap replays for The Xau Cartel and Trader Dale."""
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
    "id": SOURCE_ID, "version": "048-fvg-retest-v11", "code_sha256": file_digest(__file__),
    "video_sha256": "85ff8a81454f8105098fe1c133c39d1c23cb7dd0cbe9c8887fb19ec189fdaf4b",
    "writeup_sha256": "06068ce4bfb5cab6f3d84d1f70df6f80b2ba226596908b5e6ddecfeb23f6617a",
    "example_instrument": "Gold lesson (illustrated examples)",
}
FORMATION = "frames/04-0021.11s.jpg"
TOUCH = "frames/10-0052.78s.jpg"
INVERSE = "frames/14-0073.89s.jpg"
QUALITY = "frames/17-0089.72s.jpg"
INTERVALS = "frames/19-0100.27s.jpg"
ENTRY = "frames/21-0110.83s.jpg"
FRAMES = [FORMATION, TOUCH, INVERSE, QUALITY, INTERVALS, ENTRY]
VALIDATION_INTERVAL: dict[Interval, Interval] = {"4h": "1h", "1h": "15m"}
GOLD, PURPLE, RED, TEAL = "#ffdc57", "#b182ed", "#ff4961", "#19f4b4"
EVIDENCE = (
    evidence_row("048.dale", "Alternative", "https://www.youtube.com/watch?v=qsJ6Eymf_5Q (2:19–12:02)",
                 "Trader Dale uses candle 1’s high or low, groups nearby gaps and favors size and volume confluence.",
                 "_dale_replay", "test_048_dale_first_edge"),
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
    evidence_row("048.confirmation", "Alternative", "TradingView lower-timeframe confirmation",
                 "Check price activity during candle 2 at 4h → 1h or 1h → 15m. Body and range coverage thresholds are replay assumptions.",
                 "_confirmation", "test_048_confirmation_gates_both_entry_books"),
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
    evidence_row("048.context", "Alternative", QUALITY,
                 "Both entry methods require a swept swing on candle 1 and a close through the opposite swing on candle 2.",
                 "_setup_context", "test_048_sweep_bos_required"),
    evidence_row("048.trend", "Unresolved", QUALITY,
                 "The lesson illustrates trend alignment without defining a trend filter.",
                 "run", "test_048_sweep_bos_required"),
    evidence_row("048.stop", "Unresolved", ENTRY + " and video 140.50s",
                 "Detailed stop below candle 1, recap beyond the gap. Buffer and recent-high selection are unspecified. Risk and target boxes require their actual levels.",
                 "_gap", "test_048_geometry_and_later_retests"),
)
ASSUMPTIONS = (
    "Three consecutive completed candles from the declared 4h or 1h stream. "
    "Candle 2 must close in the displacement direction and span the gap with its range.",
    "Confirm each candidate using all four lower-timeframe bars inside candle 2, available by candle 3 publication. "
    "Candle 2's body must be at least half its range. A single lower-timeframe body in the gap direction "
    "must cover more than half the zone, and at most half the zone may be covered by multiple lower-timeframe ranges.",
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
    "The required sweep and structure break use the latest strict swing high and low from up to 20 prior consecutive "
    "formation candles, each confirmed by one candle on either side before candle 1 opens. "
    "Candle 1 must wick through the swept swing and close back inside. Candle 2 must close beyond the opposite swing.",
    "Separate Trader Dale book on session-aligned 30m pairs. Use outer wicks alone. Combine consecutive outward "
    "same-direction gaps separated by at most the preceding gap width. Use the first candle’s high for buys or low for sells. "
    "Require combined width at least the mean range of 26 consecutive 15m bars through the first candle. "
    "Spread each bar’s volume uniformly across its range in 20 equal price bins. Require the entry bin to have "
    "at least 1.5 times mean bin volume. These thresholds and volume estimates are research assumptions. "
    "Retire the level after a full test or a first visit that reverses out of the zone. Use the same stop and target conventions.",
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
            "quality": "Require lower-timeframe confirmation, a sweep, a structure break and the first return.",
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


def _confirmation(zone: dict, middle: Bar, bars: tuple[Bar, ...], opens: list[int]) -> dict:
    interval = VALIDATION_INTERVAL[zone["formation"]]
    duration = INTERVAL_SECONDS[interval]
    start = bisect_left(opens, middle.opened_at)
    end = bisect_left(opens, middle.closed_at, lo=start)
    parts = bars[start:end]
    evidence = {"interval": interval, "status": "unavailable", "candles": opens[start:end],
                "directional_body_share": None, "repeated_range_share": None}
    if (len(parts) != 4 or middle.closed_at - middle.opened_at != 4 * duration
            or any(bar.opened_at != middle.opened_at + i * duration
                   or bar.closed_at != bar.opened_at + duration
                   or bar.available_at > zone["formed_at"] for i, bar in enumerate(parts))):
        return evidence

    lower, upper = zone["gap_low"], zone["gap_high"]
    side = 1 if zone["direction"] == "BULLISH" else -1
    directional_body = 0.
    for bar in parts:
        if (bar.close - bar.open) * side > 0:
            body_low, body_high = sorted((bar.open, bar.close))
            overlap = min(upper, body_high) - max(lower, body_low)
            directional_body = max(directional_body, overlap)
    # Split at clipped wick endpoints so each price segment is counted at most once.
    ranges = [(max(lower, bar.low), min(upper, bar.high)) for bar in parts
              if bar.high > lower and bar.low < upper]
    edges = sorted({price for bounds in ranges for price in bounds})
    repeated = sum(right - left for left, right in zip(edges, edges[1:])
                   if sum(low <= left and right <= high for low, high in ranges) >= 2)
    width = zone["gap_width"]
    strong_middle = 2 * zone["displacement_body"] >= zone["displacement_range"]
    confirmed = strong_middle and 2 * directional_body > width and 2 * repeated <= width
    return {**evidence, "status": "confirmed" if confirmed else "rejected",
            "directional_body_share": directional_body / width, "repeated_range_share": repeated / width}


def _setup_context(inputs: RunInputs, bars: tuple[Bar, ...], index: int, zone: dict) -> dict:
    first, second = bars[index:index + 2]
    prior = []
    for j in range(index - 1, max(-1, index - 21), -1):
        bar = bars[j]
        if bar.available_at > first.opened_at or not _consecutive(inputs, bar, bars[j + 1], zone["formation"]):
            break
        prior.append(bar)

    swings = {}
    for right, pivot, left in zip(prior, prior[1:], prior[2:]):
        if pivot.low < min(left.low, right.low):
            swings.setdefault("low", {"time": pivot.opened_at, "price": pivot.low, "first_known_at": right.available_at})
        if pivot.high > max(left.high, right.high):
            swings.setdefault("high", {"time": pivot.opened_at, "price": pivot.high, "first_known_at": right.available_at})
        if len(swings) == 2:
            break
    bull = zone["direction"] == "BULLISH"
    sweep = swings.get("low" if bull else "high")
    structure = swings.get("high" if bull else "low")
    swept = False
    if sweep:
        price = sweep["price"]
        swept = first.low < price < first.close if bull else first.close < price < first.high
    broke = False
    if structure:
        price = structure["price"]
        broke = first.close <= price < second.close if bull else second.close < price <= first.close
    return {"qualified": swept and broke, "sweep_anchor": sweep, "structure_break_anchor": structure,
            "sweep_at": first.opened_at if swept else None, "break_at": second.opened_at if broke else None}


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
    entry_eligible = zone["confirmation"]["status"] == "confirmed" and zone["setup_context"]["qualified"]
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


DALE = "fvg-30m-dale-limit"
PROFILE_BARS = 26
PROFILE_BINS = 20


def _half_hours(inputs: RunInputs, timing: tuple[Bar, ...]) -> list[Bar]:
    """Build exchange-aligned pairs without bridging a missing quarter."""
    bars = []
    for left, right in zip(timing, timing[1:]):
        bounds = cash_bounds(inputs.market, left.session_date)
        if (not bounds or (left.opened_at - bounds[0]) % 1800 or left.closed_at != right.opened_at
                or left.session_date != right.session_date):
            continue
        bars.append(Bar(opened_at=left.opened_at, closed_at=right.closed_at, available_at=right.available_at,
                        session_date=left.session_date, open=left.open, close=right.close,
                        low=min(left.low, right.low), high=max(left.high, right.high), volume=left.volume + right.volume))
    return bars


def _dale_profile(history: tuple[Bar, ...], level: float, bull: bool) -> dict:
    """Estimate volume in the price bin immediately behind the proposed entry."""
    low = min(bar.low for bar in history)
    high = max(bar.high for bar in history)
    step = (high - low) / PROFILE_BINS
    total = sum(bar.volume for bar in history)
    baseline = sum(bar.high - bar.low for bar in history) / len(history)
    if not step or not total:
        return {"volume_ratio": 0., "mean_range": baseline}
    # On an exact boundary choose support below a buy or resistance above a sell.
    edges = [low + i * step for i in range(PROFILE_BINS)] + [high]
    locate = bisect_left if bull else bisect_right
    index = min(PROFILE_BINS - 1, max(0, locate(edges, level) - 1))
    bottom, top = edges[index:index + 2]
    volume = 0.
    for bar in history:
        if bar.high == bar.low:
            if min(PROFILE_BINS - 1, max(0, locate(edges, bar.low) - 1)) == index:
                volume += bar.volume
        else:
            overlap = max(0., min(top, bar.high) - max(bottom, bar.low))
            volume += bar.volume * overlap / (bar.high - bar.low)
    return {"volume_ratio": volume * PROFILE_BINS / total, "bin_low": bottom, "bin_high": top,
            "mean_range": baseline, "profile_start": history[0].opened_at, "profile_end": history[-1].closed_at}


def _dale_replay(inputs: RunInputs, output: ExperimentOutput, timing: tuple[Bar, ...], timestamps: list[int],
                 cancelled: Callable[[], bool]) -> tuple[list[Bar], list[dict], list[dict], dict, bool]:
    bars = _half_hours(inputs, timing)
    entries, zones, returns = {}, [], []
    groups = []
    half_opens = [bar.opened_at for bar in bars]
    eligible = False
    previous = None
    for i, (first, middle, third) in enumerate(zip(bars, bars[1:], bars[2:])):
        if i % 256 == 0 and cancelled():
            raise Cancelled()
        if first.closed_at != middle.opened_at or middle.closed_at != third.opened_at:
            continue
        start = bisect_left(timestamps, first.closed_at)
        if start < PROFILE_BARS:
            continue
        eligible |= inputs.includes(third)
        bull = first.high < third.low
        if not bull and first.low <= third.high:
            continue
        side = 1 if bull else -1
        level, near = (first.high, third.low) if bull else (first.low, third.high)
        width = abs(near - level)
        # An outward extension's entire new candle lies beyond the previous
        # near edge. It cannot have touched the earlier order before publication.
        stacked = (previous is not None and previous["last"] == i - 1 and previous["side"] == side
                   and (near - previous["near"]) * side > 0
                   and abs(level - previous["near"]) <= previous["last_width"])
        if stacked:
            root = previous["root"]
            level = previous["limit_price"]
            profile = previous["profile"]
        else:
            root = i
            history = timing[start - PROFILE_BARS:start]
            if any(not _consecutive(inputs, a, b, "15m") for a, b in zip(history, history[1:])):
                continue
            profile = _dale_profile(history, level, bull)
        gap_width = abs(near - level)
        qualified = gap_width >= profile["mean_range"] and profile["volume_ratio"] >= 1.5
        zone = {"zone_id": f"30m-{bars[root].opened_at}", "formation": "30m", "timing": "15m",
                "direction": "BULLISH" if bull else "BEARISH", "side": side, "root": root, "last": i,
                "formed_at": third.available_at, "gap_low": min(level, near), "gap_high": max(level, near),
                "near": near, "last_width": width, "gap_width": gap_width, "stack_count": i - root + 1,
                "limit_price": level, "profile": profile, "qualified": qualified,
                "candles": [bar.opened_at for bar in bars[root:i + 3]]}
        if inputs.includes(third):
            output["logs"].append(observation(inputs, third, DALE, zone["direction"],
                                               "dale-stacked" if stacked else "dale-formed", zone))
        if stacked:
            groups[-1] = zone
        else:
            groups.append(zone)
        previous = zone

    for zone in groups:
        third = bars[zone["last"] + 2]
        first = bars[zone["root"]]
        side, near, level = zone["side"], zone["near"], zone["limit_price"]
        bull = side == 1
        start = bisect_left(timestamps, third.closed_at)
        end = len(timing) - 1
        bracket = None
        for j in range(start, len(timing)):
            if j % 256 == 0 and cancelled():
                raise Cancelled()
            bar = timing[j]
            adverse = bar.low if bull else bar.high
            if not _consecutive(inputs, timing[j - 1], bar, "15m"):
                status = "dale-coverage-gap"
            elif bracket and (bar.open - near) * side > 0:
                status = "dale-spent"
            elif (adverse - near) * side > 0:
                continue
            elif bar.opened_at < zone["formed_at"]:
                status = "dale-before-publication"
            else:
                if bracket is None:
                    stop = first.low * .999 if bull else first.high * 1.001
                    bracket = _return_bracket(third, timing, start, j, bull, stop)
                if (adverse - level) * side <= 0:
                    status = "dale-filled-zone"
                    if zone["qualified"] and inputs.includes(bar) and bar.volume > 0:
                        entries[bar.opened_at] = (side, {
                            **zone, **bracket, "entry_rule": "candle 1 limit", "armed_at": zone["formed_at"],
                            "order_session": str(datetime.fromtimestamp(zone["formed_at"], ZoneInfo(inputs.session_tz)).date()),
                        })
                elif (bar.close - near) * side > 0:
                    status = "dale-spent"
                else:
                    continue
            end = j
            if inputs.includes(bar):
                output["logs"].append(observation(inputs, bar, DALE, "OBSERVE", status, zone))
            break
        if not inputs.includes(third) and not inputs.includes(timing[end]):
            continue
        eligible = True
        box = {"zone_id": zone["zone_id"], "low": zone["gap_low"], "high": zone["gap_high"],
               "first_known_at": third.available_at, "color": TEAL if bull else RED,
               "label": f"Dale ×{zone['stack_count']} · {level:g}" + ("" if zone["qualified"] else " · filtered")}
        last = bars[bisect_right(half_opens, timing[end].opened_at) - 1]
        zones.append({**box, "start": first.opened_at, "end": last.opened_at})
        published = bisect_left(timestamps, third.available_at)
        if published <= end:
            returns.append({**box, "start": timestamps[published], "end": timestamps[end]})
    return bars, zones, returns, entries, eligible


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
        validation_bars = inputs.stream(VALIDATION_INTERVAL[interval]).bars
        validation_opens = [bar.opened_at for bar in validation_bars]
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
            zone["confirmation"] = _confirmation(zone, second, validation_bars, validation_opens)
            context = _setup_context(inputs, bars, i, zone)
            zone["setup_context"] = context
            zone["sweep_anchor"] = context["sweep_anchor"] if context["sweep_at"] is not None else None
            zone["structure_break_anchor"] = context["structure_break_anchor"] if context["break_at"] is not None else None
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
            if context["qualified"]:
                sweep = marker(first, "Liquidity sweep", GOLD, price=context["sweep_anchor"]["price"])
                structure = marker(second, "Structure break", GOLD, price=context["structure_break_anchor"]["price"])
                for label in (sweep, structure):
                    label.update(first_known_at=third.available_at, zone_id=zone["zone_id"])
                numbers.extend((sweep, structure))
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
            trade_panels.append(trade_panel(f"{name}-sweep-bos", timing, entries, bracket=True, hold_sessions=20))
            trade_panels.append(trade_panel(f"{name}-midpoint-limit-sweep-bos", timing, limit_entries, bracket=True,
                                            hold_sessions=20, limit_entries=True))
        if visible:
            series[interval] = candles(visible[stamp] for stamp in sorted(visible))
            panels.append({"id": name, "title": f"{interval} formation", "interval": interval, "trade_variants": [],
                           "palette": palette, "zones": zones, "markers": numbers, "midpoint_color": GOLD})
    halves, dale_zones, dale_returns, dale_entries, dale_eligible = _dale_replay(
        inputs, output, timing, timestamps, cancelled)
    if dale_eligible:
        trade_panels.append(trade_panel(DALE, timing, dale_entries, bracket=True, hold_sessions=20, limit_entries=True))
    if dale_zones:
        origins.extend(box["start"] for box in dale_zones)
        series["30m"] = candles(bar for bar in halves if bar.opened_at >= min(origins))
        panels.append({"id": "fvg-30m", "title": "30m Trader Dale formation", "interval": "30m",
                       "trade_variants": [], "palette": palette, "zones": dale_zones, "markers": []})
        retest_zones.extend(dale_returns)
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
                                        else "Insufficient 30m, 1h or 4h formation history")
    output["signals"].sort(key=lambda row: row["first_known_at"])
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
