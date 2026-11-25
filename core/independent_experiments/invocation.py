"""Build the same standalone inputs for each saved service sample."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Callable

from core.experiments.contracts import BatchRequest
from core.experiments.replay import Cancelled
from core.independent_experiments.contracts import Execution, FrozenStream, RunInputs
from core.independent_experiments.history import CALENDARS
from core.independent_experiments.registry import program
from core.market import get_market


class PartialInvocation(RuntimeError):
    def __init__(self, output: dict, error: Exception):
        super().__init__(f"{type(error).__name__}: {error}")
        self.output = output


def invoke(source: dict, symbol: str, streams: tuple[FrozenStream, ...],
           request: BatchRequest, *, cancelled: Callable[[], bool],
           effective_daily_end: date | None = None) -> dict:
    zone = get_market(request.market).session_tz
    execution = Execution.model_validate(request.model_dump(include=set(Execution.model_fields)))
    run = program(source)

    def evaluate(start, end, sample, tape):
        inputs = RunInputs(market=request.market, symbol=symbol, session_tz=zone,
                           calendar=CALENDARS[request.market], start_date=start, end_date=end,
                           sample=sample, streams=tape, execution=execution,
                           effective_daily_end=(effective_daily_end if effective_daily_end and effective_daily_end < end else None))
        return run(inputs, cancelled=cancelled)

    if request.holdout_start is None:
        return evaluate(request.start_date, request.end_date, "training", streams)
    training_end = request.holdout_start - timedelta(days=1)
    prefix = tuple(stream.through(training_end, zone) for stream in streams)
    output = evaluate(request.start_date, training_end, "training", prefix)
    try:
        holdout = evaluate(request.holdout_start, request.end_date, "holdout", streams)
    except Cancelled:
        raise
    except Exception as exc:
        raise PartialInvocation(output, exc) from exc
    return {**output, "holdout": holdout}
