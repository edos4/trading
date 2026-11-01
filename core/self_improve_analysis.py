"""The campaign analyzer: docs/self-improve-11_1.md §6, steps 0–11.

One entry point — :func:`analyze` — turns an arm's export (+ its live-collected
signal stream + cached bars) into a machine ``report.json`` and a markdown
section. It **fails closed**: if the calibration gate (§6.0) cannot reconcile
the export to the cash, no finding is emitted, because a mismatched export
means the field map is wrong and every downstream number is fiction.

What this module refuses to do, by construction:

- quote win rate as if it were expectancy (metrics lead with mean R and its CI);
- print a per-pattern verdict on a small cell (n and MDE travel with every row,
  and p-values are Benjamini–Hochberg controlled across the tested family);
- claim an effect the sample cannot resolve (§6.11 attaches the MDE to the
  report and says "unresolved at this n" when the claimed effect is smaller).
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scipy import stats as _stats

from core.backtester import (
    BacktestTrade,
    _initial_stop,  # the engine's own stop definition; reimplementing it would drift
    trade_r_multiple,
    trade_risk_dollars,
)
from core.self_improve_bars import Bars, BarsProvider
from core.self_improve_sim import calibrate, simulate_rows

POWER = 0.80
MDE_Z = 0.84  # the plan's §6.11 constant: MDE = (t + 0.84) * sd / sqrt(n)
MIN_CELL = 30  # §6.10: no pattern promoted or dropped below this n
# The export rounds prices/qty to 4 dp, so a correctly mapped trade can still
# differ from its recomputed r by ~1e-4 on a $10 name. Flag only real drift.
R_DRIFT_TOLERANCE = 1e-3


class CalibrationFailure(RuntimeError):
    """Step 0 did not reconcile; the report must not produce findings."""


# ── reconstruction ──────────────────────────────────────────────────────────
def _dt(value: Any) -> datetime:
    text = str(value or "")
    if not text:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.fromisoformat(text[:10]).replace(tzinfo=timezone.utc)
        except ValueError:
            return datetime(1970, 1, 1, tzinfo=timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def trade_from_export(row: dict) -> BacktestTrade:
    """Rebuild the engine's trade object so r/risk use the engine's own math."""
    qty = _num(row.get("qty")) or 0.0
    pnl_dollars = _num(row.get("pnl")) or 0.0
    resolved = row.get("resolved_rules") or {}
    return BacktestTrade(
        symbol=str(row.get("symbol") or ""),
        timeframe=str(row.get("timeframe") or "1d"),
        pattern=str(row.get("pattern") or ""),
        action=str(row.get("action") or "BUY"),
        entry_date=_dt(row.get("sim_opened") or row.get("opened") or row.get("decision_date")),
        exit_date=_dt(row.get("sim_closed") or row.get("closed") or row.get("sim_opened")),
        entry_price=_num(row.get("entry")) or 0.0,
        exit_price=_num(row.get("exit")) or _num(row.get("entry")) or 0.0,
        pnl=(pnl_dollars / qty) if qty else 0.0,
        pnl_pct=_num(row.get("pnl_pct")) or 0.0,
        qty=qty,
        stop_loss=_num(row.get("stop")),
        stop_loss_pct_cap=_num(resolved.get("stop_loss_pct_cap")),
        take_profit=_num(row.get("target")),
        exit_reason=str(row.get("exit_reason") or ""),
        resolved_rules=resolved,
        requested_rules=row.get("requested_rules") or {},
        position_marks=list(row.get("daily_marks") or []),
    )


def initial_stop(trade: BacktestTrade) -> float | None:
    return _initial_stop(trade)


def _risk_per_share(trade: BacktestTrade) -> float | None:
    stop = initial_stop(trade)
    if stop is None or trade.entry_price <= 0:
        return None
    risk = abs(trade.entry_price - stop)
    return risk if risk > 0 else None


def _stop_pct(trade: BacktestTrade) -> float | None:
    risk = _risk_per_share(trade)
    if risk is None or trade.entry_price <= 0:
        return None
    return risk / trade.entry_price


def _fee_r(row: dict, trade: BacktestTrade) -> float | None:
    """Round-trip cost expressed in R — the per-trade hurdle (§6.0).

    ``entry_fee_paid`` is exported per trade, so the cost rate is recoverable
    from the export alone; the exit leg is the same rate on the exit notional.
    """
    risk = trade_risk_dollars(trade)
    entry_fee = _num(row.get("entry_fee_paid"))
    if not risk or entry_fee is None:
        return None
    notional = trade.entry_price * trade.qty
    if notional <= 0:
        return None
    txn_cost = entry_fee / notional
    fees = entry_fee + trade.exit_price * trade.qty * txn_cost
    return fees / risk


def _round_trip_fees(row: dict, trade: BacktestTrade) -> float:
    entry_fee = _num(row.get("entry_fee_paid"))
    if entry_fee is None:
        return 0.0
    notional = trade.entry_price * trade.qty
    if notional <= 0:
        return entry_fee
    return entry_fee + trade.exit_price * trade.qty * (entry_fee / notional)


# ── statistics ──────────────────────────────────────────────────────────────
def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _stdev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    return (sum((v - mean) ** 2 for v in values) / (len(values) - 1)) ** 0.5


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _ci95(values: list[float]) -> tuple[float | None, float | None]:
    n = len(values)
    if n < 2:
        return None, None
    mean = sum(values) / n
    sd = _stdev(values)
    if sd is None:
        return None, None
    t_crit = float(_stats.t.ppf(0.975, n - 1))
    half = t_crit * sd / math.sqrt(n)
    return mean - half, mean + half


def _p_value(values: list[float]) -> float | None:
    """Two-sided t-test of mean R against zero. None when n < 3."""
    n = len(values)
    if n < 3:
        return None
    mean = sum(values) / n
    sd = _stdev(values)
    if sd is None or sd == 0:
        return None
    t_stat = mean / (sd / math.sqrt(n))
    return float(2 * _stats.t.sf(abs(t_stat), n - 1))


def bh_qvalues(pvalues: list[float | None]) -> list[float | None]:
    """Benjamini–Hochberg q-values across one tested family."""
    indexed = [(p, i) for i, p in enumerate(pvalues) if p is not None]
    out: list[float | None] = [None] * len(pvalues)
    if not indexed:
        return out
    indexed.sort()
    m = len(indexed)
    running = 1.0
    for rank in range(m, 0, -1):
        p, i = indexed[rank - 1]
        running = min(running, p * m / rank)
        out[i] = min(1.0, running)
    return out


def mde(sd: float | None, n: int) -> float | None:
    if not sd or n < 2:
        return None
    return (float(_stats.t.ppf(0.975, n - 1)) + MDE_Z) * sd / math.sqrt(n)


def n_for_effect(effect: float, sd: float | None) -> int | None:
    """Trades needed for 80% power at two-sided alpha 0.05.

    Normal approximation, the same arithmetic the plan's F3 table uses
    (59/92/163/367 at sd 1.37R); the reported MDE itself stays t-based.
    """
    if not sd or effect <= 0:
        return None
    return int(math.ceil(((1.96 + MDE_Z) * sd / effect) ** 2))


def _r4(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return None if not math.isfinite(float(value)) else round(float(value), 4)
    return value


# ── §6.0 calibration gate ───────────────────────────────────────────────────
def calibration_gate(book: dict, *, tolerance_per_trade: float = 0.01) -> dict:
    """Σ(r × risk) − fees == Δcash, to the cent, before any finding is emitted."""
    initial = _num(book.get("initial_capital"))
    cash = _num(book.get("cash"))
    trades = [trade_from_export(row) for row in (book.get("closed_trades") or [])]
    if initial is None or cash is None:
        return {
            "passed": False,
            "reason": "export lacks initial_capital/cash — rebuild it with the current exporter",
            "trades": len(trades),
        }
    sum_r_risk = 0.0
    fees = 0.0
    unpriced: list[str] = []
    hurdles: list[float] = []
    stops: list[float] = []
    for row in book.get("closed_trades") or []:
        trade = trade_from_export(row)
        r = trade_r_multiple(trade, trade.exit_price)
        risk = trade_risk_dollars(trade)
        if r is None or risk is None:
            unpriced.append(trade.symbol)
            continue
        sum_r_risk += r * risk
        fees += _round_trip_fees(row, trade)
        hurdle = _fee_r(row, trade)
        if hurdle is not None:
            hurdles.append(hurdle)
        stop_pct = _stop_pct(trade)
        if stop_pct is not None:
            stops.append(stop_pct)

    reported = _num((book.get("metrics") or {}).get("fees"))
    delta_cash = cash - initial
    residual = sum_r_risk - fees - delta_cash
    residual_reported = None if reported is None else sum_r_risk - reported - delta_cash
    tolerance = tolerance_per_trade * max(1, len(trades)) + 0.01
    passed = abs(residual) <= tolerance
    return {
        "passed": bool(passed),
        "trades": len(trades),
        "unpriced_trades": unpriced,
        "sum_r_times_risk": _r4(sum_r_risk),
        "fees_derived": _r4(fees),
        "fees_reported": _r4(reported),
        "delta_cash": _r4(delta_cash),
        "residual": _r4(residual),
        "residual_against_reported_fees": _r4(residual_reported),
        "tolerance": _r4(tolerance),
        "hurdle_r_median": _r4(_median(hurdles)),
        "stop_pct_median": _r4(_median(stops)),
        "reason": "reconciled" if passed else (
            "Σ(r×risk) − fees does not equal Δcash: the export field map is wrong, "
            "so no downstream number is trustworthy"
        ),
    }


# ── §6.1 metrics ────────────────────────────────────────────────────────────
def step_metrics(book: dict) -> dict:
    rows = book.get("closed_trades") or []
    trades = [trade_from_export(row) for row in rows]
    rs: list[float] = []
    dollars: list[float] = []
    net_rs: list[float] = []
    drift: list[dict] = []
    for row, trade in zip(rows, trades):
        r = trade_r_multiple(trade, trade.exit_price)
        if r is None:
            continue
        rs.append(r)
        dollars.append((_num(row.get("pnl")) or 0.0))
        hurdle = _fee_r(row, trade)
        net_rs.append(r - (hurdle or 0.0))
        exported = _num(row.get("r"))
        if exported is not None and abs(exported - r) > R_DRIFT_TOLERANCE:
            drift.append({"symbol": trade.symbol, "export_r": exported, "recomputed_r": r})

    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gross_profit = sum(d for d in dollars if d > 0)
    gross_loss = -sum(d for d in dollars if d < 0)
    lo, hi = _ci95(rs)
    hold_bars = [int(row.get("hold_bars") or 0) for row in rows if row.get("hold_bars") is not None]
    return {
        "n": len(rs),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": _r4(100.0 * len(wins) / len(rs)) if rs else None,
        "profit_factor": _r4(gross_profit / gross_loss) if gross_loss else None,
        "mean_r": _r4(_mean(rs)),
        "median_r": _r4(_median(rs)),
        "sd_r": _r4(_stdev(rs)),
        "ci95_r": [_r4(lo), _r4(hi)],
        "net_mean_r": _r4(_mean(net_rs)),
        "sum_r": _r4(sum(rs)) if rs else None,
        "sum_dollars": _r4(sum(dollars)),
        "mean_dollars": _r4(_mean(dollars)),
        "exit_reason_breakdown": dict(Counter(str(row.get("exit_reason") or "") for row in rows)),
        "hold_bars": {
            "n": len(hold_bars),
            "median": _r4(_median([float(v) for v in hold_bars])),
            "mean": _r4(_mean([float(v) for v in hold_bars])),
        },
        "hold_days_note": (
            "hold_days is wall-clock and meaningless in a compressed replay; "
            "hold_bars is the simulated session count"
        ),
        "export_r_drift": drift,
    }


# ── §6.2 uniformity fingerprint ─────────────────────────────────────────────
def step_uniformity(book: dict) -> dict:
    rows = book.get("closed_trades") or []
    losers = [row for row in rows if (_num(row.get("r")) or 0.0) < 0]
    pcts = [round(float(row.get("pnl_pct") or 0.0), 3) for row in losers]
    at_minus_one = [
        row for row in rows
        if (_num(row.get("r")) is not None and abs(float(row["r"]) + 1.0) < 0.001)
    ]
    distinct = len(set(pcts))
    # R is the fee-free quantity: every loser filling at the cap is exactly
    # -1.00R even though round-trip fees make pnl_pct differ slightly. The
    # cap fingerprint therefore keys on R, with pnl_pct reported alongside.
    binds = bool(losers) and len(at_minus_one) == len(losers)
    return {
        "losers": len(losers),
        "distinct_loser_pnl_pct": distinct,
        "single_exit_value": pcts[0] if (pcts and distinct == 1) else None,
        "trades_at_minus_one_r": len(at_minus_one),
        "binds_cap": binds,
        "statement": (
            f"{len(at_minus_one)}/{len(losers)} losers filled at exactly -1.00R — the "
            "stop cap, not the pattern, is the binding constraint; per-pattern win "
            "rates below measure the cap"
            if binds
            else "loser exits are not uniform in R"
        ),
    }


# ── §4.2 validation: split-half, folds, holdout ─────────────────────────────
HOLDOUT_START = "2026-08-01"
FOLDS = 6


def _trade_days(book: dict) -> dict[int, str]:
    days: dict[int, str] = {}
    for index, row in enumerate(book.get("closed_trades") or []):
        stamp = str(row.get("decision_date") or row.get("sim_opened") or "")[:10]
        if stamp:
            days[index] = stamp
    return days


def _sign(value: float | None) -> str:
    if value is None:
        return "n/a"
    return "+" if value > 0 else ("-" if value < 0 else "0")


def _mean_r(values: list[float]) -> float | None:
    return _r4(_mean(values))


def step_validation(book: dict) -> dict:
    """Split-half, per-fold and holdout signs — the acceptance gate's inputs.

    A result that lives entirely in one half is a finding about one half. The
    purged walk-forward itself needs re-runs per fold; this reports the signs
    those runs will be checked against, from the one arm that exists.
    """
    rows = book.get("closed_trades") or []
    rs = [_num(row.get("r")) for row in rows]
    days = _trade_days(book)
    indexed = [(i, rs[i], days.get(i)) for i in range(len(rows))]
    dated = [item for item in indexed if item[2]]

    if not dated:
        return {"available": False,
                "reason": "no decision dates in the export; sign checks cannot be run"}

    dated.sort(key=lambda item: (item[2], item[0]))
    ordinal_of_day: dict[str, int] = {}
    for day in sorted({item[2] for item in dated}):
        ordinal_of_day[day] = len(ordinal_of_day)

    odd = [r for _i, r, day in dated if ordinal_of_day[day] % 2 == 1]
    even = [r for _i, r, day in dated if ordinal_of_day[day] % 2 == 0]
    half = len(dated) // 2
    first = [item[1] for item in dated[:half]]
    second = [item[1] for item in dated[half:]]

    start, end = dated[0][2], dated[-1][2]
    span = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    folds = []
    for k in range(FOLDS):
        lo = (datetime.fromisoformat(start) + span * (k / FOLDS)).date().isoformat()
        hi = (datetime.fromisoformat(start) + span * ((k + 1) / FOLDS)).date().isoformat()
        values = [
            r for _i, r, day in dated
            if lo <= day < hi or (k == FOLDS - 1 and day == hi)
        ]
        folds.append({
            "fold": k + 1,
            "from": lo,
            "to": hi,
            "n": len(values),
            "mean_r": _mean_r(values),
            "sign": _sign(_mean_r(values)),
        })

    holdout = [r for _i, r, day in dated if day >= HOLDOUT_START]
    signs = [fold["sign"] for fold in folds if fold["sign"] in ("+", "-")]
    dominant = max(("+", "-"), key=lambda s: signs.count(s)) if signs else None
    agree = signs.count(dominant) if dominant else 0

    return {
        "available": True,
        "window": {"first": start, "last": end},
        "odd_sessions": {"n": len(odd), "mean_r": _mean_r(odd), "sign": _sign(_mean_r(odd))},
        "even_sessions": {"n": len(even), "mean_r": _mean_r(even), "sign": _sign(_mean_r(even))},
        "first_half": {"n": len(first), "mean_r": _mean_r(first), "sign": _sign(_mean_r(first))},
        "second_half": {"n": len(second), "mean_r": _mean_r(second), "sign": _sign(_mean_r(second))},
        "folds": folds,
        "fold_sign_agreement": f"{agree}/{FOLDS}",
        "holdout": {
            "from": HOLDOUT_START,
            "n": len(holdout),
            "mean_r": _mean_r(holdout),
            "sign": _sign(_mean_r(holdout)),
        },
        "split_half_agree": (
            _sign(_mean_r(odd)) == _sign(_mean_r(even))
            and _sign(_mean_r(first)) == _sign(_mean_r(second))
        ),
        "fold_rule_met": agree >= 5,
        "caveat": (
            "per-fold means from one run are not a purged walk-forward: the folds "
            "must be re-run to carry the acceptance gate"
        ),
    }


# ── bars-dependent steps ────────────────────────────────────────────────────
def _decision_idx(trade_row: dict, bars: Bars) -> int | None:
    return bars.index_on_or_before(
        trade_row.get("decision_date") or trade_row.get("sim_opened")
    )


def _entry_idx(trade_row: dict, bars: Bars) -> int | None:
    return bars.index_on_or_before(
        trade_row.get("sim_opened") or trade_row.get("decision_date")
    )


def step_stop_realism(book: dict, provider: BarsProvider) -> dict:
    ratios: list[float] = []
    missing: list[str] = []
    rows = []
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        stop_pct = _stop_pct(trade)
        bars = provider.get(trade.symbol)
        idx = _decision_idx(row, bars) if bars is not None else None
        atr = bars.atr_pct(idx) if (bars is not None and idx is not None) else None
        if stop_pct is None or atr is None:
            missing.append(trade.symbol)
            continue
        ratio = stop_pct / atr
        ratios.append(ratio)
        rows.append({
            "symbol": trade.symbol, "pattern": trade.pattern,
            "stop_pct": _r4(stop_pct), "atr_pct": _r4(atr), "ratio": _r4(ratio),
        })
    return {
        "n": len(ratios),
        "missing_bars": sorted(set(missing)),
        "ratio_min": _r4(min(ratios)) if ratios else None,
        "ratio_median": _r4(_median(ratios)),
        "ratio_max": _r4(max(ratios)) if ratios else None,
        "below_one_atr": sum(1 for r in ratios if r < 1.0),
        "below_half_atr": sum(1 for r in ratios if r < 0.5),
        "at_or_above_one_atr_pct": _r4(100.0 * sum(1 for r in ratios if r < 1.0) / len(ratios))
        if ratios else None,
        "trades": rows,
    }


def step_entry_excursion(book: dict, provider: BarsProvider) -> dict:
    excursions: list[float] = []
    beyond: list[dict] = []
    missing: list[str] = []
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        stop_pct = _stop_pct(trade)
        bars = provider.get(trade.symbol)
        idx = _entry_idx(row, bars) if bars is not None else None
        if bars is None or idx is None or stop_pct is None:
            missing.append(trade.symbol)
            continue
        if trade.action == "SELL":
            adverse = (float(bars.high[idx]) - trade.entry_price) / trade.entry_price
        else:
            adverse = (trade.entry_price - float(bars.low[idx])) / trade.entry_price
        excursions.append(adverse)
        if adverse >= stop_pct:
            beyond.append({
                "symbol": trade.symbol, "pattern": trade.pattern,
                "adverse_pct": _r4(adverse), "stop_pct": _r4(stop_pct),
                "exit_reason": trade.exit_reason,
            })
    return {
        "n": len(excursions),
        "missing_bars": sorted(set(missing)),
        "median_adverse_pct": _r4(_median(excursions)),
        "max_adverse_pct": _r4(max(excursions)) if excursions else None,
        "filled_through_the_stop": len(beyond),
        "placement_defects": beyond,
    }


def step_mfe(book: dict, provider: BarsProvider, windows: tuple[int, ...] = (5, 10, 20)) -> dict:
    out: dict[str, Any] = {"windows": {}, "missing_bars": []}
    collected: dict[int, list[dict]] = defaultdict(list)
    missing: set[str] = set()
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        risk = _risk_per_share(trade)
        bars = provider.get(trade.symbol)
        idx = _entry_idx(row, bars) if bars is not None else None
        if bars is None or idx is None or risk is None:
            missing.add(trade.symbol)
            continue
        final_r = trade_r_multiple(trade, trade.exit_price)
        for window in windows:
            end = min(len(bars), idx + window + 1)
            if end <= idx + 1:
                continue
            highs = bars.high[idx + 1:end]
            lows = bars.low[idx + 1:end]
            if trade.action == "SELL":
                best = trade.entry_price - float(lows.min())
            else:
                best = float(highs.max()) - trade.entry_price
            collected[window].append({"r": best / risk, "final_r": final_r})
    for window in windows:
        rows = collected.get(window) or []
        rs = [row["r"] for row in rows]
        reached_one = [row for row in rows if row["r"] >= 1.0]
        reached_two = [row for row in rows if row["r"] >= 2.0]
        out["windows"][f"mfe_{window}b"] = {
            "n": len(rs),
            "mean_r": _r4(_mean(rs)),
            "median_r": _r4(_median(rs)),
            "reached_1r": len(reached_one),
            "reached_2r": len(reached_two),
            "reached_1r_but_lost": sum(1 for row in reached_one if (row["final_r"] or 0) < 0),
            "reached_2r_but_lost": sum(1 for row in reached_two if (row["final_r"] or 0) < 0),
        }
    out["missing_bars"] = sorted(missing)
    out["reading"] = _mfe_reading(out["windows"])
    return out


def _mfe_reading(windows: dict[str, dict]) -> str:
    reference = windows.get("mfe_10b") or {}
    n = reference.get("n") or 0
    reached = reference.get("reached_1r") or 0
    if not n:
        return "no bars — direction not measured"
    share = reached / n
    if share >= 0.5:
        return (
            f"{reached}/{n} trades reached >= 1R without the stop: entries are fine "
            "and any defect is in the exit engine"
        )
    return (
        f"only {reached}/{n} trades ever reached >= 1R: the defect is entry quality, "
        "and no exit variant can fix it"
    )


# ── §6.6 winner give-back ───────────────────────────────────────────────────
def step_give_back(book: dict) -> dict:
    per_trade = []
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        marks = trade.position_marks or []
        mark_rs = [_num(mark.get("r")) for mark in marks]
        mark_rs = [r for r in mark_rs if r is not None]
        final_r = trade_r_multiple(trade, trade.exit_price)
        if not mark_rs or final_r is None:
            continue
        best = max(mark_rs)
        rules = trade.requested_rules or {}
        stop_pct = _stop_pct(trade)
        arm_r = giveback_r = None
        if stop_pct and _num(rules.get("trailing_activation_pct")) is not None:
            arm_r = float(rules["trailing_activation_pct"]) / stop_pct
        if stop_pct and _num(rules.get("trailing_stop_pct")) is not None:
            giveback_r = float(rules["trailing_stop_pct"]) / stop_pct
        per_trade.append({
            "symbol": trade.symbol,
            "exit_reason": trade.exit_reason,
            "max_r": _r4(best),
            "final_r": _r4(final_r),
            "give_back_r": _r4(best - final_r),
        })
    winners = [t for t in per_trade if (t["final_r"] or 0) > 0]
    stops = [t for t in per_trade if t["exit_reason"] == "stop_loss"]
    arm_values: list[float] = []
    giveback_values: list[float] = []
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        arm = _trail_r(trade, "trailing_activation_pct")
        giveback = _trail_r(trade, "trailing_stop_pct")
        if arm is not None:
            arm_values.append(arm)
        if giveback is not None:
            giveback_values.append(giveback)
    floor = None
    if arm_values and giveback_values:
        floor = _median(arm_values) - _median(giveback_values)
    return {
        "n": len(per_trade),
        "winners": len(winners),
        "mean_give_back_r_winners": _r4(_mean([t["give_back_r"] for t in winners])),
        "mean_give_back_r_stops": _r4(_mean([t["give_back_r"] for t in stops])),
        "max_give_back_r": _r4(max((t["give_back_r"] for t in per_trade), default=None)),
        "trail_arm_r": _r4(_median(arm_values)),
        "trail_giveback_r": _r4(_median(giveback_values)),
        "trail_first_stop_r": _r4(floor),
        "trades": per_trade,
    }


def _trail_r(trade: BacktestTrade, key: str) -> float | None:
    rules = trade.requested_rules or {}
    value = _num(rules.get(key))
    stop_pct = _stop_pct(trade)
    if value is None or not stop_pct:
        return None
    return value / stop_pct


# ── §6.7 fill vs signal price ───────────────────────────────────────────────
def step_fill_geometry(book: dict) -> dict:
    ratios: list[float] = []
    gaps: list[float] = []
    missing = 0
    rows = []
    for row in (book.get("closed_trades") or []):
        trade = trade_from_export(row)
        signal_price = _num((trade.requested_rules or {}).get("price"))
        stop_pct = _stop_pct(trade)
        if signal_price in (None, 0) or not stop_pct:
            missing += 1
            continue
        gap = abs(trade.entry_price - signal_price) / signal_price
        gaps.append(gap)
        ratios.append(gap / stop_pct)
        rows.append({
            "symbol": trade.symbol, "pattern": trade.pattern,
            "signal_price": _r4(signal_price), "entry": _r4(trade.entry_price),
            "gap_pct": _r4(gap), "stop_pct": _r4(stop_pct), "gap_over_stop": _r4(gap / stop_pct),
        })
    return {
        "n": len(ratios),
        "unavailable": missing,
        "median_gap_pct": _r4(_median(gaps)),
        "median_gap_over_stop": _r4(_median(ratios)),
        "beyond_one_stop": sum(1 for r in ratios if r > 1.0),
        "trades": rows,
    }


# ── §6.8 attribution ────────────────────────────────────────────────────────
def step_attribution(book: dict) -> dict:
    rows = []
    for row in (book.get("closed_trades") or []):
        rows.append({
            "symbol": str(row.get("symbol") or ""),
            "pattern": row.get("pattern"),
            "r": _num(row.get("r")),
            "pnl": _num(row.get("pnl")) or 0.0,
            "exit_reason": row.get("exit_reason"),
        })
    total = sum(abs(row["pnl"]) for row in rows)
    total_dollars = sum(row["pnl"] for row in rows)
    if not rows:
        # A book with no trades is a result (§4.1: a quiet book buys sample
        # size, it does not licence loosening the detector). It must analyse.
        return {
            "n": 0,
            "total_dollars": 0.0,
            "top_trade": None,
            "share_of_abs_pnl": None,
            "single_trade_dominates": False,
            "residual_dollars": 0.0,
            "residual_n": 0,
            "residual_mean_r": None,
            "residual_sum_r": None,
            "statement": "no closed trades: the book is empty for this arm",
        }
    rows.sort(key=lambda row: -abs(row["pnl"]))
    top = rows[0]
    share = abs(top["pnl"]) / total if total else None
    residual = [row for row in rows if row is not top]
    residual_dollars = sum(row["pnl"] for row in residual)
    residual_rs = [row["r"] for row in residual if row["r"] is not None]
    return {
        "n": len(rows),
        "total_dollars": _r4(total_dollars),
        "top_trade": top,
        "share_of_abs_pnl": _r4(share),
        "single_trade_dominates": bool(share is not None and share > 0.25),
        "residual_dollars": _r4(residual_dollars),
        "residual_n": len(residual),
        "residual_mean_r": _r4(_mean(residual_rs)),
        "residual_sum_r": _r4(sum(residual_rs)) if residual_rs else None,
        "statement": (
            f"{top['symbol']} is {share:.0%} of |P&L|; lead with the residual "
            f"(n={len(residual)}, {residual_dollars:+.2f})"
            if share is not None and share > 0.25
            else "no single trade dominates the book"
        ),
    }


# ── §6.9 gate economics ─────────────────────────────────────────────────────
def _dii_detail(action: str, reason: str) -> dict:
    """Side + breach direction + quoted breadth from a DII rejection reason."""
    import re

    match = re.search(r"([-+]?\d+(?:\.\d+)?)%\s*outside required\s*([\d.]+)%–([\d.]+)%", str(reason))
    if not match:
        return {"side": action, "bulls": None, "direction": "unknown"}
    bulls, lo, hi = float(match.group(1)), float(match.group(2)), float(match.group(3))
    return {
        "side": action,
        "bulls": bulls,
        "direction": "above-band" if bulls > hi else ("below-band" if bulls < lo else "inside"),
    }


def step_gate_economics(
    signals: list[dict],
    book: dict,
    provider: BarsProvider | None,
    *,
    overrides: dict | None = None,
    calibrated: bool = False,
) -> dict:
    """Rejected vs accepted cohorts under one identical rule set (§6.9)."""
    accepted = [row for row in signals if str(row.get("status")) == "filled"]
    rejected = [row for row in signals if str(row.get("status")) == "rejected"]
    by_gate = Counter()
    by_side = Counter()
    dii_rows = []
    dii_bull = []
    for row in rejected:
        gate = str(row.get("gate") or "")
        if not gate:
            from core.scanner import rejection_gate

            gate = rejection_gate(str(row.get("reason") or ""))
        by_gate[gate] += 1
        action = str(row.get("action") or "")
        if gate == "dii":
            detail = _dii_detail(action, str(row.get("reason") or ""))
            by_side[detail["side"]] += 1
            if detail["bulls"] is not None:
                dii_bull.append(detail["bulls"])
            dii_rows.append({"symbol": row.get("symbol"), **detail})

    report: dict[str, Any] = {
        "stream_rows": len(signals),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "rejected_by_gate": dict(by_gate),
        "dii_rejected_by_side": dict(by_side),
        "dii_median_rejected_bulls": _r4(_median(dii_bull)),
        "dii_breach_directions": dict(Counter(
            f"{row['side']}/{row['direction']}" for row in dii_rows
        )),
        "cohorts": None,
        "note": (
            "the census is the live-collected signals_stream.jsonl; export.json's "
            "signal_logs is the rolling last-1000 tail and must never be used here"
        ),
    }
    if provider is None:
        report["cohorts_note"] = "no bars source: cohort replay not attempted"
        return report
    if not calibrated:
        report["cohorts_note"] = (
            "simulator is not calibrated against this arm (no per-trade r reproduction): "
            "cohort means are not emitted"
        )
        return report
    market = str(book.get("market") or "us")
    accepted_replay = simulate_rows(accepted, provider, overrides=overrides, market=market)
    rejected_replay = simulate_rows(rejected, provider, overrides=overrides, market=market)
    report["cohorts"] = {"accepted": accepted_replay, "rejected": rejected_replay}
    accepted_mean = accepted_replay.get("mean_r")
    rejected_mean = rejected_replay.get("mean_r")
    if accepted_mean is None or rejected_mean is None:
        report["verdict"] = "insufficient replayed rows in one cohort"
    elif rejected_mean >= accepted_mean:
        report["verdict"] = (
            "the gate shows no demonstrated selection edge at this n — it costs "
            "sample size; quote both dollars and R before advising removal"
        )
    else:
        report["verdict"] = "accepted cohort leads the rejected cohort by mean R"
    return report


# ── §6.10 bucket tables with BH control ─────────────────────────────────────
_PRICE_BUCKETS = ((0, 5), (5, 10), (10, 20), (20, 50), (50, 100), (100, None))
_ATR_BUCKETS = ((0.0, 0.02), (0.02, 0.04), (0.04, 0.06), (0.06, 0.10), (0.10, None))
_ADV_BUCKETS = ((0, 1e7), (1e7, 2e7), (2e7, 5e7), (5e7, 2e8), (2e8, None))


def _bucket(value: float | None, bands) -> str:
    if value is None:
        return "unknown"
    for lo, hi in bands:
        if value >= lo and (hi is None or value < hi):
            return f"{lo:g}+" if hi is None else f"{lo:g}-{hi:g}"
    return "unknown"


def _cell(key: str, rows: list[tuple[BacktestTrade, float, float]]) -> dict:
    rs = [r for _trade, r, _net in rows]
    nets = [net for _trade, _r, net in rows]
    dollars = [(_trade.pnl * _trade.qty) for _trade, _r, _net in rows]
    lo, hi = _ci95(rs)
    return {
        "bucket": key,
        "n": len(rs),
        "mean_r": _r4(_mean(rs)),
        "net_mean_r": _r4(_mean(nets)),
        "win_rate_pct": _r4(100.0 * sum(1 for r in rs if r > 0) / len(rs)) if rs else None,
        "sum_r": _r4(sum(rs)) if rs else None,
        "sum_dollars": _r4(sum(dollars)) if dollars else None,
        "ci95_r": [_r4(lo), _r4(hi)],
        "_p": _p_value(rs),
        "_small": len(rs) < MIN_CELL,
    }


def _family(cells: list[dict]) -> list[dict]:
    qs = bh_qvalues([cell["_p"] for cell in cells])
    for cell, q in zip(cells, qs):
        cell["p_value"] = _r4(cell.pop("_p"))
        cell["q_value"] = _r4(q)
        cell["significant_after_bh"] = bool(q is not None and q < 0.05)
        cell["resolvable"] = not cell.pop("_small")
    return cells


def step_buckets(book: dict, provider: BarsProvider) -> dict:
    rows = book.get("closed_trades") or []
    prepared: list[dict] = []
    for row in rows:
        trade = trade_from_export(row)
        r = trade_r_multiple(trade, trade.exit_price)
        if r is None:
            continue
        hurdle = _fee_r(row, trade) or 0.0
        bars = provider.get(trade.symbol)
        idx = _decision_idx(row, bars) if bars is not None else None
        atr = bars.atr_pct(idx) if (bars is not None and idx is not None) else None
        adv = bars.median_dollar_volume(idx) if (bars is not None and idx is not None) else None
        prepared.append({
            "trade": trade, "r": r, "net": r - hurdle,
            "pattern": trade.pattern, "side": trade.action,
            "price": trade.entry_price, "atr": atr, "adv": adv,
        })

    families: dict[str, dict] = {}
    for name, key_fn, note in (
        ("pattern", lambda row: str(row["pattern"]), "§7 H7: the only family that can retire a pattern"),
        ("side", lambda row: str(row["side"]), "§7 H8"),
        ("price", lambda row: _bucket(row["price"], _PRICE_BUCKETS), "§7 H5"),
        ("atr", lambda row: _bucket(row["atr"], _ATR_BUCKETS), "§6.3"),
        ("adv", lambda row: _bucket(row["adv"], _ADV_BUCKETS), "§6.8 liquidity"),
    ):
        grouped: dict[str, list[tuple[BacktestTrade, float, float]]] = defaultdict(list)
        for row in prepared:
            grouped[key_fn(row)].append((row["trade"], row["r"], row["net"]))
        cells = [_cell(key, grouped[key]) for key in sorted(grouped)]
        cells.sort(key=lambda cell: (-(cell["n"]), cell["bucket"]))
        families[name] = {"cells": _family(cells), "note": note}

    return {
        "n": len(prepared),
        "minimum_cell": MIN_CELL,
        "families": families,
        "policy": (
            "no pattern is dropped or promoted below n=30, and every p-value is "
            "BH-controlled across its own family; bucket before thresholding"
        ),
    }


# ── §6.11 power statement ───────────────────────────────────────────────────
def step_power(book: dict) -> dict:
    rows = book.get("closed_trades") or []
    rs = [r for r in (_num(row.get("r")) for row in rows) if r is not None]
    n = len(rs)
    sd = _stdev(rs)
    detectable = mde(sd, n) if n >= 2 else None
    needed = {f"{effect:.1f}R": n_for_effect(effect, sd) for effect in (0.5, 0.4, 0.3, 0.2)}
    return {
        "n": n,
        "sd_r": _r4(sd),
        "mde_r": _r4(detectable),
        "n_needed": needed,
        "statement": (
            f"at n={n}, sd={sd:.2f}R the smallest detectable effect is {detectable:.2f}R; "
            "anything smaller is unresolved at this n"
            if (sd is not None and detectable is not None)
            else "n is too small to state a minimum detectable effect"
        ),
    }


CLAIMS_REFUSED = (
    "\"The strategy works\" from a positive total with n < 100.",
    "\"Pattern X is broken\" from < 30 trades of pattern X.",
    "\"Removing the gate helped\" without both the dollars and the R.",
    "\"The trail is fine\" while quoting only winners.",
    "Anything about intraday fills, borrow, or PH thin-name fills.",
)


# ── orchestration ───────────────────────────────────────────────────────────
def select_book(export: dict, market: str = "us") -> dict:
    books = export.get("books") or []
    for book in books:
        if str(book.get("market")) == market:
            return book
    raise ValueError(f"export has no {market} book")


def build_report(
    export: dict,
    *,
    arm: str = "unnamed",
    market: str = "us",
    provider: BarsProvider | None = None,
    signals: list[dict] | None = None,
    simulate: bool = True,
) -> dict:
    book = select_book(export, market)
    gate = calibration_gate(book)
    report: dict[str, Any] = {
        "arm": arm,
        "market": market,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "universe_note": (
            "every finding is conditional on 'liquid-today names': the pinned "
            "universe came from today's screener, so delisted names are absent "
            "(survivorship) and recent liquidity is visible before it existed "
            "(look-ahead in the universe, not in the signal)"
        ),
        "engine_hashes": sorted({
            str((row.get("resolved_rules") or {}).get("engine_sha256"))
            for row in (book.get("closed_trades") or [])
            if (row.get("resolved_rules") or {}).get("engine_sha256")
        }),
        "settings": book.get("settings"),
        "scan_stats": book.get("scan_stats"),
        "ledger_path": book.get("ledger_path"),
        "calibration": gate,
    }
    if not gate["passed"]:
        report["findings_withheld"] = gate["reason"]
        report["claims_refused"] = list(CLAIMS_REFUSED)
        return report

    metrics = step_metrics(book)
    report["metrics"] = metrics
    report["uniformity"] = step_uniformity(book)
    report["give_back"] = step_give_back(book)
    report["fill_geometry"] = step_fill_geometry(book)
    report["attribution"] = step_attribution(book)
    report["power"] = step_power(book)
    report["validation"] = step_validation(book)

    if provider is not None:
        report["stop_realism"] = step_stop_realism(book, provider)
        report["entry_excursion"] = step_entry_excursion(book, provider)
        report["mfe"] = step_mfe(book, provider)
        report["buckets"] = step_buckets(book, provider)
    else:
        note = "no bars source: ATR, excursion, MFE and bucket steps not computed"
        report["stop_realism"] = {"error": note}
        report["entry_excursion"] = {"error": note}
        report["mfe"] = {"error": note}
        report["buckets"] = {"error": note}

    calibrated = False
    if provider is not None and simulate:
        try:
            calibration = calibrate(book, provider)
        except Exception as exc:  # a simulator refusal is reported, not hidden
            calibration = {"attempted": 0, "reproduced": 0, "calibrated": False,
                           "error": f"{type(exc).__name__}: {exc}", "rows": []}
        report["simulator"] = calibration
        calibrated = bool(calibration.get("calibrated"))

    report["gates"] = step_gate_economics(
        signals or [], book, provider if simulate else None, calibrated=calibrated,
    )
    report["claims_refused"] = list(CLAIMS_REFUSED)
    return report


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _ci(cell: dict) -> str:
    lo, hi = cell.get("ci95_r") or [None, None]
    return f"[{_fmt(lo)}, {_fmt(hi)}]"


def render_markdown(report: dict) -> str:
    gate = report.get("calibration") or {}
    lines = [
        f"# Arm {report.get('arm')} — {report.get('market', '').upper()} analysis",
        "",
        f"Generated {report.get('generated_at')}",
        f"Engine hashes: {', '.join(report.get('engine_hashes') or []) or '—'}",
        f"Ledger: {report.get('ledger_path') or '—'}",
        "",
        "> " + str(report.get("universe_note") or ""),
        "",
        "## §6.0 Calibration gate",
        "",
        f"- passed: **{_fmt(gate.get('passed'))}**",
        f"- Σ(r × risk) = {_fmt(gate.get('sum_r_times_risk'))}, "
        f"fees = {_fmt(gate.get('fees_derived'))}, "
        f"Δcash = {_fmt(gate.get('delta_cash'))}, "
        f"residual = {_fmt(gate.get('residual'))} (tolerance {_fmt(gate.get('tolerance'))})",
        f"- per-trade hurdle: {_fmt(gate.get('hurdle_r_median'))}R "
        f"(median stop {_fmt(gate.get('stop_pct_median'))})",
        "",
    ]
    if not gate.get("passed"):
        lines += [f"**Findings withheld.** {gate.get('reason')}", ""]
        return "\n".join(lines)

    m = report["metrics"]
    lines += [
        "## §6.1 Metrics and exit mix",
        "",
        "| metric | value |",
        "|---|---|",
        f"| n | {m['n']} |",
        f"| win% | {_fmt(m['win_rate_pct'], 1)} |",
        f"| profit factor | {_fmt(m['profit_factor'])} |",
        f"| mean R | {_fmt(m['mean_r'])} (sd {_fmt(m['sd_r'])}) |",
        f"| 95% CI | {_fmt(m['ci95_r'][0])} … {_fmt(m['ci95_r'][1])} |",
        f"| net mean R (after fees) | {_fmt(m['net_mean_r'])} |",
        f"| sum R | {_fmt(m['sum_r'])} |",
        f"| dollars | {_fmt(m['sum_dollars'])} |",
        f"| hold (bars, median) | {_fmt(m['hold_bars']['median'], 1)} |",
        "",
        f"Exit mix: `{json.dumps(m['exit_reason_breakdown'])}`",
        "",
    ]
    if m.get("export_r_drift"):
        lines += [
            f"**Recomputed R drifts from the export on {len(m['export_r_drift'])} trades** — "
            "the field map is suspect; treat this report as diagnostic only.",
            "",
        ]

    u = report["uniformity"]
    lines += [
        "## §6.2 Uniformity fingerprint",
        "",
        f"- {u['trades_at_minus_one_r']} trades at |r + 1| < 0.001; "
        f"{u['losers']} losers with {u['distinct_loser_pnl_pct']} distinct exit values",
        f"- {u['statement']}",
        "",
    ]

    if report.get("stop_realism", {}).get("n"):
        sr = report["stop_realism"]
        lines += [
            "## §6.3 Stop realism vs ATR14",
            "",
            f"- stop/ATR ratio min {_fmt(sr['ratio_min'])} / median {_fmt(sr['ratio_median'])} "
            f"/ max {_fmt(sr['ratio_max'])} (n={sr['n']})",
            f"- inside one ATR: {sr['below_one_atr']} ({_fmt(sr['at_or_above_one_atr_pct'], 1)}%); "
            f"inside half an ATR: {sr['below_half_atr']}",
            "",
        ]
    if report.get("entry_excursion", {}).get("n"):
        ee = report["entry_excursion"]
        lines += [
            "## §6.4 Entry-bar adverse excursion",
            "",
            f"- median {_fmt(ee['median_adverse_pct'])} of price, max {_fmt(ee['max_adverse_pct'])}",
            f"- {ee['filled_through_the_stop']} fills had the stop inside the entry bar "
            "(placement defect, not a pattern failure)",
            "",
        ]
    if report.get("mfe", {}).get("windows"):
        mfe = report["mfe"]
        lines += ["## §6.5 Direction without the stop (MFE)", "", "| window | n | median R | ≥1R | ≥2R | ≥1R then lost |", "|---|---|---|---|---|---|"]
        for key, cell in mfe["windows"].items():
            lines.append(
                f"| {key} | {cell['n']} | {_fmt(cell['median_r'])} | {cell['reached_1r']} | "
                f"{cell['reached_2r']} | {cell['reached_1r_but_lost']} |"
            )
        lines += ["", f"Reading: {mfe['reading']}", ""]

    gb = report["give_back"]
    lines += [
        "## §6.6 Winner give-back",
        "",
        f"- trail {_fmt(gb['trail_arm_r'])}R arm / {_fmt(gb['trail_giveback_r'])}R give-back "
        f"⇒ first trail stop at {_fmt(gb['trail_first_stop_r'])}R",
        f"- mean give-back: winners {_fmt(gb['mean_give_back_r_winners'])}R, "
        f"stops {_fmt(gb['mean_give_back_r_stops'])}R, max {_fmt(gb['max_give_back_r'])}R",
        "",
    ]

    fg = report["fill_geometry"]
    lines += [
        "## §6.7 Fill vs signal price",
        "",
        f"- median gap {_fmt(fg['median_gap_pct'])} of price = "
        f"{_fmt(fg['median_gap_over_stop'])}× the stop (n={fg['n']}); "
        f"{fg['beyond_one_stop']} gaps beyond one stop",
        "",
    ]

    at = report["attribution"]
    lines += [
        "## §6.8 Attribution",
        "",
        f"- {at.get('statement')}",
        f"- total {_fmt(at.get('total_dollars'))}, residual "
        f"{_fmt(at.get('residual_dollars'))} over n={at.get('residual_n')} "
        f"(mean R {_fmt(at.get('residual_mean_r'))})",
        "",
    ]

    gates = report["gates"]
    lines += [
        "## §6.9 Gate economics",
        "",
        f"- stream rows {gates['stream_rows']}: {gates['accepted']} accepted, "
        f"{gates['rejected']} rejected",
        f"- by gate: `{json.dumps(gates['rejected_by_gate'])}`",
        f"- DII: by side `{json.dumps(gates['dii_rejected_by_side'])}`, median rejected bulls "
        f"{_fmt(gates['dii_median_rejected_bulls'])}, directions "
        f"`{json.dumps(gates['dii_breach_directions'])}`",
    ]
    if gates.get("cohorts"):
        for name, cohort in gates["cohorts"].items():
            lines.append(
                f"- {name} cohort: n={cohort['n']}, mean R {_fmt(cohort['mean_r'])}, "
                f"sd {_fmt(cohort['sd_r'])}, sum {_fmt(cohort['sum_r'])}, "
                f"skipped `{json.dumps(cohort['skipped'])}`"
            )
        lines.append(f"- verdict: {gates.get('verdict')}")
    else:
        lines.append(f"- {gates.get('cohorts_note')}")
    lines.append("")

    buckets = report.get("buckets") or {}
    if buckets.get("families"):
        lines += ["## §6.10 Bucket tables (BH-controlled)", ""]
        for name, family in buckets["families"].items():
            lines += [f"### {name}", "", "| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |", "|---|---|---|---|---|---|---|---|"]
            for cell in family["cells"]:
                lines.append(
                    f"| {cell['bucket']} | {cell['n']} | {_fmt(cell['mean_r'])} | "
                    f"{_fmt(cell['net_mean_r'])} | {_fmt(cell['win_rate_pct'], 1)} | "
                    f"{_ci(cell)} | {_fmt(cell['q_value'], 3)} | {_fmt(cell['resolvable'])} |"
                )
            lines.append("")
        lines += [f"Policy: {buckets['policy']}", ""]

    power = report["power"]
    lines += [
        "## §6.11 Power statement",
        "",
        f"- {power['statement']}",
        f"- n needed: `{json.dumps(power['n_needed'])}`",
        "",
    ]
    validation = report.get("validation") or {}
    if validation.get("available"):
        lines += [
            "## §4.2 Validation signs",
            "",
            "| split | n | mean R | sign |",
            "|---|---|---|---|",
            f"| odd sessions | {validation['odd_sessions']['n']} | "
            f"{_fmt(validation['odd_sessions']['mean_r'])} | {validation['odd_sessions']['sign']} |",
            f"| even sessions | {validation['even_sessions']['n']} | "
            f"{_fmt(validation['even_sessions']['mean_r'])} | {validation['even_sessions']['sign']} |",
            f"| first half | {validation['first_half']['n']} | "
            f"{_fmt(validation['first_half']['mean_r'])} | {validation['first_half']['sign']} |",
            f"| second half | {validation['second_half']['n']} | "
            f"{_fmt(validation['second_half']['mean_r'])} | {validation['second_half']['sign']} |",
            f"| holdout {validation['holdout']['from']}+ | {validation['holdout']['n']} | "
            f"{_fmt(validation['holdout']['mean_r'])} | {validation['holdout']['sign']} |",
            "",
            "Folds (sign must hold in ≥5 of 6):",
            "",
            "| fold | from | to | n | mean R | sign |",
            "|---|---|---|---|---|---|",
        ]
        for fold in validation["folds"]:
            lines.append(
                f"| {fold['fold']} | {fold['from']} | {fold['to']} | {fold['n']} "
                f"| {_fmt(fold['mean_r'])} | {fold['sign']} |"
            )
        lines += [
            "",
            f"- split-half agree: {_fmt(validation['split_half_agree'])}; "
            f"fold agreement {validation['fold_sign_agreement']} "
            f"(rule met: {_fmt(validation['fold_rule_met'])})",
            f"- {validation['caveat']}",
            "",
        ]
    lines += [
        "## §6.12 Claims we will not make",
        "",
    ]
    lines += [f"- {claim}" for claim in report["claims_refused"]]
    lines.append("")
    simulator = report.get("simulator")
    if simulator:
        lines += [
            "### §8 Simulator calibration",
            "",
            f"- reproduced {simulator.get('reproduced', 0)}/{simulator.get('attempted', 0)} "
            f"trades (calibrated: {_fmt(simulator.get('calibrated'))})",
        ]
        if simulator.get("error"):
            lines.append(f"- error: {simulator['error']}")
        for row in (simulator.get("rows") or []):
            if row["verdict"] != "OK":
                lines.append(
                    f"- DIFF {row['symbol']} {row['pattern']}: sim {_fmt(row['sim_r'])} "
                    f"{row['sim_reason']} vs actual {_fmt(row['actual_r'])} {row['actual_reason']}"
                    + (f" ({row['error']})" if row.get("error") else "")
                )
        lines.append("")
    return "\n".join(lines)


def write_report(report: dict, out_dir: str | Path, *, stem: str = "report") -> dict[str, str]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{stem}.json"
    md_path = directory / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path)}
