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

ENTRY, EXIT, DECISION = range(3)


def cash_portfolios(store: ExperimentStore, batch_id: str, source_id: str, variants: Iterable[str], request: BatchRequest,
                    *, holdout: bool = False) -> dict[str, dict]:
    """One account per variant. Admission may use only cash at the signal close."""
    orders = {name: [] for name in variants}
    if not orders:
        return {}
    intraday_events = {name: [] for name in orders}
    with store.connect() as con:
        for row in con.execute("SELECT payload FROM results WHERE batch=? AND source=?", (batch_id, source_id)):
            result = unpacked(row["payload"])
            sample = result.get("holdout", {}) if holdout else result
            if sample.get("evidence", {}).get("execution_clock") == "intraday":
                _collect_intraday_events(sample, intraday_events)
                continue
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
    return {name: _allocate_events(intraday_events[name], request) if intraday_events[name]
            else _allocate(entries, request) for name, entries in orders.items()}


def _collect_intraday_events(sample: dict, events_by_variant: dict) -> None:
    fills = {(row["variant"], row.get("entry_bar_time", row["signal_time"])): row
             for row in chain(sample["trades"], sample["positions"])
             if row["variant"] in events_by_variant and row["action"] == "BUY"}
    failed_at = {(row["variant"], row.get("entry_bar_time", row["signal_time"])): row["timestamp"]
                 for row in sample["logs"] if "signal_time" in row and row["status"] in {"rejected", "expired", "unfilled"}}
    for signal in sample["signals"]:
        name = signal["variant"]
        if name not in events_by_variant or signal["status"] != "entry-queued" or signal["action"] != "BUY":
            continue
        known = signal["first_known_at"]
        order_time = signal.get("entry_bar_time", known)
        key = (signal["symbol"], order_time)
        events = events_by_variant[name]
        fill = fills.pop((name, order_time), None)
        # At equal timestamps, credit exits determined by the preceding bar,
        # reserve cash for close decisions, then execute orders at the open.
        events.append((known, 1, key, DECISION, None))
        if fill:
            events.append((max(known, fill["entry_time"]), 2, key, ENTRY, fill))
            if "exit_time" in fill:
                same_close = fill["time"] == fill.get("entry_bar_time") and fill["entry_time"] == fill["exit_time"]
                from_prior_bar = fill["time"] < fill["exit_time"] and not same_close
                events.append((fill["first_known_at"], 0 if from_prior_bar else 3, key, EXIT, fill))
        else:
            release = failed_at[(name, order_time)]
            events.append((release, 2, key, ENTRY, None))
    if fills:
        raise ValueError("The saved fills have incomplete entry decision records")


def _allocate(entries: list, request: BatchRequest) -> dict:
    # Within each session, execute reserved entries, credit actual exits, then
    # allocate at the close in symbol order. Unfilled orders compete for cash too.
    events = []
    for signal_day, symbol, fill in entries:
        key = (symbol, signal_day)
        events.append((signal_day, DECISION, key, DECISION, None))
        fill_day = (fill["entry_date"] if fill else
                    shift_session(request.market, date.fromisoformat(signal_day), 1).isoformat())
        events.append((fill_day, ENTRY, key, ENTRY, fill))
        if fill and fill.get("exit_date"):
            events.append((fill["exit_date"], EXIT, key, EXIT, fill))
    return _allocate_events(events, request)


def _allocate_events(events: list, request: BatchRequest, *,
                     marks: dict[int, dict[str, float]] | None = None) -> dict:
    events.sort(key=lambda event: event[:3])
    if marks is not None:
        mark_events = ((timestamp, 4, None, None, prices) for timestamp, prices in sorted(marks.items()))
        timeline = sorted(chain(events, mark_events), key=lambda event: event[:2])
    else:
        timeline = events

    ticket = Decimal(str(request.position_notional))
    # Fills originate in floating-point replay. Allow its rounding at the budget boundary.
    tolerance = Decimal(str(4 * ulp(request.position_notional)))
    capital = Decimal(str(request.initial_capital))
    cash = capital
    reserved = set()
    held = {}
    last_price = {}
    peak_equity = capital
    drawdown = Decimal(0)
    drawdown_pct = Decimal(0)
    realized = Decimal(0)
    closed = skipped = unfilled = 0
    for _, _, key, phase, fill in timeline:
        if phase is None:
            last_price.update(fill)
            equity = cash + ticket * len(reserved) + sum(
                row["qty"] * Decimal(str(last_price.get(row["symbol"], row["entry_price"])))
                for row, _ in held.values()
            )
            peak_equity = max(peak_equity, equity)
            drawdown = max(drawdown, peak_equity - equity)
            drawdown_pct = max(drawdown_pct, 100 * (peak_equity - equity) / peak_equity)
            continue
        if phase == DECISION:
            if cash < ticket - tolerance:
                skipped += 1
            else:
                reserved.add(key)
                cash -= ticket
        elif phase == ENTRY and key in reserved:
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
            if marks is not None:
                last_price[fill["symbol"]] = fill["entry_price"]
        elif phase == EXIT and key in held:
            _, cost = held.pop(key)
            exit_fee = Decimal(str(fill["fees"])) - Decimal(str(fill["entry_fee"]))
            proceeds = fill["qty"] * Decimal(str(fill["exit_price"])) - exit_fee
            cash += proceeds
            realized += proceeds - cost
            closed += 1
    open_value = sum(p["qty"] * Decimal(str(p["current"])) for p, _ in held.values())
    unrealized = open_value - sum(cost for _, cost in held.values())
    net = realized + unrealized
    if marks is not None:
        equity = cash + ticket * len(reserved) + open_value
        peak_equity = max(peak_equity, equity)
        drawdown = max(drawdown, peak_equity - equity)
        drawdown_pct = max(drawdown_pct, 100 * (peak_equity - equity) / peak_equity)
        ending_cash = cash + ticket * len(reserved)
    else:
        ending_cash = cash
    return {"initial_capital": request.initial_capital, "ending_cash": float(ending_cash), "open_value": float(open_value),
            "ending_equity": float(ending_cash + open_value), "net_pnl": float(net), "return_pct": float(100 * net / capital),
            "realized_pnl": float(realized), "unrealized_pnl": float(unrealized), "closed": closed, "open": len(held),
            "skipped_cash": skipped, "unfilled": unfilled,
            **({"max_drawdown_cash": float(drawdown), "max_drawdown_pct": float(drawdown_pct)} if marks is not None else {})}
