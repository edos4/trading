"""Qwerty Pi Research’s four independent long-only EMA panels."""
from __future__ import annotations

from typing import Callable

import numpy as np

from core.experiments.adapters import Variant
from core.experiments.contracts import BatchRequest
from core.experiments.history import frame
from core.experiments.replay import Cancelled, replay_panels
from core.independent_experiments.cli import main
from core.independent_experiments.contracts import ExperimentOutput, Interval, RunInputs
from core.independent_experiments.output import candles, chart_spec, evidence_row, file_digest, line, result
from indicators._math import ema

SOURCE_ID = "406-qwerty-pi-research-1HHCmscLAJ"
REQUIREMENTS: tuple[Interval, ...] = ("1d",)
SOURCE = {
    "id": SOURCE_ID, "version": "406-ema-panels-v3", "code_sha256": file_digest(__file__),
    "video_sha256": "668bb518c9f1d1e98a075cab3fc36bcfece7cc83b3c6d2e5aef1d3c1dceb1993",
    "writeup_sha256": "723856258dcb727f6069b88a9a6a5df9cc6e0e11208efb818b8a20a0d891b8d1",
    "example_instrument": "Unspecified",
}
FRAME = "frames/00-0000.00s.jpg"
EVIDENCE = (
    evidence_row("406.cross", "Verified", FRAME, "Fast EMA crosses above and below the slow EMA.",
                 "_cross", "test_406_poster_and_replay"),
    evidence_row("406.entry.or", "Verified", FRAME + " lower left",
                 "10/50 up-cross OR price above EMA100. Exit remains the 10/50 down-cross.",
                 "_panels", "test_406_poster_and_replay"),
    evidence_row("406.poster", "Verified", FRAME,
                 "Dark 2×2 order: blue/yellow, white/pale yellow, blue/yellow/red, red/yellow. Green/red candles.",
                 "PANELS", "test_406_poster_and_replay"),
    evidence_row("406.execution", "Execution convention", "How to use or reproduce it",
                 "Daily close EMA seeded at the first close, common warmup, one long per panel, next-open fills.",
                 "run", "test_406_poster_and_replay"),
)
ASSUMPTIONS = (
    "1d completed closes, recursive EMA seeded at the first available close.",
    "All four panels use a common 501-bar seed history before accepting decisions.",
    "Independent fixed-notional long-only books. One open position per panel and symbol.",
    "The OR panel may queue a new entry on a later close after its exit fills if price is still above EMA 100.",
    "Research comparison: require a fresh EMA10/50 up-cross and a close above EMA100, then exit on the same down-cross as the poster book.",
    "Signals known at close availability. Orders fill on a later bar open under the daily execution settings.",
)
PANELS = (
    ("ema-10-50", (10, 50), ("#3366ff", "#ffe85d")),
    ("ema-8-21", (8, 21), ("#ffffff", "#fff4a6")),
    ("ema-10-50-or-100", (10, 50, 100), ("#3366ff", "#ffe85d", "#ff244e")),
    ("ema-20-50", (20, 50), ("#ff244e", "#ffe85d")),
)
WARMUP = 501
FILTERED_PANEL = "ema-10-50-and-100"


def _cross(fast: np.ndarray, slow: np.ndarray) -> np.ndarray:
    cross = np.zeros(len(fast), dtype=bool)
    cross[1:] = (fast[:-1] <= slow[:-1]) & (fast[1:] > slow[1:])
    return cross


def _panels(close: np.ndarray, averages: dict[int, np.ndarray]) -> list[Variant]:
    panels = []
    for name, periods, _ in PANELS:
        fast_period, slow_period = periods[:2]
        fast, slow = averages[fast_period], averages[slow_period]
        above = _cross(fast, slow)
        under = _cross(slow, fast)
        has_or = len(periods) == 3
        price_above = close > averages[100] if has_or else np.zeros_like(above)

        def readings(index, periods=periods, above=above, under=under, price_above=price_above):
            return {**{f"ema{period}": float(averages[period][index]) for period in periods},
                    "crossed_up": bool(above[index]), "crossed_down": bool(under[index]),
                    **({"operator": "OR", "price_above_100": bool(price_above[index])} if len(periods) == 3 else {})}

        panels.append(Variant(name, WARMUP, (above | price_above).astype(int), under,
                              readings, kind="trades", policy={"record_exit_trigger": True}))
    return panels


def _filtered_panel(close: np.ndarray, averages: dict[int, np.ndarray]) -> Variant:
    fast, slow = averages[10], averages[50]
    above = _cross(fast, slow)
    under = _cross(slow, fast)
    price_above = close > averages[100]

    def readings(index):
        return {**{f"ema{period}": float(averages[period][index]) for period in (10, 50, 100)},
                "crossed_up": bool(above[index]), "crossed_down": bool(under[index]),
                "operator": "AND", "price_above_100": bool(price_above[index])}

    return Variant(FILTERED_PANEL, WARMUP, (above & price_above).astype(int), under,
                   readings, kind="trades", policy={"record_exit_trigger": True})


