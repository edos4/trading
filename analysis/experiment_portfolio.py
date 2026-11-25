"""Allocate shared cash to the long entry opportunities in a frozen experiment."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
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

    ticket = Decimal(str(request.position_notional))
    # Fills originate in floating-point replay. Allow its rounding at the budget boundary.
    tolerance = Decimal(str(4 * ulp(request.position_notional)))
    capital = Decimal(str(request.initial_capital))
    cash = capital
    reserved = set()
    held = {}
    realized = Decimal(0)
    closed = skipped = unfilled = 0
    for _, phase, key, fill in events:
        if phase == decision:
            if cash < ticket - tolerance:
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
            cost = fill["qty"] * Decimal(str(fill["entry_price"])) + Decimal(str(fill["entry_fee"]))
            if cost > ticket + tolerance:
                raise ValueError("A saved entry costs more than its reserved order budget")
            cash -= cost
            held[key] = (fill, cost)
        elif phase == exit_fill and key in held:
            _, cost = held.pop(key)
            exit_fee = Decimal(str(fill["fees"])) - Decimal(str(fill["entry_fee"]))
            proceeds = fill["qty"] * Decimal(str(fill["exit_price"])) - exit_fee
            cash += proceeds
            realized += proceeds - cost
            closed += 1
    open_value = sum(p["qty"] * Decimal(str(p["current"])) for p, _ in held.values())
    unrealized = open_value - sum(cost for _, cost in held.values())
    net = realized + unrealized
    return {"initial_capital": request.initial_capital, "ending_cash": float(cash), "open_value": float(open_value),
            "ending_equity": float(cash + open_value), "net_pnl": float(net), "return_pct": float(100 * net / capital),
            "realized_pnl": float(realized), "unrealized_pnl": float(unrealized), "closed": closed, "open": len(held),
            "skipped_cash": skipped, "unfilled": unfilled}
