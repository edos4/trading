"""Apply the shared fill policy to custom experiment trade decisions."""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from core.experiments.adapters import Variant
from core.experiments.contracts import BatchRequest
from core.experiments.replay import replay_panels
from core.independent_experiments.contracts import Bar, ExperimentOutput, RunInputs

STOP_LOSS_PCT = 0.03
STOP_LOSS_ASSUMPTION = (
    f"A {STOP_LOSS_PCT:.0%} stop loss is measured from the entry fill. "
    "A tighter strategy stop takes precedence."
)

EXECUTION_ASSUMPTION = (
    "A completed-bar decision fills at the first available later bar open in the same or next session. "
    "One fixed-notional position per rule and symbol, subject to fees, slippage, liquidity and short eligibility. "
    "Intrabar stop and target fills are recorded at the bar close when the exact fill time is unknown."
)


def trade_panel(name: str, bars: tuple[Bar, ...], entries: dict[int, tuple[int, dict]], *,
                exits: dict[int, dict] | None = None, warmup: int = 0,
                bracket: bool = False, hold_sessions: int = 0, entry_same_session: bool = False,
                limit_entries: bool = False) -> Variant:
    sides = np.zeros(len(bars), dtype=int)
    closing = np.zeros(len(bars), dtype=bool)
    readings = {}
    exits = exits or {}
    for index, bar in enumerate(bars):
        if entry := entries.get(bar.opened_at):
            sides[index], readings[index] = entry
        if bar.opened_at in exits:
            closing[index] = True
            readings[index] = {**readings.get(index, {}), **exits[bar.opened_at]}
    return Variant(name, warmup, sides, closing, lambda i: readings.get(i, {}), kind="trades",
                   policy={"record_exit_trigger": True, "setup_exits": bracket, "hold_bars": hold_sessions,
                           "entry_same_session": entry_same_session, "limit_entries": limit_entries})


def replay_trade_panels(inputs: RunInputs, tape: pd.DataFrame, panels: list[Variant], *,
                        cancelled: Callable[[], bool], intraday: bool = False) -> dict:
    request = BatchRequest(market=inputs.market, start_date=inputs.start_date, end_date=inputs.end_date,
                           idempotency_key="native-trade-policy", **inputs.execution.model_dump())
    return replay_panels(inputs.symbol, tape, request, panels, intraday=intraday,
                         closed_through=inputs.effective_daily_end, cancel=cancelled, stop_loss_pct=STOP_LOSS_PCT)


def replay_intraday(inputs: RunInputs, output: ExperimentOutput, bars: tuple[Bar, ...],
                    panels: list[Variant], *, cancelled: Callable[[], bool]) -> None:
    if not panels:
        return
    output["evidence"]["execution_clock"] = "intraday"
    tape = pd.DataFrame.from_records(
        ({"date": bar.session_date.isoformat(), **bar.model_dump(exclude={"session_date"})} for bar in bars),
        columns=("date", "opened_at", "closed_at", "available_at", "open", "high", "low", "close", "volume"),
    )
    replay = replay_trade_panels(inputs, tape, panels, intraday=True, cancelled=cancelled)
    for field in ("signals", "trades", "positions", "logs", "outcomes"):
        output[field].extend(replay[field])
    for field in ("variants", "equity", "exposure"):
        output[field].update(replay[field])
    if output["performance"] is None:
        output["performance"] = {}
    for name, stats in replay["variants"].items():
        if stats["status"] == "completed":
            output["performance"][name] = {
                "net_pnl": stats["realized_pnl"] + stats["unrealized_pnl"],
                "win_rate": stats["wins"] / stats["trade_count"] if stats["trade_count"] else None,
            }
    if output["performance"]:
        for field in ("signals", "trades", "positions", "performance"):
            if field not in output["result_kinds"]:
                output["result_kinds"].append(field)
    else:
        output["performance"] = None
