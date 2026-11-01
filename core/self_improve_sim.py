"""Fast-path variant testing (docs/self-improve-11_1.md §8).

Drives the *real* paper engine over one exported trade's own bars: a fresh
in-memory ``PaperAccount``, the shipped ``fill_pending`` / ``on_bar`` ladder,
no disk, no second 1-year run. A variant is a dict of rule overrides applied to
the trade's recorded ``requested_rules`` — so an exit-rule question (trail arm,
give-back, exit order, max hold) is answered in seconds.

Two hard rules from the plan, both enforced here:

1. An uncalibrated simulator is not evidence. ``calibrate()`` replays the
   shipped rules and demands per-trade ``r`` and ``exit_reason`` reproduction.
2. The trail direction lives in the engine (``_trailing_stop_price``), never
   re-implemented here — a hand-rolled inverted trail silently inflates every
   variant's R.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import datetime, timezone
from typing import Any, Iterable

from core.backtester import trade_r_multiple
from core.paper_trader import PaperAccount
from core.pattern_provenance import RULE_FIELDS, engine_hash
from core.self_improve_bars import Bars, BarsProvider
from data.tv_client import OHLCVCandle
from patterns.base_pattern import TradeSignal

# RULE_FIELDS is the rule snapshot's vocabulary, not TradeSignal's constructor:
# e.g. `execution_model` is a rule the account applies, not a signal field.
SIGNAL_FIELDS = frozenset(field.name for field in fields(TradeSignal))
# Export prices are rounded to 4 dp, so the same ladder can land a hair apart
# on r (3.1716 vs 3.1716000000000004). Reproduction is about the exit path.
R_MATCH_TOLERANCE = 1e-3


class SimulationRefused(RuntimeError):
    """The engine refuses to replay this trade (wrong runtime, bad geometry)."""


def _stamp(day: str) -> datetime:
    text = str(day or "")
    if "T" in text:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(text[:10]).replace(tzinfo=timezone.utc)


def _candle(bars: Bars, idx: int) -> OHLCVCandle:
    return OHLCVCandle(
        open=float(bars.open[idx]),
        high=float(bars.high[idx]),
        low=float(bars.low[idx]),
        close=float(bars.close[idx]),
        volume=float(bars.volume[idx]),
        timestamp=_stamp(bars.dates[idx]),
    )


class _StoreShim:
    """``stable_anchors`` asks only for the candles behind the anchor indices."""

    def __init__(self, candles: list[OHLCVCandle]) -> None:
        self._candles = candles

    def copy_candles(self, _symbol: str, _timeframe: str) -> list[OHLCVCandle]:
        return list(self._candles)


def signal_from_rules(row: dict, overrides: dict[str, Any] | None = None) -> TradeSignal:
    """Rebuild the queued signal from a trade/export/log row's rule snapshot."""
    rules = dict(row.get("requested_rules") or {})
    if not rules:
        raise SimulationRefused("row has no requested_rules snapshot")
    rules.update(overrides or {})
    action = str(rules.get("action") or row.get("action") or "").upper()
    if action not in ("BUY", "SELL"):
        raise SimulationRefused(f"unsupported action {action!r}")
    price = rules.get("price", row.get("entry"))
    if price is None:
        raise SimulationRefused("row has no signal price")
    kwargs = {
        key: rules.get(key) for key in RULE_FIELDS
        if key in rules and key in SIGNAL_FIELDS
    }
    signal = TradeSignal(
        symbol=str(row.get("symbol") or ""),
        action=action,
        pattern=str(row.get("pattern") or "unknown"),
        timeframe=str(row.get("timeframe") or "1d"),
        confidence=float(row.get("confidence") or 0.0),
        price=float(price),
        qty=0.0,
        provenance=str(row.get("provenance") or "patternsv2"),
        **kwargs,
    )
    signal.requested_rules = rules
    return signal


@dataclass
class SimOutcome:
    r: float | None
    exit_reason: str | None
    exit_price: float | None
    hold_bars: int | None
    filled: bool
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "r": None if self.r is None else round(self.r, 4),
            "exit_reason": self.exit_reason,
            "exit_price": None if self.exit_price is None else round(self.exit_price, 4),
            "hold_bars": self.hold_bars,
            "filled": self.filled,
            "error": self.error,
        }


