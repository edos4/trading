"""Allocate shared cash to the long entry opportunities in a frozen experiment."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from itertools import chain
from math import ulp

from core.experiments.contracts import BatchRequest
from core.experiments.history import shift_session
from core.experiments.store import ExperimentStore, unpacked


def cash_portfolios(store: ExperimentStore, batch_id: str, source_id: str, variants: Iterable[str], request: BatchRequest,
                    *, holdout: bool = False) -> dict[str, dict]:
    """One account per variant. Admission may use only cash at the signal close."""
    orders = {name: [] for name in variants}
    if not orders:
        return {}
    with store.connect() as con:
        for row in con.execute("SELECT payload FROM results WHERE batch=? AND source=?", (batch_id, source_id)):
            result = unpacked(row["payload"])
            sample = result.get("holdout", {}) if holdout else result
            fills = {(r["variant"], r["signal_date"]): r
                     for r in chain(sample.get("trades", []), sample.get("positions", []))
                     if r["variant"] in orders and r["action"] == "BUY"}
            for signal in sample.get("signals", []):
                name = signal.get("variant")
                if name in orders and signal["status"] == "entry-queued" and signal["action"] == "BUY":
                    day = signal["date"]
                    orders[name].append((day, signal["symbol"], fills.pop((name, day), None)))
            if fills:
                raise ValueError("The saved fills have incomplete entry decision records")
    return {name: _allocate(entries, request) for name, entries in orders.items()}


def _allocate(entries: list, request: BatchRequest) -> dict:
    # Within each session, execute reserved entries, credit actual exits, then
    # allocate at the close in symbol order. Unfilled orders compete for cash too.
    entry, exit_fill, decision = range(3)
    events = []
    for signal_day, symbol, fill in entries:
        key = (symbol, signal_day)
        events.append((signal_day, decision, key, None))
        fill_day = (fill["entry_date"] if fill else
                    shift_session(request.market, date.fromisoformat(signal_day), 1).isoformat())
        events.append((fill_day, entry, key, fill))
        if fill and fill.get("exit_date"):
            events.append((fill["exit_date"], exit_fill, key, fill))
    events.sort(key=lambda event: event[:3])

    ticket = request.position_notional
    cash = request.initial_capital
    reserved = set()
    held = {}
    realized = 0.0
    closed = skipped = unfilled = 0
    for _, phase, key, fill in events:
        if phase == decision:
            if cash < ticket - 4 * ulp(ticket):
                skipped += 1
            else:
                reserved.add(key)
                cash -= ticket
        elif phase == entry and key in reserved:
            reserved.remove(key)
            cash += ticket
            if fill is None:
                unfilled += 1
                continue
            cost = fill["qty"] * fill["entry_price"] + fill["entry_fee"]
            if cost > ticket + max(1e-8, ticket * 1e-12):
                raise ValueError("A saved entry costs more than its reserved order budget")
            cash -= cost
            held[key] = fill
        elif phase == exit_fill and key in held:
            del held[key]
            cash += fill["qty"] * fill["exit_price"] - (fill["fees"] - fill["entry_fee"])
            realized += fill["pnl"]
            closed += 1
    open_value = sum(p["qty"] * p["current"] for p in held.values())
    net = cash + open_value - request.initial_capital
    return {"initial_capital": request.initial_capital, "ending_cash": cash, "open_value": open_value,
            "ending_equity": cash + open_value, "net_pnl": net, "return_pct": 100 * net / request.initial_capital,
            "realized_pnl": realized, "unrealized_pnl": net - realized, "closed": closed, "open": len(held),
            "skipped_cash": skipped, "unfilled": unfilled}
