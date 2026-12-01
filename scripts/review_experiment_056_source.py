"""Register and score a source-focused, point-in-time experiment 056 comparison."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3

from analysis import experiment_portfolio
from core.experiments.contracts import BatchRequest
from core.experiments.history import shift_session
from core.experiments.replay import fee_rate
from core.experiments.service import _empty_summary, _merge, _present
from core.experiments.store import unpacked
from core.independent_experiments import exp_056_rolling_z as source
from core.independent_experiments.contracts import Execution, ExperimentOutput, FrozenStream, RunInputs
from core.independent_experiments.execution import replay_intraday, trade_panel
from core.independent_experiments.history import cash_bounds
from core.independent_experiments.output import file_digest, result
from core.independent_experiments.z_math import ZPoint, rolling_scores
from scripts.review_experiment_056 import EXPOSURE_METRICS, US_ZONE, comparison_code, saved_batch

ETF_SYMBOLS = ("SPY", "QQQ")
TREND = ("trend-baseline", "trend-confirmed")
REVERSION = {
    "reversion-baseline-long": (2.0, 1),
    "reversion-baseline-short": (2.0, -1),
    "reversion-lesson-long": (1.6, 1),
    "reversion-lesson-short": (1.6, -1),
}
LONG_BOOKS = (*TREND, "reversion-baseline-long", "reversion-lesson-long")
BOOKS = (*TREND, *REVERSION)


class StudyExecution(Execution):
    borrow_rate: float


@dataclass(frozen=True)
class Locate:
    known_at: int
    expires_at: int
    available_shares: int
    annual_rate: float


class BorrowTape:
    def __init__(self, records: list[Locate]):
        self.records = sorted(records, key=lambda row: row.known_at)
        self.times = [row.known_at for row in self.records]
        if len(set(self.times)) != len(self.times):
            raise ValueError("Borrow snapshots must have distinct timestamps per symbol")

    def at(self, decision: int, next_open: int, shares: int, rate_cap: float) -> Locate | None:
        index = bisect_right(self.times, decision) - 1
        if index >= 0:
            row = self.records[index]
            if row.expires_at > next_open and row.available_shares >= shares > 0 and row.annual_rate <= rate_cap:
                return row
        return None


def read_locates(path: Path | None) -> dict[str, BorrowTape]:
    records = {symbol: [] for symbol in ETF_SYMBOLS}
    if path is not None:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle)
            fields = {"symbol", "known_at", "expires_at", "available_shares", "annual_rate"}
            if not fields.issubset(rows.fieldnames or []):
                raise ValueError("Borrow CSV requires symbol, known_at, expires_at, available_shares, annual_rate")
            for row in rows:
                symbol = row["symbol"].upper()
                if symbol not in records:
                    raise ValueError(f"Unexpected borrow symbol {symbol}")
                locate = Locate(int(row["known_at"]), int(row["expires_at"]), int(row["available_shares"]),
                                float(row["annual_rate"]))
                if not (0 < locate.known_at < locate.expires_at and locate.available_shares >= 0
                        and math.isfinite(locate.annual_rate) and 0 <= locate.annual_rate <= 5):
                    raise ValueError(f"Invalid borrow record for {symbol}")
                records[symbol].append(locate)
    return {symbol: BorrowTape(rows) for symbol, rows in records.items()}


def confirmation(point: ZPoint, hourly: list[ZPoint], times: list[int], threshold: float) -> dict | None:
    """Join only to the last completed 1h reading available at the 4h decision."""
    index = bisect_right(times, point.bar.available_at) - 1
    if index < 0 or not point.ready or point.z <= threshold:
        return None
    hour = hourly[index]
    if not hour.ready or hour.z <= threshold or hour.bar.session_date != point.bar.session_date:
        return None
    return {"z_1h": hour.z, "1h_first_known_at": hour.bar.available_at, "extreme_z": threshold}


def evaluate(inputs: RunInputs, request: BatchRequest, locates: BorrowTape | None, *,
             include_trend: bool, include_etf: bool) -> tuple[ExperimentOutput, Counter[str]]:
    settings = source.PRESETS["baseline"]
    primary = rolling_scores(inputs.stream("4h").bars, settings, lambda: False)
    hourly = rolling_scores(inputs.stream("1h").bars, settings, lambda: False) if include_trend else []
    times = [point.bar.available_at for point in hourly]
    names = (*TREND, *REVERSION) if include_trend and include_etf else TREND if include_trend else tuple(REVERSION)
    entries = {name: {} for name in names}
    exits = {name: {} for name in names}
    blocked = Counter()
    streak = 0
    previous = dict.fromkeys(REVERSION, False)
    for point in primary:
        if not point.ready:
            continue
        bar, z, momentum = point.bar, point.z, point.momentum or 0
        at = bar.opened_at
        included = inputs.includes(bar)
        trend_strength = z > 1 and momentum > 0
        streak = streak + 1 if trend_strength else 0
        if include_trend and included:
            if streak == 3:
                reading = {**point.readings(), "bars_above_one": streak}
                entries[TREND[0]][at] = (1, reading)
                aligned = confirmation(point, hourly, times, settings.extreme)
                if aligned is not None:
                    entries[TREND[1]][at] = (1, {**reading, **aligned})
            if z <= 1:
                for name in TREND:
                    exits[name][at] = point.readings()
        if not include_etf:
            continue
        for name, (extreme, side) in REVERSION.items():
            qualifies = -2.5 < side * z < -extreme and side * momentum > 0
            if included and qualifies and not previous[name]:
                reading = {**point.readings(), "objective_z": 0.0, "adverse_z": -side * 2.5}
                if side > 0:
                    entries[name][at] = (side, reading)
                else:
                    next_open, _ = cash_bounds("us", shift_session("us", bar.session_date, 1))
                    cost = fee_rate(request, bar.session_date, buy=False)
                    price = bar.close * (1 - request.slippage_pct)
                    shares = math.floor(request.position_notional / (price * (1 + cost)))
                    locate = locates.at(bar.available_at, next_open, shares, request.borrow_rate) if locates else None
                    if locate is None:
                        blocked[name] += 1
                    else:
                        entries[name][at] = (side, {**reading, "borrow_known_at": locate.known_at,
                                                    "borrow_expires_at": locate.expires_at,
                                                    "borrow_annual_rate": request.borrow_rate})
            if included and (side * z >= 0 or side * z <= -2.5):
                objective = side * z >= 0
                exits[name][at] = {**point.readings(), "z_exit": "zero-objective" if objective else "adverse-boundary",
                                   "trigger_z": 0.0 if objective else -side * 2.5}
            previous[name] = qualifies

    output = result(inputs, source.SOURCE, ("4h", "1h") if include_trend else ("4h",), (), ())
    bars = tuple(point.bar for point in primary)
    panels = [trade_panel(name, bars, entries[name], exits=exits[name], warmup=settings.lookback - 1, hold_sessions=20)
              for name in names]
    replay_intraday(inputs, output, bars, panels, cancelled=lambda: False)
    return output, blocked


def fingerprint() -> dict:
    return {**comparison_code(), "source_study": file_digest(__file__)}


def register(prior: dict, sessions: int, *, now: datetime) -> dict:
    if sessions < 1:
        raise ValueError("The forward sample must contain at least one session")
    base = BatchRequest.model_validate(prior["batch_request"])
    start = shift_session("us", max(now.astimezone(US_ZONE).date(), base.end_date), 1)
    end = shift_session("us", start, sessions - 1)
    trend_symbols = sorted(base.symbols)
    if not trend_symbols:
        raise ValueError("The prior plan must specify the trend universe")
    payload = base.model_dump(mode="json")
    payload.update(start_date=str(start), end_date=str(end), symbols=sorted(set(trend_symbols) | set(ETF_SYMBOLS)),
                   source_ids=[source.SOURCE_ID], n_symbols=None, holdout_start=None,
                   short_policy="exclude", idempotency_key=f"056-source-{now:%Y%m%dT%H%M%S}")
    request = BatchRequest.model_validate(payload)
    return {"version": 1, "registered_at": now.isoformat(), "code": fingerprint(), "sessions": sessions,
            "trend_symbols": trend_symbols, "etf_symbols": list(ETF_SYMBOLS), "variants": list(BOOKS),
            "rules": {"lookback": 50, "ema": 3, "trend_entry_closes": 3, "trend_entry_z": 1.0,
                      "trend_exit_z": 1.0, "trend_confirmation_z": 2.0, "trend_confirmation_same_session": True,
                      "reversion_baseline_z": 2.0, "reversion_lesson_z": 1.6, "reversion_target_z": 0.0,
                      "reversion_adverse_abs_z": 2.5, "max_hold_sessions": 20, "next_open_fill": True},
            "primary_metric": "after-cost closed-trade win rate", "batch_request": request.model_dump(mode="json")}


def score(db: sqlite3.Connection, batch: str, plan: dict, borrow: dict[str, BorrowTape], *, now: datetime) -> dict:
    if plan["version"] != 1 or plan["code"] != fingerprint():
        raise ValueError("Scoring requires the registered study code")
    expected = BatchRequest.model_validate(plan["batch_request"])
    start, end = expected.start_date, expected.end_date
    if now.timestamp() < cash_bounds("us", end)[1]:
        raise ValueError(f"The registered sample ends after the US session closes on {end}")
    request, progress, through = saved_batch(db, batch)
    if (through != end or request.model_dump(exclude={"idempotency_key"}) !=
            expected.model_dump(exclude={"idempotency_key"})):
        raise ValueError("The saved batch must match the registered dates, universe and execution settings")
    execution_fields = request.model_dump(include=set(StudyExecution.model_fields))
    summary = _empty_summary({"kind": "trades"})
    cash_events = {name: [] for name in LONG_BOOKS}
    marks = {}
    coverage = {}
    blocked = Counter()
    trend_universe = set(plan["trend_symbols"])
    for symbol in request.symbols:
        streams = {
            interval: FrozenStream.model_validate(unpacked(payload)).through(end, US_ZONE.key)
            for interval, payload in db.execute(
                "SELECT interval, payload FROM experiment_streams WHERE batch=? AND symbol=? AND interval IN ('4h','1h')",
                (batch, symbol),
            )
        }
        coverage[symbol] = {interval: {
            "warmup": sum(bar.session_date < start for bar in stream.bars),
            "sample_bars": sum(bar.session_date >= start for bar in stream.bars),
        } for interval, stream in streams.items()}
        primary = streams.get("4h")
        if not primary or not coverage[symbol]["4h"]["sample_bars"]:
            continue
        for bar in primary.bars:
            if bar.session_date >= start:
                marks.setdefault(bar.available_at, {})[symbol] = bar.close
        inputs = RunInputs(symbol=symbol, market="us", session_tz=US_ZONE.key, calendar="us-cash-v1",
                           sample="holdout", start_date=start, end_date=end, effective_daily_end=end,
                           streams=tuple(streams.values()),
                           execution=StudyExecution(**{**execution_fields, "short_policy": "assume-borrow"}))
        output, denied = evaluate(inputs, request, borrow.get(symbol), include_trend=symbol in trend_universe,
                                  include_etf=symbol in ETF_SYMBOLS)
        blocked.update(denied)
        _merge(summary, output)
        experiment_portfolio._collect_intraday_events(output, cash_events)
    if not marks:
        raise ValueError("The registered universe has no 4h sample data")
    variants = _present(summary, request)["variants"]
    results = {}
    for name in BOOKS:
        if name not in variants:
            results[name] = {"status": "no-evaluable-data"}
            continue
        values = variants[name]
        results[name] = {key: values[key] for key in (*EXPOSURE_METRICS, "wins", "borrow_fees")}
        if name in cash_events:
            results[name]["cash_limited"] = experiment_portfolio._allocate_events(cash_events[name], request, marks=marks)
        else:
            results[name]["borrow_blocked_candidates"] = blocked[name]
            if not any(tape.records for tape in borrow.values()):
                results[name]["status"] = "borrow-data-unavailable"
            elif blocked[name] and not values["signal_count"]:
                results[name]["status"] = "no-eligible-borrow"
    return {"batch": batch, "dataset_sha256": progress["dataset_sha256"], "plan": plan, "coverage": coverage,
            "borrow_records": {symbol: len(tape.records) for symbol, tape in borrow.items()}, "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze-from", type=Path, help="Register a new plan using the earlier 056 plan's trend universe")
    mode.add_argument("--batch", help="Score a saved batch after the final registered session")
    parser.add_argument("--sessions", type=int, default=120)
    parser.add_argument("--borrow-csv", type=Path)
    parser.add_argument("--database", type=Path, default=Path("logs/experiments/experiments.sqlite3"))
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.freeze_from:
        if args.borrow_csv:
            parser.error("Borrow records are supplied when scoring")
        plan = register(json.loads(args.freeze_from.read_text()), args.sessions, now=now)
        with args.plan.open("x", encoding="utf-8") as handle:
            json.dump(plan, handle, indent=2)
            handle.write("\n")
        print(args.plan)
        return
    plan = json.loads(args.plan.read_text())
    with sqlite3.connect(f"{args.database.resolve().as_uri()}?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        outcome = score(db, args.batch, plan, read_locates(args.borrow_csv), now=now)
    if args.borrow_csv:
        outcome["borrow_sha256"] = file_digest(args.borrow_csv)
    print(json.dumps(outcome, indent=2))


if __name__ == "__main__":
    main()
