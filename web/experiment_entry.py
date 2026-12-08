"""Explain custom-code trade entries using the readings saved by the run."""
from __future__ import annotations

from core.independent_experiments import (
    exp_048_fvg_retest, exp_056_rolling_z, exp_110_prior_day_box, exp_145_z_trend,
    exp_353_ema_pullback, exp_406_ema_panels,
)


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:.8g}"


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.3%}"


def _entry_signal(saved: dict, trade: dict) -> dict:
    """Match the decision in this sample, including a limit armed before its fill day."""
    stamp = trade.get("signal_time")
    entry_bar = trade.get("entry_bar_time")
    matches = [signal for signal in saved.get("signals", ())
               if signal["variant"] == trade["variant"] and signal["status"] == "entry-queued"
               and signal["action"] == trade["action"]
               and (signal.get("signal_time", signal.get("timestamp")) == stamp if stamp is not None
                    else signal["date"] == trade["signal_date"])
               and (entry_bar is None or signal.get("entry_bar_time") == entry_bar)]
    return matches[0] if len(matches) == 1 else {}


def _candle(saved: dict, interval: str, stamp: int | None) -> dict:
    chart = saved.get("custom_chart") or {}
    return next((bar for bar in chart.get("candles", {}).get(interval, ()) if bar["time"] == stamp), {})


def _fvg(saved: dict, trade: dict, reading: dict, signal: dict) -> list[tuple[str, str]]:
    if not reading.get("formation"):
        return []
    bull = trade["action"] == "BUY"
    direction = "bullish" if bull else "bearish"
    low, high = _number(reading.get("gap_low")), _number(reading.get("gap_high"))
    rows = [("Gap formation", f"Three consecutive {reading['formation']} candles formed a {direction} fair value gap from {low} to {high}.")]
    dale = trade["variant"] == exp_048_fvg_retest.DALE
    if dale:
        count = reading["stack_count"]
        profile = reading["profile"]
        rows = [("Gap formation", f"{count} {direction} 30m gap{'s' if count > 1 else ''} from {low} to {high}. "
                 f"Width {_number(reading['gap_width'])} met the mean 15m range of {_number(profile['mean_range'])}."),
                ("Volume profile estimate", f"Estimated volume in the entry bin was {_number(profile['volume_ratio'])} "
                 "times the average across 20 bins (minimum 1.5).")]
    confirmation = reading.get("confirmation") or {}
    if confirmation.get("status") == "confirmed":
        body_share = _percent(confirmation.get("directional_body_share"))
        repeated_share = _percent(confirmation.get("repeated_range_share"))
        rows.append(("Lower-timeframe confirmation",
                     f"Candle 2’s body covered at least half its range. On the {confirmation['interval']} chart, "
                     f"one {direction} body covered {body_share} of the gap (required >50%), and overlapping "
                     f"candle ranges covered {repeated_share} (required ≤50%)."))
    if trade["variant"].endswith("-sweep-bos") and (reading.get("setup_context") or {}).get("qualified"):
        sweep = _number((reading.get("sweep_anchor") or {}).get("price"))
        structure = _number((reading.get("structure_break_anchor") or {}).get("price"))
        rows.append(("Sweep and structure break",
                     f"Candle 1 swept the prior swing at {sweep} and closed back through it. "
                     f"Candle 2 closed beyond the opposite swing at {structure}."))
    rows.append(("First return", "The gap was still eligible on its first return after formation."))
    if reading.get("limit_price") is not None:
        limit = _number(reading["limit_price"])
        stamp = trade.get("entry_bar_time")
        bar = _candle(saved, "15m", stamp)
        if stamp is None:
            fill = "Price reached the resting limit."
        elif trade.get("entry_time") == stamp:
            open_price = _number(bar.get("open", trade.get("entry_reference_price")))
            fill = f"The 15m open ({open_price}) was already at or {'below' if bull else 'above'} the limit."
        else:
            edge = "low" if bull else "high"
            wick = f" ({edge} {_number(bar[edge])})" if edge in bar else ""
            fill = (f"Price reached the limit during the 15m candle{wick}. "
                    "The replay records an intrabar fill at the candle close.")
        label, reference = ("Midpoint limit", "the gap midpoint")
        if dale:
            label, reference = "Candle 1 limit", "the first candle’s " + ("high" if bull else "low")
        rows.append((label, f"A resting {trade['action']} limit was armed at {reference} ({limit}). {fill}"))
    elif reading.get("rejection_level") is not None:
        close = _number(signal.get("decision_price"))
        level = _number(reading["rejection_level"])
        boundary = "midpoint" if reading["rejection_level"] == reading.get("midpoint") else "near edge"
        rows.append(("15m rejection",
                     f"The candle overlapped the gap and closed at {close}, {'above' if bull else 'below'} the "
                     f"{boundary} ({level}). Its wick stayed clear of the stop and its close stayed short of the target."))
        rows.append(("Order fill", "The rejection queued an entry for a later 15m bar open."))
    return rows


