"""Causal per-symbol experiment replay; never touches a Paper account.

EMA comparison accounts are independent fixed-notional research. The SPY
example is a separate finite-cash account. Research books turn a directional
observation into one fixed-notional position and exit after the declared
hold. PH stays long-only.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Callable

import numpy as np
import pandas as pd

from core.experiments.adapters import Variant, variants
from core.experiments.contracts import BatchRequest
from core.experiments.history import evaluable_session, is_session, shift_session
from core.experiments.revision_replay import revision_variants
from core.experiments.strategy_validation import SPY_POLICY
from core.pattern_edit_worker import Cancelled as WorkerCancelled
from core.market import get_market, pse_execution_price, round_qty_to_lot


def liquidation_estimate(request: BatchRequest, *, action: str, qty: float, current: float,
                        unrealized: float, mark: date) -> float | None:
    """Estimated P&L of closing an open mark at the adverse slipped price."""
    short = action == "SELL"
    signed = -qty if short else qty
    slip = request.slippage_pct
    price = current * (1 + slip if short else 1 - slip)
    if request.market == "ph":
        price = pse_execution_price(price, buy=short)
        if price is None:
            return None
    fee = price * qty * fee_rate(request, mark, buy=short)
    return unrealized + signed * (price - current) - fee


def fee_rate(request: BatchRequest, day: date, *, buy: bool) -> float:
    if request.txn_cost_pct is not None:
        return request.txn_cost_pct
    if request.market != "ph":
        return get_market(request.market).txn_cost_pct
    # PSE illustrative broker + VAT, SRC, exchange + VAT, and clearing.
    base = 0.003006
    if buy:
        return base
    tax = 0.001 if day >= date(2025, 7, 1) else 0.006 if day >= date(2018, 1, 1) else 0.005
    return base + tax


class Cancelled(RuntimeError):
    pass


@dataclass
class DailyTape:
    dates: list[date]
    indices: dict[date, int]
    calendar: dict[date, int]
    volume: np.ndarray
    trailing_shares: np.ndarray
    trailing_value: np.ndarray

    @classmethod
    def prepare(cls, df: pd.DataFrame, market: str) -> DailyTape:
        dates = [date.fromisoformat(str(day)) for day in df.date]
        calendar = {}
        serial = 0
        if dates:
            day = dates[0]
            while day <= dates[-1]:
                serial += is_session(market, day)
                calendar[day] = serial
                day += timedelta(days=1)
        shares = df.volume.rolling(20, min_periods=1).mean().shift(1).fillna(0)
        traded = (df.volume * df.close).rolling(20, min_periods=1).mean().shift(1).fillna(0)
        return cls(dates, {d:i for i,d in enumerate(dates)}, calendar, df.volume.to_numpy(dtype=float),
                   shares.to_numpy(), traded.to_numpy())


def _output(symbol: str, length: int) -> dict:
    return {"symbol": symbol, "signals": [], "trades": [], "positions": [], "outcomes": [], "logs": [],
            "equity": {}, "exposure": {}, "variants": {}, "coverage": {"bars": length}}


def replay_panels(symbol: str, df: pd.DataFrame, request: BatchRequest,
                  panels: list[Variant], *, cancel: Callable[[], bool], closed_through: date | None = None,
                  intraday: bool = False, stop_loss_pct: float | None = None) -> dict:
    """Replay caller-supplied decisions on completed daily or intraday bars."""
    effective = evaluable_session(request.market, request.end_date, closed_through=closed_through or request.end_date)
    df = df.loc[df.date <= effective.isoformat()].reset_index(drop=True)
    output = _output(symbol, len(df))
    tape = DailyTape.prepare(df, request.market)
    start = request.start_date.isoformat()
    in_range = df.date >= start
    output["coverage"]["in_range_bars"] = int(in_range.sum())
    for panel in panels:
        if cancel():
            raise Cancelled()
        if not in_range.iloc[panel.warmup:].any():
            output["variants"][panel.name] = {"status": "insufficient-history", "required_bars": panel.warmup + 1}
            continue
        _variant(symbol, df, request, panel, output, cancel, tape, effective,
                 intraday=intraday, stop_loss_pct=stop_loss_pct)
    return output


def replay(number: int, symbol: str, df: pd.DataFrame, request: BatchRequest,
           *, cancel: Callable[[], bool] = lambda: False, tape: DailyTape | None = None,
           specification: dict | None = None, revision: dict | None = None,
           effective_session: date | None = None) -> dict:
    if request.holdout_start:
        # Independent flat starts. Training decisions, exits and outcome labels all
        # see only the prefix. Holdout indicators may warm on the earlier history.
        training = request.model_copy(update={"end_date":request.holdout_start-timedelta(days=1), "holdout_start":None})
        test = request.model_copy(update={"start_date":request.holdout_start, "holdout_start":None})
        result = replay(number, symbol, df, training, cancel=cancel, specification=specification,
                        revision=revision, effective_session=effective_session)
        result["holdout"] = replay(number, symbol, df, test, cancel=cancel, tape=tape, specification=specification,
                                   revision=revision, effective_session=effective_session)
        return result
    final_session = evaluable_session(request.market, request.end_date, closed_through=effective_session)
    df = df.loc[df.date <= final_session.isoformat()].reset_index(drop=True)
    output = _output(symbol, len(df))
    if df.empty:
        output["coverage"]["reason"] = "No history"
        output["logs"].append({"symbol":symbol,"date":request.start_date.isoformat(),
                               "status":"unavailable","reason":"No daily history"})
        return output
    first, end = request.start_date.isoformat(), request.end_date.isoformat()
    dates = list(df.date)
    in_range = [i for i, day in enumerate(dates) if first <= day <= end]
    output["coverage"]["in_range_bars"] = len(in_range)
    if not in_range:
        output["coverage"]["reason"] = "No bars inside the selected dates"
        output["logs"].append({"symbol":symbol,"date":first,"status":"outside-date-range",
                               "reason":"No completed bars inside the selected dates"})
        return output
    spy_control = revision["policy_id"] == SPY_POLICY if revision is not None else number == 40
    if spy_control and symbol != "SPY":
        output["coverage"]["reason"] = "Source universe is SPY only"
        return output
    # The history adapter already trims to end_date; keep replay safe for
    # direct callers and future bar-loader implementations as well.
    df = df.iloc[:in_range[-1] + 1].copy()
    if tape is None or len(tape.dates) != len(df):
        tape = DailyTape.prepare(df, request.market)
    if revision is not None:
        try:
            panels = revision_variants(revision, df, cancel)
        except WorkerCancelled as exc:
            raise Cancelled() from exc
    elif specification is not None:
        from core.experiments.rules import variants as generated_variants
        panels = generated_variants(specification, df)
    else:
        panels = variants(number, df)
    common_warmup = max(v.warmup for v in panels)
    for panel in panels:
        variant = replace(panel, warmup=common_warmup)
        if cancel():
            raise Cancelled()
        if len(df) <= variant.warmup or in_range[-1] < variant.warmup:
            output["variants"][variant.name] = {"status": "insufficient-history", "required_bars": variant.warmup + 1}
            output["logs"].append({"symbol":symbol,"variant":variant.name,"date":first,
                                   "status":"not-ready","reason":f"Requires {variant.warmup + 1} completed bars including warm-up; available {len(df)}"})
            continue
        _variant(symbol, df, request, variant, output, cancel, tape, final_session)
        if variant.policy.get("research_execution") or spy_control:
            benchmark = output.setdefault("control", _output(symbol, len(df)))
            entries = np.zeros(len(df), dtype=int)
            if spy_control:
                first_traded = next((i for i in in_range if i >= common_warmup and tape.volume[i] > 0), None)
                if first_traded is not None:
                    entries[first_traded] = 1
                policy = {"cash_account": True, "control": True}
            else:
                # One predeclared timing control. Move the same signed triggers five
                # exchange sessions later without introducing pre-window signals.
                for i in np.flatnonzero(variant.entry):
                    if i < max(common_warmup,in_range[0]) or tape.volume[i] <= 0:
                        continue
                    j = tape.indices.get(shift_session(request.market, tape.dates[i], 5))
                    if j is not None:
                        entries[j] = variant.entry[i]
                policy = {**variant.policy, "control": True}
            comparator = replace(variant, entry=entries, exit=np.zeros(len(df),dtype=bool),
                                 evidence=lambda i: {}, policy=policy)
            _variant(symbol, df, request, comparator, benchmark, cancel, tape, final_session)
    return output


def _variant(symbol: str, df: pd.DataFrame, request: BatchRequest, variant: Variant,
             output: dict, cancel: Callable[[], bool], tape: DailyTape, final_session: date, *,
             intraday: bool = False, stop_loss_pct: float | None = None) -> None:
    slip, notional = request.slippage_pct, request.position_notional
    two_legs = bool(variant.policy.get("two_short_legs"))
    if two_legs:
        notional /= 2
    short_bracket = bool(variant.policy.get("short_bracket"))
    setup_exits = bool(variant.policy.get("setup_exits"))
    atr_sized = bool(variant.policy.get("finite_account"))
    finite = atr_sized or bool(variant.policy.get("cash_account"))
    position, pending = None, None
    pending_qty = 0
    realized = 0.0
    days = {}
    exposure = {}
    stats = {"status": "completed", "kind": variant.kind, "signal_count": 0,
             "trade_count": 0, "wins": 0, "gross_profit": 0.0, "gross_loss": 0.0,
             "fees": 0.0, "turnover": 0.0, "realized_pnl": 0.0, "unrealized_pnl": 0.0,
             "execution_shortfall": 0.0, "stale_exposure": 0.0, "long_pnl": 0.0, "short_pnl": 0.0, "borrow_fees": 0.0, "r_total": 0.0, "r_count": 0,
             "loss_r_0_to_1": 0, "loss_r_1_to_2": 0, "loss_r_over_2": 0,
             "account_model": "finite-cash" if finite else "independent-fixed-notional"}

    # Forecast capacity from previously completed bars only.
    volume, trailing_shares, trailing_value = tape.volume, tape.trailing_shares, tape.trailing_value
    executed = {}
    market = request.market
    dates, calendar = tape.dates, tape.calendar
    hold = int(variant.policy.get("hold_bars") or 0)
    opened = df["opened_at"].to_numpy() if "opened_at" in df else None
    available = df["available_at"].to_numpy() if "available_at" in df else None
    timed = opened is not None and available is not None
    closed = df["closed_at"].to_numpy() if timed and "closed_at" in df else None
    prior_counts = np.searchsorted(available, opened, side="right") if intraday else None
    limit_entries = intraday and variant.policy.get("limit_entries", False)

    def capacity(index: int) -> int:
        prior = prior_counts[index] if intraday else index
        if prior == 0:
            return 0
        prior_close = float(df.close.iloc[prior - 1])
        known = min(trailing_shares[prior], trailing_value[prior] / prior_close)
        return max(0, math.floor(known * request.participation) - executed.get(index, 0))

    def supported(index: int, qty: int) -> bool:
        # Ex-post impossibility check only. Never tune the quantity to today's volume.
        return qty > 0 and qty + executed.get(index, 0) <= volume[index]

    first_signal = len(output["signals"])
    first_log = len(output["logs"])

    def event(index: int, status: str, direction: int = 1, *, known_at: int | None = None, **extra) -> dict:
        row = {"symbol": symbol, "variant": variant.name, "date": str(df.date.iloc[index]),
               "action": "BUY" if direction > 0 else "SELL", "status": status, **extra}
        if intraday:
            if known_at is None:
                known_at = int(opened[index] if status in {"filled", "rejected", "expired"} else available[index])
            row.update(time=int(opened[index]),
                       first_known_at=known_at, timestamp=known_at)
        return row

    def decision_quantity(i: int, direction: int, *, limit_price: float | None = None) -> int:
        estimate = limit_price if limit_price is not None else float(df.close.iloc[i]) * (1 + slip * direction)
        budget = request.initial_capital + realized if finite else notional
        buy = direction > 0
        if market == "ph":
            estimate = pse_execution_price(estimate, buy=buy)
            if estimate is None:
                return 0
        cost = fee_rate(request, dates[i] if intraday else shift_session(market, dates[i], 1), buy=buy)
        shares = max(0, math.floor(budget / (estimate * (1 + cost))))
        if atr_sized:
            distance = variant.policy["trail_atr"] * float(variant.policy["atr"][i])
            if not math.isfinite(distance) or distance <= 0:
                return 0
            shares = min(shares, math.floor(budget * variant.policy["risk_fraction"] / distance))
        return shares

    def fill_entry(i: int, signal_index: int, direction: int, o: float, *,
                   limit_order: dict | None = None, at_open: bool = True) -> None:
        nonlocal position
        day = str(dates[i])
        signal_ref = {"signal_time": int(available[signal_index])} if intraday else {}
        signal_date = str(df.date.iloc[signal_index])
        short = direction < 0
        price = o * (1 - slip) if short else o * (1 + slip)
        if limit_order:
            signal_date = limit_order["order_session"]
            signal_ref = {"signal_time": limit_order["armed_at"],
                          "known_at": int(opened[i] if at_open else available[i]),
                          "entry_bar_time": int(opened[i])}
            limit_price = limit_order["limit_price"]
            price = max(price, limit_price) if short else min(price, limit_price)
        if market == "ph":
            price = pse_execution_price(price, buy=not short)
            if price is None:
                output["logs"].append(event(i, "rejected", direction, reason="No valid execution tick", **signal_ref))
                return
            if limit_order and (price - limit_price) * direction > 0:
                output["logs"].append(event(i, "rejected", direction, reason="No valid tick at the limit", **signal_ref))
                return
        cost = fee_rate(request, dates[i], buy=not short)
        budget = request.initial_capital + realized if finite else notional
        qty = min(pending_qty, math.floor(budget / (price * (1 + cost))))
        planned_risk, stop, target = 0.0, None, None
        if setup_exits:
            setup = variant.evidence(signal_index)
            stop, target = setup.get("stop_loss"), setup.get("take_profit")
            multiple = setup.get("target_r")
            if multiple is not None and type(stop) in {float, int} and type(multiple) in {float, int}:
                target = price + multiple * (price - stop)
            levels = ((stop, -direction), (target, direction), (setup.get("entry_price_boundary"), direction))
            if any(level is not None and (type(level) not in {int, float} or not math.isfinite(level)
                   or level <= 0 or (level-price)*side <= 0 or (level-o)*side <= 0)
                   for level, side in levels):
                output["logs"].append(event(i, "rejected", direction, reason="Open outside setup levels", **signal_ref))
                return
        if short_bracket:
            setup = variant.evidence(signal_index)
            stop, target = setup.get("stop_loss"), setup.get("take_profit")
            if not (short and market == "us"
                    and type(target) in {int, float} and type(stop) in {int, float}
                    and math.isfinite(stop) and 0 < target < min(o, price)
                    and max(o, price) < stop and price - target >= stop - price):
                output["logs"].append(event(i, "rejected", direction, reason="Open outside the planned short or below 1R"))
                return
        if short and finite:
            output["logs"].append(event(i, "rejected", direction, reason="Short risk model is not defined"))
            return
        if atr_sized:
            atr = float(variant.policy["atr"][signal_index])
            distance = variant.policy["trail_atr"] * atr
            capital = request.initial_capital + realized
            if not math.isfinite(distance) or distance <= 0 or capital <= 0:
                output["logs"].append(event(i, "rejected", reason="No valid risk budget/ATR"))
                return
            stop, planned_risk = price - distance, qty * distance
            if stop <= 0:
                output["logs"].append(event(i, "rejected", reason="ATR invalidation is not a positive market price"))
                return
        fixed_stop_applied = False
        if stop_loss_pct is not None:
            fixed_stop = price * (1 - direction * stop_loss_pct)
            if stop is None or (fixed_stop - stop) * direction > 0:
                stop = fixed_stop
                fixed_stop_applied = True
        requested_qty = pending_qty
        qty = min(qty, capacity(i))
        if request.market == "ph":
            qty = round_qty_to_lot(qty, price, as_of=dates[i])
        if not supported(i, qty):
            qty = 0
        if qty < 1:
            output["logs"].append(event(i, "rejected", direction, reason="Insufficient liquidity or permitted lot",
                                        requested_qty=requested_qty, filled_qty=0, reference_price=o, **signal_ref))
        else:
            executed[i] = executed.get(i, 0) + qty
            if atr_sized:
                planned_risk = qty * distance
            if (stop_loss_pct is not None or setup_exits or short_bracket) and stop is not None:
                planned_risk = qty * abs(price - stop)
            fee = price * qty * cost
            position = {"symbol": symbol, "variant": variant.name,
                        "action": "SELL" if short else "BUY",
                        "signal_date": signal_date, "entry_date": day,
                        "scheduled_exit": shift_session(market, dates[i], hold).isoformat() if hold else None,
                        "entry_index": i, "entry_price": price, "qty": qty,
                        "entry_requested_qty": requested_qty, "entry_filled_qty": qty,
                        "entry_reference_price": o, "entry_shortfall": abs(price-o)*qty,
                        "entry_fee": fee, "entry_fee_rate": cost, "stop_loss": stop, "take_profit": target,
                        "planned_risk": planned_risk, "high_close": price}
            if intraday:
                position.update(signal_time=signal_ref["signal_time"], entry_time=int(opened[i] if at_open else closed[i]),
                                evidence=variant.evidence(signal_index))
                if limit_order:
                    position["entry_bar_time"] = signal_ref["entry_bar_time"]
            if setup_exits or short_bracket:
                position["evidence"] = setup
            if fixed_stop_applied:
                position["stop_loss_reason"] = "stop-loss"
            if two_legs:
                position["legs"] = [{"signal_date": position["signal_date"], "date": day,
                                     "index": i, "price": price, "qty": qty, "fee": fee}]
            if atr_sized:
                position.update(initial_stop=stop, initial_risk=planned_risk, trail_history=[])
            stats["execution_shortfall"] += abs(o-price)*qty
            stats["fees"] += fee
            stats["turnover"] += price * qty
            output["logs"].append(event(i, "filled", direction, entry_price=price, qty=qty,
                                         signal_date=signal_date, **(signal_ref if limit_order else {})))

    def borrow_charge(as_of: date) -> float:
        if position["action"] != "SELL":
            return 0.0
        if two_legs:
            return sum(leg["qty"] * leg["price"] * request.borrow_rate *
                       (as_of - dates[leg["index"]]).days / 365 for leg in position["legs"])
        elapsed = (as_of - dates[position["entry_index"]]).days
        return position["qty"] * position["entry_price"] * request.borrow_rate * elapsed / 365

    def close(index: int, raw_price: float, reason: str, *, at_close: bool = False) -> bool:
        nonlocal position, realized
        short = position["action"] == "SELL"
        direction = 1 if short else -1
        qty = position["qty"]
        price = raw_price * (1 + slip) if short else raw_price * (1 - slip)
        if market == "ph":
            price = pse_execution_price(price, buy=short)
            if price is None or round_qty_to_lot(qty, price, as_of=dates[index]) != qty:
                output["logs"].append(event(index, "unfilled", direction, reason="No regular-lot exit at this tick",
                                            requested_qty=qty, filled_qty=0, reference_price=raw_price))
                return False
        if qty > capacity(index) or not supported(index, qty):
            output["logs"].append(event(index, "unfilled", direction, reason="Insufficient exit liquidity",
                                        requested_qty=qty, filled_qty=0, reference_price=raw_price))
            return False
        executed[index] = executed.get(index, 0) + qty
        cost = fee_rate(request, dates[index], buy=short)
        fees = price * position["qty"] * cost
        change = (position["entry_price"] - price) if short else (price - position["entry_price"])
        borrow = borrow_charge(dates[index])
        net = change * position["qty"] - position["entry_fee"] - fees - borrow
        stats["borrow_fees"] += borrow
        stats["short_pnl" if short else "long_pnl"] += net
        realized += net
        stats["trade_count"] += 1
        stats["wins"] += int(net > 0)
        stats["gross_profit"] += max(net, 0)
        stats["gross_loss"] += max(-net, 0)
        stats["execution_shortfall"] += abs(raw_price-price)*qty
        stats["fees"] += fees
        stats["turnover"] += price * position["qty"]
        if position.get("planned_risk",0) > 0:
            realized_r = net / position["planned_risk"]
            if realized_r < 0:
                bucket = "loss_r_over_2" if realized_r < -2 else "loss_r_1_to_2" if realized_r < -1 else "loss_r_0_to_1"
                stats[bucket] += 1
            stats["r_total"] += realized_r
            stats["r_count"] += 1
        trade = {
            **event(index, "closed"), **position, "exit_date": str(df.date.iloc[index]),
            "exit_price": price, "exit_fee_rate": cost, "exit_reason": reason, "exit_reference_price": raw_price,
            "exit_requested_qty": qty, "exit_filled_qty": qty, "exit_shortfall": abs(price-raw_price)*qty, "fees": position["entry_fee"] + fees,
            "borrow_fee": borrow, "pnl": net, "pnl_pct": 100 * net / (position["entry_price"] * position["qty"]),
            "bars": index - position["entry_index"],
            "elapsed_sessions": calendar[dates[index]] - calendar[dates[position["entry_index"]]],
            "r": net / position["planned_risk"] if position.get("planned_risk", 0) > 0 else None,
        }
        if closed is not None:
            exit_time = int(closed[index] if at_close else opened[index])
            trade["exit_time"] = exit_time
            if intraday:
                trade.update(timestamp=exit_time, first_known_at=int(available[index]) if at_close else exit_time)
        output["trades"].append(trade)
        position = None
        return True

    def check_bracket(i: int, o: float, *, intrabar_entry: bool = False) -> None:
        nonlocal pending
        if (volume[i] > 0 and position is not None and pending is None
                and (short_bracket or setup_exits or stop_loss_pct is not None)):
            stop, target = position["stop_loss"], position["take_profit"]
            side = 1 if position["action"] == "BUY" else -1
            stop_name = position.get("stop_loss_reason", "resistance-stop" if short_bracket else "setup-stop")
            target_name = "support-target" if short_bracket else "setup-target"
            adverse = df.low.iloc[i] if side > 0 else df.high.iloc[i]
            favorable = df.high.iloc[i] if side > 0 else df.low.iloc[i]
            reason = None
            at_open = True
            if not intrabar_entry and stop is not None and (o-stop)*side <= 0:
                fill, reason = o, stop_name
            elif not intrabar_entry and target is not None and (o-target)*side >= 0:
                fill, reason = o, target_name
            elif stop is not None and (adverse-stop)*side <= 0:
                fill, reason = stop, stop_name
                at_open = False
            elif not intrabar_entry and target is not None and (favorable-target)*side >= 0:
                fill, reason = target, target_name
                at_open = False
            if reason:
                position["exit_trigger"] = {"date": str(dates[i]), "reason": reason, "reference_price": fill}
                output["signals"].append(event(i, "exit-queued", -side, reason=reason,
                                               evidence=position["exit_trigger"]))
                if timed:
                    trigger_time = int(opened[i] if at_open else available[i])
                    position["exit_trigger"]["first_known_at"] = trigger_time
                    output["signals"][-1].update(first_known_at=trigger_time, timestamp=trigger_time)
                if not close(i, fill, reason, at_close=not at_open):
                    pending = ("exit", i, reason)

    def open_pnl(mark_price: float, as_of: date) -> float:
        if position is None:
            return 0.0
        change = (position["entry_price"] - mark_price) if position["action"] == "SELL" else (mark_price - position["entry_price"])
        return change * position["qty"] - position["entry_fee"] - borrow_charge(as_of)

    mark_index = None

    def accrue_missing_sessions(previous: date, through: date) -> None:
        # A missing print freezes the mark while the outstanding loan still accrues.
        if position is None or position["action"] != "SELL" or through <= previous:
            return
        mark = float(df.close.iloc[mark_index])
        day = previous + timedelta(days=1)
        while day <= through:
            if is_session(market, day):
                days[day.isoformat()] = realized + open_pnl(mark, day)
            day += timedelta(days=1)

    long_only = get_market(request.market).long_only
    start, end = request.start_date.isoformat(), final_session.isoformat()
    for i in range(variant.warmup, len(df)):
        if i % 128 == 0 and cancel():
            raise Cancelled()
        day = str(df.date.iloc[i])
        if day < start or day > end:
            continue
        if i and (dates[i] - dates[i - 1]).days > 1:
            accrue_missing_sessions(dates[i - 1], dates[i] - timedelta(days=1))
        o, c = float(df.open.iloc[i]), float(df.close.iloc[i])
        if position and hold and pending is None and dates[i] >= date.fromisoformat(position["scheduled_exit"]):
            pending = ("exit", position["entry_index"], f"hold-{hold}")
        if pending is not None and (available is None or opened[i] >= available[pending[1]]):
            action, signal_index, detail = pending
            pending = None
            if action == "add" and position is not None:
                price = o * (1 - slip)
                cost = fee_rate(request, dates[i], buy=False)
                qty = min(pending_qty, math.floor(notional / (price * (1 + cost))), capacity(i))
                if dates[i] != shift_session(market, dates[signal_index], 1):
                    output["logs"].append(event(i, "addition-expired", -1, reason="Missing next exchange session"))
                elif o >= position["stop_loss"] or not supported(i, qty):
                    output["logs"].append(event(i, "addition-rejected", -1, reason="Addition outside stop or liquidity limit"))
                else:
                    fee = price * qty * cost
                    position["legs"].append({"signal_date": str(df.date.iloc[signal_index]), "date": day,
                                             "index": i, "price": price, "qty": qty, "fee": fee})
                    old_qty = position["qty"]
                    position["qty"] += qty
                    position["entry_price"] = (old_qty * position["entry_price"] + qty * price) / position["qty"]
                    position["entry_reference_price"] = (old_qty * position["entry_reference_price"] + qty * o) / position["qty"]
                    position["entry_fee"] += fee
                    position["entry_fee_rate"] = position["entry_fee"] / (position["qty"] * position["entry_price"])
                    position["entry_requested_qty"] += pending_qty
                    position["entry_filled_qty"] += qty
                    position["entry_shortfall"] += abs(price-o)*qty
                    position["planned_risk"] += qty * (position["stop_loss"] - price)
                    stats["turnover"] += price * qty
                    stats["fees"] += fee
                    stats["execution_shortfall"] += abs(price-o)*qty
                    executed[i] = executed.get(i, 0) + qty
                    output["logs"].append(event(i, "addition-filled", -1, qty=qty, entry_price=price))
            elif action == "entry" and variant.policy.get("entry_same_session") and dates[i] != dates[signal_index]:
                output["logs"].append(event(i, "expired", int(detail), reason="Entry setup expired at session end",
                                            signal_date=str(dates[signal_index]),
                                            signal_time=int(available[signal_index])))
            elif (action == "entry" and not (intraday and dates[i] == dates[signal_index])
                  and dates[i] != shift_session(market, dates[signal_index], 1)):
                output["logs"].append(event(i, "expired", int(detail), reason="Missing next exchange session",
                                            signal_date=str(dates[signal_index]),
                                            **({"signal_time": int(available[signal_index])} if intraday else {})))
            elif action == "exit" and position is not None:
                if not close(i, o, detail):
                    pending = ("exit", signal_index, detail)
            elif action == "entry" and position is None:
                fill_entry(i, signal_index, int(detail), o)
        limit_position_held = limit_entries and position is not None
        check_bracket(i, o)
        entry_side = int(variant.entry[i])
        if entry_side and volume[i] <= 0:
            output["signals"].append(event(i, "ineligible", entry_side,
                                           reason="No reported signal-bar trades" if intraday else "No reported signal-day trades",
                                           evidence=variant.evidence(i)))
            entry_side = 0
        exit_signal = volume[i] > 0 and bool(variant.exit[i])
        exit_reason = "signal-next-open"
        if not intraday and position is not None and hold and shift_session(market, dates[i], 1) >= date.fromisoformat(position["scheduled_exit"]):
            if not exit_signal:
                exit_reason = f"hold-{hold}"
            exit_signal = True
        if volume[i] > 0 and position is not None and atr_sized and position["action"] == "BUY":
            stop = position["stop_loss"]
            trail_breach = c <= stop
            if exit_signal or trail_breach:
                exit_reason = "prior-low-and-trail" if exit_signal and trail_breach else "prior-low" if exit_signal else "atr-trail"
            exit_signal = exit_signal or trail_breach
            position["trail_history"].append({"date": day, "active_stop": stop})
            position["high_close"] = max(position["high_close"], c)
            atr = float(variant.policy["atr"][i])
            if math.isfinite(atr):
                position["stop_loss"] = max(stop, position["high_close"] - variant.policy["trail_atr"] * atr)
        can_add = (two_legs and position is not None and entry_side == -1 and len(position["legs"]) == 1
                   and not exit_signal and pending is None)
        if can_add:
            pending_qty = decision_quantity(i, -1)
            pending = ("add", i, -1)
            output["signals"].append(event(i, "addition-queued", -1, requested_qty=pending_qty,
                                           evidence=variant.evidence(i)))
        elif entry_side and (position is not None or limit_position_held):
            output["signals"].append(event(i, "suppressed", int(variant.entry[i]), reason="Position held",
                                           evidence=variant.evidence(i)))
        if position is not None and exit_signal and pending is None:
            if atr_sized:
                position["exit_trigger"] = {"date": day, "close": c, "active_stop": stop,
                                            "reason": exit_reason, **variant.evidence(i)}
            elif variant.policy.get("record_exit_trigger"):
                position["exit_trigger"] = {"date": day, "reason": exit_reason, **variant.evidence(i)}
                if intraday:
                    position["exit_trigger"]["first_known_at"] = int(available[i])
            pending = ("exit", i, exit_reason)
            closing = -1 if position["action"] == "BUY" else 1
            output["signals"].append(event(i, "exit-queued", closing,
                                           reason=exit_reason, evidence=position.get("exit_trigger") or variant.evidence(i)))
        elif position is None and entry_side and pending is None and not limit_position_held:
            direction = entry_side
            stats["signal_count"] += 1
            evidence = variant.evidence(i)
            if direction < 0 and (long_only or request.short_policy == "exclude"):
                reason = "PH book is long-only" if long_only else "Borrow inventory unavailable"
                output["signals"].append(event(i, "ineligible", direction, reason=reason, evidence=evidence))
                output["logs"].append(event(i, "ineligible", direction, reason=reason))
            else:
                if limit_entries:
                    limit_price = evidence["limit_price"]
                    marketable = (o - limit_price) * direction <= 0
                    known_at = int(opened[i] if marketable else available[i])
                    pending_qty = decision_quantity(i, direction, limit_price=limit_price)
                    output["signals"].append(event(i, "entry-queued", direction, evidence=evidence, known_at=known_at,
                                                   signal_time=evidence["armed_at"], entry_bar_time=int(opened[i]),
                                                   requested_qty=pending_qty, decision_price=limit_price))
                    fill_entry(i, i, direction, o if marketable else limit_price,
                               limit_order=evidence, at_open=marketable)
                    check_bracket(i, o, intrabar_entry=not marketable)
                else:
                    pending_qty = decision_quantity(i, direction)
                    output["signals"].append(event(i, "entry-queued", direction, evidence=evidence,
                                                   requested_qty=pending_qty, decision_price=c))
                    pending = ("entry", i, direction)
        if volume[i] > 0:
            mark_index = i
        mark = float(df.close.iloc[mark_index]) if mark_index is not None else c
        days[day] = realized + open_pnl(mark, dates[i])
        gross = position["qty"] * mark if position else 0.0
        net = -gross if position and position["action"] == "SELL" else gross
        basis = position["qty"] * position["entry_price"] + position["entry_fee"] if position else 0.0
        exposure[day] = (gross, net, basis)
    if hold and not intraday and not variant.policy.get("control"):
        # Separate diagnostic. Forward prices are read only after order replay.
        indices = tape.indices
        for i in range(variant.warmup, len(df)):
            side = int(variant.entry[i])
            if not side or volume[i] <= 0 or str(dates[i]) < start or (side < 0 and (long_only or request.short_policy == "exclude")):
                continue
            if i % 128 == 0 and cancel():
                raise Cancelled()
            entry_day = shift_session(market, dates[i], 1)
            exit_day = shift_session(market, entry_day, hold)
            entry_i, exit_i = indices.get(entry_day), indices.get(exit_day)
            complete = entry_i is not None and exit_i is not None and volume[entry_i] > 0 and volume[exit_i] > 0
            outcome = event(i, "all-trigger-study", side, horizon=hold, complete=bool(complete),
                            entry_date=str(entry_day), outcome_date=str(exit_day), return_pct=None,
                            mae_pct=None, mfe_pct=None)
            if complete:
                entry = float(df.open.iloc[entry_i])
                exit_open = float(df.open.iloc[exit_i])
                outcome["return_pct"] = 100 * side * (exit_open / entry - 1)
                if exit_i - entry_i == hold and (volume[entry_i:exit_i] > 0).all():
                    extremes = [entry, exit_open, df.low.iloc[entry_i:exit_i].min(), df.high.iloc[entry_i:exit_i].max()]
                    excursions = [100 * side * (px / entry - 1) for px in extremes]
                    outcome.update(mae_pct=min(excursions), mfe_pct=max(excursions))
            output["outcomes"].append(outcome)
    last = len(df) - 1
    if position is not None and request.end_policy == "force-close" and dates[last] == final_session:
        if close(last, float(df.close.iloc[last]), "end-date-liquidation", at_close=True):
            days[str(df.date.iloc[last])] = realized
            exposure[str(df.date.iloc[last])] = (0.0, 0.0, 0.0)
    if position is not None:
        current = float(df.close.iloc[mark_index])
        mark_date = dates[mark_index]
        stale = mark_date < final_session
        if stale and request.end_policy == "force-close":
            output["logs"].append(event(last, "unfilled", reason="No executable final-session close"))
        accrue_missing_sessions(dates[last], final_session)
        unrealized = open_pnl(current, final_session)
        short = position["action"] == "SELL"
        signed_qty = -position["qty"] if short else position["qty"]
        estimate = None if stale else liquidation_estimate(
            request, action=position["action"], qty=position["qty"], current=current,
            unrealized=unrealized, mark=mark_date)
        elapsed = calendar[dates[last]] - calendar[dates[position["entry_index"]]]
        elapsed += sum(is_session(market, dates[last] + timedelta(days=d))
                       for d in range(1, (final_session - dates[last]).days + 1))
        output["positions"].append({**position, "signed_exposure": signed_qty * current,
                                     "liquidation_pnl_estimate": estimate, "date": str(final_session), "current": current,
                                     "mark_date": str(mark_date), "mark_age_days": (final_session-mark_date).days,
                                     "valuation": "stale; security status unresolved" if stale else "last traded close",
                                     "unrealized_pnl": unrealized,
                                     "unrealized_pct": 100 * unrealized / (position["entry_price"] * position["qty"]),
                                     "bars": last - position["entry_index"],
                                     "elapsed_sessions": elapsed,
                                     "value": current * position["qty"]})
        if intraday:
            output["positions"][-1]["mark_time"] = int(available[mark_index])
        stats["stale_exposure"] = current * position["qty"] if stale else 0.0
        stats["unrealized_pnl"] = unrealized
        stats["borrow_fees"] += borrow_charge(final_session)
        stats["short_pnl" if position["action"] == "SELL" else "long_pnl"] += unrealized
    if dates[last] < final_session:
        days[final_session.isoformat()] = realized + stats["unrealized_pnl"]
    if pending:
        output["logs"].append(event(last, "unfilled", reason="No later eligible bar before end date",
                                     pending=pending[0],
                                     **({"signal_time": int(available[pending[1]])}
                                        if intraday and pending[0] == "entry" else {})))
    stats["realized_pnl"] = realized
    output["equity"][variant.name] = days
    output["exposure"][variant.name] = exposure
    signals = Counter(row["status"] for row in output["signals"][first_signal:])
    logs = Counter(row["status"] for row in output["logs"][first_log:])
    end_unfilled = sum(row.get("pending") == "entry" for row in output["logs"][first_log:])
    queued = signals["entry-queued"]
    eligible = queued + signals["addition-queued"]
    stats["signal_count"] = eligible + signals["ineligible"] + signals["suppressed"]
    stats["funnel"] = {"raw": stats["signal_count"], "suppressed": signals["suppressed"],
                       "ineligible": signals["ineligible"], "eligible": eligible,
                       "queued": queued, "filled": logs["filled"], "rejected": logs["rejected"],
                       "expired": logs["expired"] + end_unfilled, "exit_signals": signals["exit-queued"],
                       "open": int(position is not None), "closed": stats["trade_count"]}
    stats["evaluated_symbols"] = 1
    if two_legs:
        stats["funnel"].update(additions_queued=signals["addition-queued"], additions_filled=logs["addition-filled"],
                               additions_rejected=logs["addition-rejected"], additions_expired=logs["addition-expired"]
                               + sum(row.get("pending") == "add" for row in output["logs"][first_log:]))
    stats["eligible_symbol_days"] = sum(1 for i in range(variant.warmup,len(dates))
                                        if str(dates[i]) >= start and volume[i] > 0)
    if intraday:
        stats["eligible_symbol_days"] = len({dates[i] for i in range(variant.warmup, len(dates))
                                             if start <= str(dates[i]) <= end and volume[i] > 0})
    output["variants"][variant.name] = stats
