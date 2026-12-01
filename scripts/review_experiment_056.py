"""Compare experiment 056's long rules and register a forward sample.

Run from the repo root with .venv/bin/python -m scripts.review_experiment_056.
Use --help for the evaluation windows. The SQLite connection is read-only.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from analysis import experiment_portfolio
from core.experiments.contracts import BatchRequest
from core.experiments.history import shift_session
from core.experiments.service import _empty_summary, _engine_hash, _merge, _present
from core.experiments.store import unpacked
from core.independent_experiments import exp_056_rolling_z as experiment
from core.independent_experiments.contracts import Execution, FrozenStream, RunInputs
from core.independent_experiments.history import cash_bounds
from core.independent_experiments.output import file_digest, result
from core.independent_experiments.z_math import rolling_scores

AMCOR_SPLIT = date(2026, 1, 15)
EXPOSURE_METRICS = (
    "trade_count", "open_count", "win_rate", "profit_factor", "expectancy",
    "realized_pnl", "net_pnl", "max_drawdown_cash", "peak_committed_basis",
)
TREND = "z-trend"
REVERSION = "z-reversion-long"
US_ZONE = ZoneInfo("America/New_York")
RULES = {"trend_plus_one": ("baseline", TREND), "trend_zero": ("zero_exit", TREND),
         "long_reversion": ("baseline", REVERSION)}


class Comparison:
    def __init__(self) -> None:
        self.summaries = {rule: _empty_summary({"kind": "trades"}) for rule in ("baseline", "zero_exit")}
        self.events = {name: [] for name in RULES}
        self.marks: dict[int, dict[str, float]] = {}

    def add(self, symbol: str, stream: FrozenStream, request: BatchRequest, start: date, end: date) -> None:
        for bar in stream.through(end, US_ZONE.key).bars:
            if start <= bar.session_date:
                self.marks.setdefault(bar.available_at, {})[symbol] = bar.close
        for rule, exit_z in (("baseline", 1.0), ("zero_exit", 0.0)):
            output = evaluate(symbol, stream, request, start, end, exit_z)
            _merge(self.summaries[rule], output)
            for name, (replay, variant) in RULES.items():
                if replay == rule:
                    experiment_portfolio._collect_intraday_events(output, {variant: self.events[name]})

    def report(self, request: BatchRequest, start: date, end: date) -> dict:
        variants = {rule: _present(summary, request)["variants"] for rule, summary in self.summaries.items()}
        for key in ("trade_count", "wins", "realized_pnl"):
            if variants["baseline"][REVERSION][key] != variants["zero_exit"][REVERSION][key]:
                raise ValueError("Changing trend exits affected the independent reversion book")
        return {"start": str(start), "end": str(end), **{
            name: {**{metric: variants[rule][variant][metric] for metric in EXPOSURE_METRICS},
                   "cash_limited": experiment_portfolio._allocate_events(self.events[name], request, marks=self.marks)}
            for name, (rule, variant) in RULES.items()
        }}


def saved_batch(db: sqlite3.Connection, batch: str) -> tuple[BatchRequest, dict, date]:
    row = db.execute("SELECT request, progress, state FROM batches WHERE id=?", (batch,)).fetchone()
    if not row or row[2] != "completed":
        raise ValueError("The comparison requires a completed batch")
    request = BatchRequest.model_validate(unpacked(row[0]))
    if request.market != "us" or request.short_policy != "exclude":
        raise ValueError("This comparison expects a US long-only batch")
    progress = unpacked(row[1])
    return request, progress, date.fromisoformat(progress["effective_last_session"])


def streams_for(db: sqlite3.Connection, batch: str):
    return db.execute(
        "SELECT intraday.symbol, intraday.payload, daily.payload FROM experiment_streams intraday "
        "LEFT JOIN experiment_streams daily ON daily.batch=intraday.batch AND daily.symbol=intraday.symbol "
        "AND daily.interval='1d' WHERE intraday.batch=? AND intraday.interval='4h' ORDER BY intraday.symbol",
        (batch,),
    )


def check_price_basis(
    symbol: str, intraday: FrozenStream, daily: FrozenStream,
) -> tuple[FrozenStream, dict | None]:
    """Align the confirmed AMCR split and require comparable session opens."""
    daily_open = {bar.session_date: bar.open for bar in daily.bars}
    matched = sum(bar.session_date in daily_open for bar in intraday.bars)
    if not intraday.bars or matched / len(intraday.bars) < 0.95:
        return intraday, {"reason": "under 95% daily-open coverage", "matched": matched,
                          "intraday_bars": len(intraday.bars)}
    if symbol == "AMCR":
        # Daily prices in the target batch already include Amcor's 1-for-5 split.
        # Match the fixed ratio on each side before touching the frozen 4h prices.
        pre_split = [bar for bar in intraday.bars if bar.session_date < AMCOR_SPLIT]
        post_split = [bar for bar in intraday.bars if bar.session_date >= AMCOR_SPLIT]
        if (not pre_split or not post_split or pre_split[-1].session_date not in daily_open
                or post_split[0].session_date != AMCOR_SPLIT or AMCOR_SPLIT not in daily_open):
            return intraday, {"reason": "AMCR split is outside overlapping history"}
        if not all(_same_open(bar.open * 5, daily_open[bar.session_date]) for bar in pre_split
                   if bar.session_date in daily_open):
            return intraday, {"reason": "AMCR pre-split price basis could not be confirmed"}
        intraday = intraday.model_copy(update={"bars": tuple(
            bar.model_copy(update={"open": 5 * bar.open, "high": 5 * bar.high,
                                   "low": 5 * bar.low, "close": 5 * bar.close,
                                   "volume": bar.volume / 5})
            for bar in pre_split
        ) + tuple(post_split)})

    for bar in intraday.bars:
        reference = daily_open.get(bar.session_date)
        if reference is not None and not _same_open(bar.open, reference):
            return intraday, {"reason": "price basis mismatch",
                              "session": str(bar.session_date), "4h_open": bar.open, "daily_open": reference}
    return intraday, None


def _same_open(price: float, reference: float) -> bool:
    return abs(price - reference) <= max(0.02, reference * 0.02)


def comparison_code() -> dict:
    return {"engine": _engine_hash(), "runner": file_digest(__file__),
            "cash_allocator": file_digest(experiment_portfolio.__file__)}


def freeze(db: sqlite3.Connection, seed_batch: str, sessions: int, *, now: datetime) -> dict:
    """Choose the forward universe from history already frozen at registration."""
    if sessions < 1:
        raise ValueError("The forward sample must contain at least one session")
    request, progress, cutoff = saved_batch(db, seed_batch)
    start = shift_session("us", now.astimezone(US_ZONE).date(), 1)
    if cutoff >= start:
        raise ValueError("Seed data overlaps the forward sample")
    end = shift_session("us", start, sessions - 1)
    symbols = []
    exclusions = {}
    for symbol, intraday, daily in streams_for(db, seed_batch):
        if not daily:
            exclusions[symbol] = "missing daily reference"
            continue
        stream, issue = check_price_basis(
            symbol, FrozenStream.model_validate(unpacked(intraday)).through(cutoff, US_ZONE.key),
            FrozenStream.model_validate(unpacked(daily)).through(cutoff, US_ZONE.key),
        )
        if issue:
            exclusions[symbol] = issue["reason"]
        elif len(stream.bars) < experiment.PRESETS["baseline"].lookback:
            exclusions[symbol] = "fewer than 50 completed warm-up bars"
        else:
            symbols.append(symbol)
    if not symbols:
        raise ValueError("No symbols passed the seed coverage and price-basis checks")
    future_request = request.model_dump(mode="json")
    future_request.update(start_date=str(start), end_date=str(end), holdout_start=None, n_symbols=None,
                          symbols=symbols, source_ids=[experiment.SOURCE_ID], revision=None, history_batch_id=None,
                          initial_capital=100_000, end_policy="keep-open",
                          idempotency_key=f"056-forward-{now:%Y%m%dT%H%M%S}")
    return {"version": 1, "registered_at": now.isoformat(), "seed_batch": seed_batch,
            "seed_dataset_sha256": progress["dataset_sha256"], "seed_through": str(cutoff),
            "sessions": sessions, "code": comparison_code(), "settings": asdict(experiment.PRESETS["baseline"]),
            "variants": list(RULES), "primary_metric": "cash_limited.ending_equity",
            "admission": "decision timestamp then alphabetical symbol; one account per variant",
            "excluded_at_registration": exclusions, "batch_request": future_request}


def forward_review(db: sqlite3.Connection, batch: str, plan: dict, *, now: datetime) -> dict:
    """Hold the registered universe and rules fixed while consuming the new tape."""
    if plan["version"] != 1 or plan["code"] != comparison_code():
        raise ValueError("Forward review requires the exact registered code")
    expected = BatchRequest.model_validate(plan["batch_request"])
    start, end = expected.start_date, expected.end_date
    if now.timestamp() < cash_bounds("us", end)[1]:
        raise ValueError(f"The registered sample ends after the US session closes on {end}")
    request, progress, through = saved_batch(db, batch)
    # The idempotency key identifies a submission and does not affect execution.
    if request.model_dump(exclude={"idempotency_key"}) != expected.model_dump(exclude={"idempotency_key"}):
        raise ValueError("The saved batch request must match the registered dates, symbols and execution")
    if through != end:
        raise ValueError(f"The saved batch covers through {through}, expected {end}")
    _, seed_progress, cutoff = saved_batch(db, plan["seed_batch"])
    if seed_progress["dataset_sha256"] != plan["seed_dataset_sha256"] or str(cutoff) != plan["seed_through"]:
        raise ValueError("The frozen seed data changed")

    chosen = set(expected.symbols)
    seed_rows = {symbol: (intraday, daily) for symbol, intraday, daily in streams_for(db, plan["seed_batch"])
                 if symbol in chosen}
    forward_rows = {symbol: (intraday, daily) for symbol, intraday, daily in streams_for(db, batch)
                    if symbol in chosen}
    comparison = Comparison()
    incomplete = {}
    for symbol in expected.symbols:
        seed_intraday, seed_daily = seed_rows[symbol]
        prefix, issue = check_price_basis(
            symbol, FrozenStream.model_validate(unpacked(seed_intraday)).through(cutoff, US_ZONE.key),
            FrozenStream.model_validate(unpacked(seed_daily)).through(cutoff, US_ZONE.key),
        )
        if issue:
            raise ValueError(f"Frozen warm-up could not be reproduced for {symbol}")
        if symbol not in forward_rows:
            incomplete[symbol] = "missing forward stream"
            continue
        intraday, daily = forward_rows[symbol]
        stream = FrozenStream.model_validate(unpacked(intraday)).through(end, US_ZONE.key)
        new_bars = tuple(bar for bar in stream.bars if bar.session_date > cutoff)
        overlap = {bar.session_date: bar.open for bar in stream.bars if bar.session_date <= cutoff}
        if any(not _same_open(bar.open, overlap[bar.session_date])
               for bar in prefix.bars[-50:] if bar.session_date in overlap):
            raise ValueError(f"Forward and frozen warm-up prices disagree for {symbol}")
        daily_open = {bar.session_date: bar.open for bar in FrozenStream.model_validate(unpacked(daily)).bars} if daily else {}
        for bar in new_bars:
            reference = daily_open.get(bar.session_date)
            if reference is None or not _same_open(bar.open, reference):
                raise ValueError(f"Unverified price basis for {symbol} on {bar.session_date}")
        if not any(start <= bar.session_date for bar in new_bars):
            incomplete[symbol] = "no bars in the registered sample"
            continue
        combined = FrozenStream(interval="4h", bars=prefix.bars + new_bars)
        comparison.add(symbol, combined, request, start, end)
    if not comparison.marks:
        raise ValueError("No frozen symbols have forward data")
    return {"plan": plan, "batch": batch, "dataset_sha256": progress["dataset_sha256"],
            "missing_forward_data": incomplete, "results": comparison.report(request, start, end)}


def evaluate(
    symbol: str, stream: FrozenStream, request: BatchRequest, start: date, end: date, exit_z: float,
) -> dict:
    inputs = RunInputs(market="us", symbol=symbol, session_tz="America/New_York", calendar="us-cash-v1",
                       start_date=start, end_date=end, effective_daily_end=end,
                       streams=(stream.through(end, "America/New_York"),), execution=Execution.model_validate(
                           request.model_dump(include=set(Execution.model_fields))))
    settings = experiment.PRESETS["baseline"]
    cancelled = lambda: False
    primary = rolling_scores(inputs.stream("4h").bars, settings, cancelled)
    output = result(inputs, experiment.SOURCE, ("4h",), (), ())
    experiment._trade_rules(inputs, output, primary, [], settings, cancelled, trend_exit_z=exit_z)
    return output


def review(database: Path, batch: str, earlier_start: date, later_start: date) -> dict:
    with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        request, progress, end = saved_batch(db, batch)
        if not earlier_start < request.start_date < later_start < end:
            raise ValueError("Comparison starts must bracket the original start and precede its end")
        windows = {
            "earlier_period": (earlier_start, request.start_date - timedelta(days=1)),
            "original_period": (request.start_date, end),
            "later_period": (later_start, end),
        }
        comparisons = {window: Comparison() for window in windows}
        exclusions = {}
        included = []
        rows = db.execute(
            "SELECT r.symbol, intraday.payload, daily.payload FROM results r "
            "LEFT JOIN experiment_streams intraday ON intraday.batch=r.batch AND intraday.symbol=r.symbol "
            "AND intraday.interval='4h' "
            "LEFT JOIN experiment_streams daily ON daily.batch=r.batch AND daily.symbol=r.symbol "
            "AND daily.interval='1d' WHERE r.batch=? AND r.source=? ORDER BY r.symbol",
            (batch, experiment.SOURCE_ID),
        )
        for symbol, intraday, daily in rows:
            if not intraday or not daily:
                exclusions[symbol] = {"reason": "missing saved stream"}
                continue
            stream, issue = check_price_basis(symbol, FrozenStream.model_validate(unpacked(intraday)),
                                              FrozenStream.model_validate(unpacked(daily)))
            if issue:
                exclusions[symbol] = issue
            elif sum(bar.session_date < earlier_start for bar in stream.bars) < experiment.PRESETS["baseline"].lookback:
                exclusions[symbol] = {"reason": "fewer than 50 bars before earlier period"}
            elif not all(any(start <= bar.session_date <= end for bar in stream.bars) for start, end in windows.values()):
                exclusions[symbol] = {"reason": "missing bars in a comparison window"}
            else:
                included.append(symbol)
                for window, (start, end) in windows.items():
                    comparisons[window].add(symbol, stream, request, start, end)
    if not included:
        raise ValueError("No symbols passed the price-basis and coverage checks")

    results = {window: comparisons[window].report(request, start, end) for window, (start, end) in windows.items()}

    return {"source": experiment.SOURCE_ID, "batch": batch, "dataset_sha256": progress["dataset_sha256"],
            "rules": experiment.SOURCE,
            "included_symbols": included, "excluded_symbols": exclusions,
            "exclusion_counts": dict(Counter(issue["reason"] for issue in exclusions.values())),
            "confirmed_split_adjustments": [{"symbol": "AMCR", "first_adjusted_session": str(AMCOR_SPLIT),
                                             "pre_split_price_multiplier": 5}] if "AMCR" in included else [],
            "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    parser.add_argument("--earlier-start", type=date.fromisoformat)
    parser.add_argument("--later-start", type=date.fromisoformat)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", type=Path, help="Write a new forward plan using this batch as the seed")
    mode.add_argument("--forward-plan", type=Path, help="Evaluate a completed batch against a frozen plan")
    parser.add_argument("--forward-sessions", type=int, default=60)
    parser.add_argument("--database", type=Path, default=Path("logs/experiments/experiments.sqlite3"))
    args = parser.parse_args()
    if args.freeze or args.forward_plan:
        if args.earlier_start or args.later_start:
            parser.error("Historical windows apply only to the retrospective review")
        now = datetime.now(timezone.utc)
        with sqlite3.connect(f"{args.database.resolve().as_uri()}?mode=ro", uri=True) as db:
            db.execute("PRAGMA query_only=ON")
            if args.freeze:
                plan = freeze(db, args.batch, args.forward_sessions, now=now)
                with args.freeze.open("x", encoding="utf-8") as handle:
                    json.dump(plan, handle, indent=2)
                    handle.write("\n")
                print(args.freeze)
                return
            output = forward_review(db, args.batch, json.loads(args.forward_plan.read_text()), now=now)
    else:
        if not args.earlier_start or not args.later_start:
            parser.error("The retrospective review requires --earlier-start and --later-start")
        output = review(args.database, args.batch, args.earlier_start, args.later_start)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