def _z_score(saved: dict, trade: dict, reading: dict) -> list[tuple[str, str]]:
    variant = trade["variant"]
    z, momentum = _number(reading.get("z")), _number(reading.get("momentum"))
    if variant == "z-trend":
        streak = _number(reading.get("bars_above_one"))
        setup = ("Trend confirmation", f"{streak} consecutive 4h closes had Z > +1 and positive momentum. "
                 f"The latest Z was {z} with momentum {momentum}.")
    elif variant in {"z-reversion-long", "z-reversion-short"}:
        bull = variant == "z-reversion-long"
        extreme = saved.get("evidence", {}).get("settings", {}).get("extreme")
        extreme = -extreme if bull and extreme is not None else extreme
        adverse = _number(reading.get("adverse_z"))
        bounds = (adverse, _number(extreme)) if bull else (_number(extreme), adverse)
        setup = ("Fresh mean-reversion signal", f"The 4h Z-score ({z}) was strictly between {bounds[0]} and "
                 f"{bounds[1]}, with {'positive' if bull else 'negative'} momentum ({momentum}).")
    else:
        return []
    return [setup, ("Order fill", "The qualifying close queued an entry for a later 4h bar open.")]


def _prior_day_box(trade: dict, reading: dict, bar: dict) -> list[tuple[str, str]]:
    bull = trade["action"] == "BUY"
    low, high = reading.get("prior_low"), reading.get("prior_high")
    box = f"{_number(low)} to {_number(high)}"
    midpoint = _number(reading.get("midpoint"))
    pattern = ", ".join(name.replace("-", " ") for name in reading.get("patterns", ()))
    quarter = "lower" if bull else "upper"
    wick = "low" if bull else "high"
    level = None if low is None or high is None else low + (high - low) * (.25 if bull else .75)
    return [
        ("Prior-day range", f"The session opened at {_number(reading.get('session_open'))}, inside the prior range "
         f"({box}). An earlier candle reached the midpoint ({midpoint})."),
        ("15m reversal", f"The {pattern or 'reversal pattern'} reached the {quarter} quarter "
         f"({wick} {_number(bar.get(wick))}, boundary {_number(level)}) and closed at "
         f"{_number(reading.get('signal_close'))}, {'below' if bull else 'above'} the midpoint."),
        ("Volume and cooldown", f"Volume was {_number(reading.get('volume'))}, above twice the 20-bar average "
         f"({_number(reading.get('volume_sma20'))}). The three-bar signal cooldown was satisfied."),
        ("Order fill", "The reversal queued an entry for a later 15m open in the same session, on the reversal’s side of the midpoint."),
    ]


def _ema_pullback(interval: str, reading: dict, bar: dict, close: float | None) -> list[tuple[str, str]]:
    fast, mid, slow = (_number(reading.get(f"ema{period}")) for period in (20, 50, 100))
    return [
        ("Bullish alignment", f"EMA 20 ({fast}) > EMA 50 ({mid}) > EMA 100 ({slow}) on two consecutive {interval} candles."),
        ("Fresh pullback", f"The low ({_number(reading.get('pullback_low'))}) dipped below the previous close "
         f"({_number(reading.get('prior_close'))}) and reached EMA 20 without breaking below EMA 50. "
         f"The candle closed at {_number(close)}, above both its open ({_number(bar.get('open'))}) and EMA 20."),
        ("Order fill", f"The pullback queued an entry for a later {interval} bar open."),
    ]


def _ema_panels(trade: dict, reading: dict, close: float | None) -> list[tuple[str, str]]:
    panels = {name: periods[:2] for name, periods, _ in exp_406_ema_panels.PANELS}
    panels[exp_406_ema_panels.FILTERED_PANEL] = (10, 50)
    periods = panels.get(trade["variant"])
    if periods is None:
        return []
    fast, slow = periods
    fast_value, slow_value = (_number(reading.get(f"ema{period}")) for period in periods)
    crossover = f"EMA {fast} crossed above EMA {slow}" if reading.get("crossed_up") else f"No EMA {fast}/{slow} up-cross"
    rows = [("Daily EMA crossover", f"{crossover}. EMA {fast} was {fast_value} and EMA {slow} was {slow_value}.")]
    if operator := reading.get("operator"):
        relation = "above" if reading.get("price_above_100") else "at or below"
        requirement = "Both conditions are required." if operator == "AND" else "Either condition can trigger entry."
        rows.append(("EMA 100 condition", f"The daily close ({_number(close)}) was {relation} EMA 100 "
                     f"({_number(reading.get('ema100'))}). {requirement}"))
    return [*rows, ("Order fill", "The daily signal queued an entry for a later session open.")]


def trade_entry(source: str, saved: dict, trade: dict) -> dict:
    """Return the human-readable conditions and raw entry evidence for the chart."""
    signal = _entry_signal(saved, trade)
    reading = trade.get("evidence") or signal.get("evidence")
    rows = []
    if reading:
        if source == exp_048_fvg_retest.SOURCE_ID:
            rows = _fvg(saved, trade, reading, signal)
        elif source in {exp_056_rolling_z.SOURCE_ID, exp_145_z_trend.SOURCE_ID}:
            rows = _z_score(saved, trade, reading)
        elif source == exp_110_prior_day_box.SOURCE_ID:
            rows = _prior_day_box(trade, reading, _candle(saved, "15m", signal.get("time")))
        elif source == exp_353_ema_pullback.SOURCE_ID:
            interval = saved["timeframes"][0]
            bar = _candle(saved, interval, signal.get("time"))
            rows = _ema_pullback(interval, reading, bar, signal.get("decision_price", bar.get("close")))
        elif source == exp_406_ema_panels.SOURCE_ID:
            rows = _ema_panels(trade, reading, signal.get("decision_price"))
    return {"entry_conditions": [{"label": label, "detail": detail} for label, detail in rows],
            "event_evidence": reading}
