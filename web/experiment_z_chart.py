"""Trade-detail views of the saved 056 price and oscillator panes."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from math import isclose

from core.independent_experiments.contracts import FrozenStream
from core.independent_experiments.output import candles
from core.independent_experiments.z_math import Settings, oscillator, rolling_scores


def _warmup(saved: dict, stream: FrozenStream | None, start: int, signal: dict,
            missing: set[int], osc: dict) -> tuple[list, dict]:
    """Recover omitted lead-in from the verified tape, checking the join to the saved score."""
    scales = {"Z difference": 1, "3 × Z difference": 3}
    scale = scales.get(osc["histogram"]["unit"])
    if not stream or not missing or scale is None or not saved["evidence"].get("settings"):
        return [], {}
    settings = Settings(**saved["evidence"]["settings"])
    index = bisect_right(stream.bars, signal["time"], key=lambda bar: bar.opened_at)
    points = rolling_scores(stream.bars[:index], settings, lambda: False)
    if not points or points[-1].bar.opened_at != signal["time"]:
        return [], {}
    expected = signal.get("evidence") or {}
    for field in ("z", "momentum"):
        value = getattr(points[-1], field)
        if value is None or expected.get(field) is None or not isclose(value, expected[field], abs_tol=1e-12):
            return [], {}
    extra = [p for p in points if start <= p.bar.opened_at < signal["time"] and p.bar.opened_at in missing]
    return candles(p.bar for p in extra), oscillator(extra, settings.extreme, momentum_scale=scale)


def trade_chart(saved: dict, record: dict, stream: FrozenStream | None) -> dict:
    """Show the selected trade, with twelve bars of lead-in and five bars after its exit."""
    chart = saved["custom_chart"]
    panel, = chart["panels"]
    osc = panel["oscillator"]
    bars = chart["candles"]["4h"]
    variant = record["variant"]
    signals = [s for s in saved["signals"] if s["variant"] == variant]
    entry = next((s for s in signals if s["status"] == "entry-queued"
                  and s.get("first_known_at") == record.get("signal_time")), None)
    exit_known = (record.get("exit_trigger") or {}).get("first_known_at")
    exit_signal = next((s for s in signals if s["status"] == "exit-queued"
                        and exit_known is not None and s.get("first_known_at") == exit_known), None)
    buy = record["action"] == "BUY"
    entry_fill = record.get("entry_bar_time") or record["entry_time"]
    exit_fill = record.get("time") or record["exit_time"]
    anchor = entry["time"] if entry else entry_fill
    times = [bar.opened_at for bar in stream.bars] if stream else [b["time"] for b in bars]
    window = times[max(0, bisect_left(times, anchor) - 12):bisect_right(times, exit_fill) + 5]
    if not window:
        return chart
    left, right = window[0], window[-1]
    stored = {b["time"] for b in bars}
    missing = {t for t in window if t < anchor and t not in stored}
    extra, prefix = _warmup(saved, stream, left, entry, missing, osc) if entry else ([], {})

    def within(rows, added=()):
        return sorted([*added, *(r for r in rows if left <= r["time"] <= right)], key=lambda r: r["time"])

    markers = []

    def mark(time, label, buying, fill):
        color = ("#77c9ff" if buying else "#ff9da9") if fill else ("#32ffd1" if buying else "#ff6978")
        markers.append({"time": time, "text": label, "color": color,
                        "shape": "circle" if fill else ("arrowUp" if buying else "arrowDown"),
                        "position": "belowBar" if buying else "aboveBar"})

    if entry:
        mark(anchor, "Entry signal", buy, False)
    mark(entry_fill, "Buy fill" if buy else "Sell fill", buy, True)
    if exit_signal:
        mark(exit_signal["time"], "Exit signal", not buy, False)
    mark(exit_fill, "Sell fill" if buy else "Buy fill", not buy, True)

    evidence = record.get("evidence") or {}
    levels = []
    if variant == "z-trend":
        levels.append({"price": 1, "title": "Trend", "color": "#e4b65b"})
    elif evidence.get("adverse_z") is not None:
        levels.append({"price": evidence["adverse_z"], "title": "Adverse", "color": "#e4b65b"})
    oscillator_view = {**osc, "trade_levels": levels, "table": {**osc["table"], "rows": within(
        osc["table"]["rows"], prefix.get("table", {}).get("rows", ())) }}
    for name in ("line", "histogram"):
        oscillator_view[name] = {**osc[name], "data": within(osc[name]["data"], prefix.get(name, {}).get("data", ()))}
    return {**chart, "candles": {**chart["candles"], "4h": within(bars, extra)},
            "panels": [{**panel, "markers": markers, "guides": [], "oscillator": oscillator_view,
                        "trade_focus": {"time": anchor, "label": "Entry signal" if entry else "Entry fill bar"}}]}
