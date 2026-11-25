"""Bounded mixed-source scheduling with coordinator-only result persistence."""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date, timedelta
from threading import Event
from time import time
from typing import Callable, Iterator

from core.experiments.contracts import BatchRequest
from core.experiments.history import frame
from core.experiments.replay import Cancelled, DailyTape, replay
from core.experiments.scan_worker import prepare_history
from core.experiments.store import Conflict, ExperimentStore
from core.independent_experiments.contracts import FrozenStream, Interval
from core.independent_experiments.history import daily_stream


@dataclass
class SymbolResult:
    index: int
    symbol: str
    history_error: str | None
    records: dict[str, dict] = field(default_factory=dict)


def run_ordinary(rows: list[dict], symbol: str, sources: list[dict], request: BatchRequest,
                 effective_session: date, cancelled: Callable[[], bool]) -> dict[str, dict]:
    """Replay ordinary folders on worker-owned daily arrays."""
    daily = frame(rows)
    tape = DailyTape.prepare(daily, request.market)
    found = {}
    for source in sources:
        if cancelled():
            raise Cancelled()
        identity = source["id"]
        if source.get("symbols") and symbol not in source["symbols"]:
            found[identity] = {"skip": True}
            continue
        try:
            output = replay(source["number"], symbol, daily, request, tape=tape,
                            specification=source.get("rule_spec"), revision=source.get("revision"),
                            effective_session=effective_session, cancel=cancelled)
        except Cancelled:
            raise
        except Exception as exc:
            found[identity] = {"error": f"{type(exc).__name__}: {exc}"}
        else:
            found[identity] = {"result": output}
    return found