def decision_markers(signals: list[dict], variant: str) -> list[dict]:
    """Build poster arrows from one book’s saved close decisions."""
    markers = []
    for row in signals:
        if row["variant"] != variant or row["status"] not in {"entry-queued", "exit-queued"}:
            continue
        entry = row["status"] == "entry-queued"
        markers.append({"time": row["time"], "first_known_at": row["first_known_at"],
                        "text": "ENTRY" if entry else "EXIT", "kind": "decision",
                        "color": "#77ff76" if entry else "#ff7887",
                        "shape": "arrowUp" if entry else "arrowDown",
                        "position": "belowBar" if entry else "aboveBar"})
    return markers


def run(inputs: RunInputs, *, cancelled: Callable[[], bool]) -> ExperimentOutput:
    if cancelled():
        raise Cancelled()
    output = result(inputs, SOURCE, REQUIREMENTS, EVIDENCE, ASSUMPTIONS)
    if inputs.effective_daily_end:
        output["evidence"]["effective_daily_end"] = str(inputs.effective_daily_end)
    stream = inputs.stream("1d")
    bars = tuple(bar for bar in stream.bars if not inputs.effective_daily_end or bar.session_date <= inputs.effective_daily_end)
    if not bars:
        output["coverage"]["reason"] = "No history"
        output["logs"].append({"symbol": inputs.symbol, "date": str(inputs.start_date),
                               "status": "unavailable", "reason": stream.reason or "1d history unavailable"})
        return output
    rows = [{"date": str(bar.session_date), "ts": bar.opened_at, **bar.model_dump()} for bar in bars]
    daily = frame(rows)
    daily["opened_at"] = [bar.opened_at for bar in bars]
    daily["available_at"] = [bar.available_at for bar in bars]
    close = daily.close.to_numpy()
    averages = {period: ema(close, period) for period in (8, 10, 20, 21, 50, 100)}
    request = BatchRequest(market=inputs.market, start_date=inputs.start_date, end_date=inputs.end_date,
                           idempotency_key="native-daily-policy", **inputs.execution.model_dump())
    replay = replay_panels(inputs.symbol, daily, request,
                           [*_panels(close, averages), _filtered_panel(close, averages)], cancel=cancelled,
                           closed_through=inputs.effective_daily_end)
    output["coverage"].update(replay["coverage"])
    if not replay["coverage"]["in_range_bars"]:
        output["coverage"]["reason"] = "No bars inside the selected dates"
        return output
    for field in ("signals", "trades", "positions", "outcomes", "logs", "variants", "equity", "exposure"):
        output[field] = replay[field]
    by_day = {str(bar.session_date): bar for bar in bars}
    for event in [*output["signals"], *output["logs"]]:
        bar = by_day[event["date"]]
        known_at = bar.opened_at if event["status"] in {"filled", "rejected", "expired"} else bar.available_at
        event.update(time=bar.opened_at, first_known_at=known_at, timestamp=known_at)
    decisions = {(row["variant"], row["date"]): row["evidence"]
                 for row in output["signals"] if row["status"] == "entry-queued"}
    for record in [*output["trades"], *output["positions"]]:
        record["signal_time"] = by_day[record["signal_date"]].available_at
        record["entry_time"] = by_day[record["entry_date"]].opened_at
        record["evidence"] = decisions[(record["variant"], record["signal_date"])]
        if "exit_date" in record:
            exit_bar = by_day[record["exit_date"]]
            record["exit_time"] = (exit_bar.closed_at if record["exit_reason"] == "end-date-liquidation"
                                   else exit_bar.opened_at)
        elif mark_bar := by_day.get(record.get("mark_date")):
            record["mark_time"] = mark_bar.available_at
        if trigger := record.get("exit_trigger"):
            trigger["first_known_at"] = by_day[trigger["date"]].available_at
    start = next(i for i, bar in enumerate(bars) if inputs.includes(bar))
    visible = bars[start:]
    panels = []
    for name, periods, colors in PANELS:
        panels.append({"id": name, "title": " / ".join(f"EMA {period}" for period in periods),
                       "trade_variants": [name, FILTERED_PANEL] if len(periods) == 3 else [name],
                       "interval": "1d", "palette": {"background": "#080f0b", "up": "#28e65f", "down": "#ed2749"},
                       "lines": [line(f"EMA {period}", color, visible, averages[period][start:].tolist())
                                 for period, color in zip(periods, colors, strict=True)],
                       "markers": decision_markers(output["signals"], name)})
    output["custom_chart"] = chart_spec(output, layout="poster-grid", frames=[FRAME],
                                        series={"1d": candles(visible)}, panels=panels)
    output["result_kinds"] = ["chart"]
    if any(item["status"] == "completed" for item in output["variants"].values()):
        output["result_kinds"].extend(["signals", "trades", "positions", "performance"])
        output["performance"] = {
            name: {"net_pnl": values["realized_pnl"] + values["unrealized_pnl"],
                   "win_rate": values["wins"] / values["trade_count"] if values["trade_count"] else None}
            for name, values in output["variants"].items() if values["status"] == "completed"
        }
    else:
        output["coverage"]["reason"] = f"Requires {WARMUP + 1} completed daily bars including warmup"
        output["logs"].append({"symbol": inputs.symbol, "date": str(inputs.start_date), "status": "not-ready",
                               "reason": output["coverage"]["reason"]})
    return output


if __name__ == "__main__":
    raise SystemExit(main(run))