def simulate(
    row: dict,
    bars: Bars,
    *,
    overrides: dict[str, Any] | None = None,
    market: str = "us",
    txn_cost_pct: float = 0.001,
    max_bars: int | None = None,
) -> SimOutcome:
    """Replay one queued signal through the real ladder over ``bars``."""
    decision_day = str(
        row.get("decision_date") or row.get("sim_bar") or row.get("sim_opened") or ""
    )[:10]
    entry_day = str(row.get("sim_opened") or row.get("fill_date") or "")[:10]
    decision_idx = bars.index_on_or_before(decision_day)
    entry_idx = bars.index_on_or_before(entry_day) if entry_day else None
    if entry_idx is None or decision_idx is None:
        entry_idx = (decision_idx + 1) if decision_idx is not None else None
    if decision_idx is None or entry_idx is None or entry_idx >= len(bars):
        raise SimulationRefused("bars do not cover this trade's entry")

    try:
        signal = signal_from_rules(row, overrides)
    except SimulationRefused as exc:
        return SimOutcome(None, None, None, None, False, str(exc))
    saved_hash = (signal.requested_rules or {}).get("engine_sha256")
    if saved_hash is not None and saved_hash != engine_hash():
        return SimOutcome(
            None, None, None, None, False,
            "engine_sha256 changed: this trade cannot be replayed under today's ladder",
        )

    candles = [_candle(bars, i) for i in range(0, decision_idx + 1)]
    store = _StoreShim(candles)
    signal.signal_bar_timestamp = candles[decision_idx].timestamp

    account = PaperAccount(
        market=market, txn_cost_pct=txn_cost_pct, slippage_pct=0.0,
    )
    account.assume_session_open = True
    ok, reason = account.queue_position(signal, candles[decision_idx], store)
    if not ok:
        return SimOutcome(None, None, None, None, False, reason)

    held = 0
    end = len(bars) if max_bars is None else min(len(bars), entry_idx + int(max_bars))
    try:
        for idx in range(entry_idx, end):
            candle = _candle(bars, idx)
            if account.pending_entries:
                account.fill_pending(signal.symbol, signal.timeframe, candle, store)
            closed = account.on_bar(signal.symbol, candle, signal.timeframe, True)
            if closed:
                trade = closed[0]
                held = int(trade.exit_bar_idx) - int(trade.entry_bar_idx)
                return SimOutcome(
                    r=trade_r_multiple(trade, trade.exit_price),
                    exit_reason=trade.exit_reason,
                    exit_price=trade.exit_price,
                    hold_bars=held,
                    filled=True,
                )
            held = idx - entry_idx + 1
    except Exception as exc:  # an engine refusal is a result, not a crash
        return SimOutcome(None, None, None, None, False, f"{type(exc).__name__}: {exc}")
    return SimOutcome(None, None, None, held, False, "still open at the end of the bars")


def calibrate(
    book: dict,
    provider: BarsProvider,
    *,
    limit: int | None = None,
) -> dict[str, Any]:
    """Replay the shipped rules and require per-trade r + reason reproduction."""
    rows_out: list[dict[str, Any]] = []
    matched = 0
    attempted = 0
    missing_bars: list[str] = []
    trades = list(book.get("closed_trades") or [])
    if limit is not None:
        trades = trades[: int(limit)]
    for trade in trades:
        symbol = str(trade.get("symbol") or "").upper()
        bars = provider.get(symbol)
        if bars is None:
            missing_bars.append(symbol)
            continue
        attempted += 1
        outcome = simulate(trade, bars, market=str(book.get("market") or "us"))
        actual_r = trade.get("r")
        same = (
            outcome.error is None
            and actual_r is not None
            and outcome.r is not None
            and abs(float(outcome.r) - float(actual_r)) <= R_MATCH_TOLERANCE
            and outcome.exit_reason == trade.get("exit_reason")
        )
        matched += 1 if same else 0
        rows_out.append({
            "symbol": symbol,
            "pattern": trade.get("pattern"),
            "sim_r": None if outcome.r is None else round(float(outcome.r), 4),
            "actual_r": actual_r,
            "sim_reason": outcome.exit_reason,
            "actual_reason": trade.get("exit_reason"),
            "verdict": "OK" if same else "DIFF",
            "error": outcome.error,
        })
    return {
        "attempted": attempted,
        "reproduced": matched,
        "missing_bars": sorted(set(missing_bars)),
        "rows": rows_out,
        "calibrated": attempted > 0 and matched == attempted,
    }


def simulate_rows(
    rows: Iterable[dict],
    provider: BarsProvider,
    *,
    overrides: dict[str, Any] | None = None,
    market: str = "us",
    skip: set[str] | None = None,
) -> dict[str, Any]:
    """Replay a cohort of log/export rows under one rule set. Never guesses."""
    skip = skip or set()
    outcomes: list[float] = []
    reasons: dict[str, int] = {}
    skipped: dict[str, int] = {}
    for row in rows:
        symbol = str(row.get("symbol") or "").upper()
        if symbol in skip:
            skipped["symbol_excluded"] = skipped.get("symbol_excluded", 0) + 1
            continue
        bars = provider.get(symbol)
        if bars is None:
            skipped["no_bars"] = skipped.get("no_bars", 0) + 1
            continue
        try:
            outcome = simulate(row, bars, overrides=overrides, market=market)
        except SimulationRefused as exc:
            key = str(exc)[:40]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        if outcome.error is not None or outcome.r is None:
            key = (outcome.error or "no r")[:60]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        outcomes.append(float(outcome.r))
        reason = outcome.exit_reason or "unknown"
        reasons[reason] = reasons.get(reason, 0) + 1
    return {
        "n": len(outcomes),
        "mean_r": _mean(outcomes),
        "sd_r": _stdev(outcomes),
        "sum_r": round(sum(outcomes), 4) if outcomes else None,
        "exit_reasons": reasons,
        "skipped": skipped,
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _stdev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    return round((sum((v - mean) ** 2 for v in values) / (len(values) - 1)) ** 0.5, 4)
