"""One symbol of an experiment batch, safe to run in a spawned process.

The module stays free of numpy until a job actually replays. Spawned workers
set a single-thread BLAS limit before that import so a pool does not start
one OpenMP team per core on every process.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import time
import traceback
from datetime import date, timedelta

_BLAS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)

if mp.parent_process() is not None:
    for _name in _BLAS:
        os.environ[_name] = "1"

_stores: dict[str, object] = {}


def prepare_history(loader, symbol: str, market: str, end_date, *, closed_through: date | None = None) -> dict:
    """Normalize one symbol. ``error`` is set instead of raising."""
    from core.experiments.history import normalize_bars
    from core.experiments.replay import Cancelled

    issues: list[dict] = []
    try:
        raw = loader(symbol, market, end_date)
        try:
            rows = normalize_bars(raw, market, end_date, closed_through=closed_through, issues=issues)
        except Cancelled:
            raise
        except Exception as exc:
            return {"rows": None, "issues": issues, "error": exc}
        return {"rows": rows, "issues": issues, "error": None}
    except Cancelled:
        raise
    except Exception as exc:
        return {"rows": None, "issues": issues, "error": exc}


def _cancelled(root: str, batch_id: str) -> bool:
    if not root or not batch_id:
        return False
    store = _stores.get(root)
    if store is None:
        from pathlib import Path

        from core.experiments.store import ExperimentStore

        store = ExperimentStore(Path(root))
        _stores[root] = store
    return store.cancelled(batch_id)


def native_requirements(sources: list[dict]) -> tuple[str, ...]:
    return tuple(sorted({interval for source in sources if source.get("native")
                         for interval in source["native"]["requirements"]}))


def load_native_streams(symbol: str, market: str, requirements: tuple[str, ...], *,
                        rows: list[dict] | None, start: date, end: date, now: int,
                        loader=None) -> tuple:
    """Load requested intervals, keeping a reason-only stream when one is unavailable."""
    from core.independent_experiments.contracts import FrozenStream
    from core.independent_experiments.history import daily_stream, load_streams

    if not requirements:
        return ()
    supplied = {}
    try:
        snapshots = (loader or load_streams)(symbol, market, requirements, rows=rows, start=start, end=end, now=now)
        supplied = {stream.interval: stream for stream in snapshots}
    except Exception:
        supplied = {}
    streams = {}
    for interval in requirements:
        stream = supplied.get(interval)
        if stream is None and interval == "1d":
            stream = daily_stream(rows or [], market)
        streams[interval] = stream or FrozenStream(
            interval=interval, reason=f"No frozen {interval} history for {symbol}")
    return tuple(streams[interval] for interval in requirements)


def scan_symbol(job: dict) -> dict:
    """Replay every ready source for one symbol.

    Native folders read the frozen intraday streams passed by the coordinator
    (or load them here for direct calls). Ordinary folders replay the daily
    frame. The result is plain data so it can cross a process boundary.
    """
    from core.experiments.contracts import BatchRequest
    from core.experiments.history import frame
    from core.experiments.replay import Cancelled, DailyTape, replay

    symbol = job["symbol"]
    request = BatchRequest.model_validate(job["request"])
    effective_session = date.fromisoformat(job["effective_session"]) if job.get("effective_session") else None
    closed_through = date.fromisoformat(job["history_closed_through"]) if job.get("history_closed_through") else None
    root = job.get("store_root") or ""
    batch_id = job.get("batch_id") or ""
    loaded_here = bool(job.get("load"))
    sources = job["sources"]
    outcome = {
        "issues": list(job.get("issues") or []),
        "rows": None,
        "error_type": None,
        "error_text": None,
        "cancelled": False,
        "results": [],
        "streams": None,
    }
    if loaded_here:
        from core.experiments.history import raw_symbol

        prepared = prepare_history(raw_symbol, symbol, request.market, request.end_date,
                                   closed_through=closed_through)
        outcome["issues"] = prepared["issues"]
        if prepared["error"] is not None:
            exc = prepared["error"]
            outcome["error_type"] = type(exc).__name__
            outcome["error_text"] = str(exc)
            return outcome
        rows = prepared["rows"]
        outcome["rows"] = rows
    else:
        rows = job.get("rows")
    if rows is None:
        outcome["error_type"] = "ValueError"
        outcome["error_text"] = "History rows were not provided"
        return outcome
    if _cancelled(root, batch_id):
        outcome["cancelled"] = True
        return outcome
    try:
        ordinary = [source for source in sources if not source.get("native")]
        df = frame(rows) if ordinary else None
        tape = DailyTape.prepare(df, request.market) if ordinary else None
    except Cancelled:
        raise
    except Exception as exc:
        outcome["error_type"] = type(exc).__name__
        outcome["error_text"] = str(exc)
        if not loaded_here:
            outcome["rows"] = None
        return outcome
    streams = None
    requirements = native_requirements(sources)
    if requirements:
        supplied = job.get("streams")
        if supplied is not None:
            from core.independent_experiments.contracts import FrozenStream

            streams = tuple(FrozenStream.model_validate(item) for item in supplied)
        else:
            warmup = request.start_date - timedelta(days=min(370, request.start_date.toordinal() - 1))
            streams = load_native_streams(symbol, request.market, requirements, rows=rows,
                                          start=warmup, end=request.end_date, now=int(time.time()))
            outcome["streams"] = [stream.model_dump(mode="json") for stream in streams]
    results = []
    for source in sources:
        if _cancelled(root, batch_id):
            outcome["cancelled"] = True
            outcome["results"] = results
            return outcome
        source_id = source["id"]
        only = source.get("symbols")
        if only and symbol not in only:
            results.append({"id": source_id, "skip": True})
            continue
        if source.get("native"):
            from core.independent_experiments.invocation import PartialInvocation, invoke

            try:
                result = invoke(source, symbol, streams, request,
                                cancelled=lambda: _cancelled(root, batch_id),
                                effective_daily_end=effective_session)
            except Cancelled:
                outcome["cancelled"] = True
                outcome["results"] = results
                return outcome
            except PartialInvocation as exc:
                results.append({"id": source_id, "result": exc.output, "error": str(exc)})
                continue
            except Exception as exc:
                results.append({"id": source_id, "fail": True, "error": f"{type(exc).__name__}: {exc}",
                                "trace": traceback.format_exc()})
                continue
            if _cancelled(root, batch_id):
                outcome["cancelled"] = True
                outcome["results"] = results
                return outcome
            results.append({"id": source_id, "result": result})
            continue
        try:
            result = replay(
                source["number"], symbol, df, request, tape=tape,
                specification=source.get("rule_spec"), revision=source.get("revision"),
                effective_session=effective_session,
                cancel=lambda: _cancelled(root, batch_id),
            )
        except Cancelled:
            outcome["cancelled"] = True
            outcome["results"] = results
            return outcome
        except Exception as exc:
            results.append({"id": source_id, "fail": True, "error": f"{type(exc).__name__}: {exc}",
                            "trace": traceback.format_exc()})
            continue
        if _cancelled(root, batch_id):
            outcome["cancelled"] = True
            outcome["results"] = results
            return outcome
        results.append({"id": source_id, "result": result})
    outcome["results"] = results
    if not loaded_here:
        outcome["rows"] = None
    return outcome