def mixed_jobs(store: ExperimentStore, batch_id: str, request: BatchRequest, active: list[dict],
               symbols: list[str], *, loader, stream_loader, progress: dict, frozen: dict | None,
               dataset_hash, stopped: Event, ordinary_workers: int, failures: set[str],
               native_runner, data_error) -> Iterator[SymbolResult]:
    """Load each symbol once. Yield completed symbols in manifest/universe order."""
    from core.independent_experiments.invocation import PartialInvocation

    native_sources = [source for source in active if "native" in source]
    ordinary_sources = [source for source in active if "native" not in source]
    requirements = tuple(sorted({interval for source in native_sources
                                 for interval in source["native"]["requirements"]}))
    effective = date.fromisoformat(progress["effective_last_session"])
    closed = date.fromisoformat(progress["history_closed_through"])
    warmup_start = request.start_date - timedelta(days=min(370, request.start_date.toordinal()-1))
    now = int(time())
    progress["stream_digests"] = {}

    def guard() -> None:
        if stopped.is_set() or store.cancelled(batch_id):
            stopped.set()
            raise Cancelled()

    def streams_for(symbol: str, rows: list[dict] | None) -> dict[Interval, FrozenStream]:
        if frozen is None:
            snapshots = stream_loader(symbol, request.market, requirements, rows=rows, start=warmup_start,
                                      end=request.end_date, now=now)
            supplied = {stream.interval: stream for stream in snapshots}
        else:
            supplied = {}
            previous = progress["frozen_inputs_batch_id"]
            saved = frozen["progress"].get("stream_digests", {}).get(symbol, {})
            for interval in requirements:
                if interval in saved:
                    supplied[interval] = store.frozen_stream(previous, symbol, interval,
                                                             expected_digest=saved[interval])
                elif interval == "1d":
                    supplied[interval] = daily_stream(rows or [], request.market)
        return {interval: supplied.get(interval) or FrozenStream(
            interval=interval, reason=f"No frozen {interval} history for {symbol}")
                for interval in requirements}

    def queue():
        for index, symbol in enumerate(symbols):
            guard()
            if frozen:
                rows, issues = store.frozen_symbol(progress["frozen_inputs_batch_id"], symbol,
                                                   frozen["digests"].get(symbol))
                error = frozen["errors"].get(symbol)
            else:
                prepared = prepare_history(loader, symbol, request.market, request.end_date, closed_through=closed)
                rows, issues = prepared["rows"], prepared["issues"]
                error = data_error(prepared["error"]) if prepared["error"] else None
            guard()
            if issues:
                store.save_quarantine(batch_id, symbol, issues)
                progress["quarantined_rows"] += len(issues)
            if error:
                progress["data_errors"].append({"symbol": symbol, "reason": error})
            if rows is not None:
                digest = store.dataset(batch_id, symbol, rows)
                dataset_hash.update(f"{symbol}:{digest}\n".encode())
            try:
                snapshots = streams_for(symbol, rows)
            except Cancelled:
                raise
            except Exception:
                if frozen:
                    raise
                snapshots = {interval: FrozenStream(interval=interval, reason=f"{interval} history load failed for {symbol}")
                             for interval in requirements}
                if "1d" in requirements:
                    snapshots["1d"] = daily_stream(rows or [], request.market)
            guard()
            try:
                progress["stream_digests"][symbol] = {
                    interval: store.save_stream(batch_id, symbol, stream)
                    for interval, stream in snapshots.items()
                }
            except Conflict:
                guard()
                raise
            item = SymbolResult(index, symbol, error)
            native = [source for source in native_sources if source["id"] not in failures]
            ordinary = [source for source in ordinary_sources if source["id"] not in failures]
            ordinary_jobs = min(ordinary_workers, len(ordinary)) if rows is not None else 0
            placements = [(source, tuple(snapshots[interval] for interval in source["native"]["requirements"]), [])
                          for source in native]
            # Split ordinary folders so one symbol can use all available workers.
            placements.extend((None, rows, ordinary[lane::ordinary_jobs]) for lane in range(ordinary_jobs))
            for position, (source, payload, group) in enumerate(placements):
                guard()
                yield item, source, payload, group, position == len(placements)-1
            if not placements:
                yield item, None, None, [], True

    def native_job(source, symbol, streams):
        try:
            return {source["id"]: {"result": native_runner(source, symbol, streams, request,
                                                          cancelled=stopped.is_set, effective_daily_end=effective)}}
        except Cancelled:
            raise
        except PartialInvocation as exc:
            return {source["id"]: {"result": exc.output, "error": str(exc)}}
        except Exception as exc:
            return {source["id"]: {"error": f"{type(exc).__name__}: {exc}"}}

    waiting: deque[tuple[SymbolResult, Future | None, bool]] = deque()
    specs = iter(queue())
    finished = False
    max_outstanding = 2 * (len(native_sources) + min(ordinary_workers, len(ordinary_sources) * len(symbols)))
    try:
        with ExitStack() as pools:
            native_pools = {
                source["id"]: pools.enter_context(ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix=f"custom-{source['number']:03d}"))
                for source in native_sources
            }
            ordinary_pool = pools.enter_context(ThreadPoolExecutor(
                max_workers=ordinary_workers, thread_name_prefix="ordinary")) if ordinary_workers else None
            try:
                while waiting or not finished:
                    while not finished and len(waiting) < max_outstanding:
                        guard()
                        spec = next(specs, None)
                        if spec is None:
                            finished = True
                            break
                        item, source, payload, group, last = spec
                        if source:
                            future = native_pools[source["id"]].submit(native_job, source, item.symbol, payload)
                        elif ordinary_pool is not None and group:
                            future = ordinary_pool.submit(run_ordinary, payload, item.symbol, group, request,
                                                          effective, stopped.is_set)
                        else:
                            future = None
                        waiting.append((item, future, last))
                    progress["inflight"] = sum(future is not None and not future.done()
                                               for _, future, _ in waiting)
                    progress["peak_outstanding_jobs"] = max(progress.get("peak_outstanding_jobs", 0), len(waiting))
                    if not waiting:
                        break
                    item, future, last = waiting[0]
                    if future is not None:
                        while not future.done():
                            guard()
                            wait((future,), timeout=0.2)
                        guard()
                        item.records.update(future.result())
                    waiting.popleft()
                    if last:
                        yield item
            finally:
                stopped.set()
                for _, future, _ in waiting:
                    if future is not None:
                        future.cancel()
    finally:
        progress["inflight"] = 0
