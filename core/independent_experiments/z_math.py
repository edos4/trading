"""Rolling standardization and oscillator drawing primitives."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from statistics import fmean, pstdev
from typing import Callable, Iterable

from core.experiments.replay import Cancelled
from core.independent_experiments.contracts import Bar, PivotPair, RunInputs
from core.independent_experiments.output import line


@dataclass(frozen=True)
class Settings:
    lookback: int
    smoothing: int
    extreme: float


@dataclass(frozen=True)
class ZPoint:
    bar: Bar
    ready: bool
    mean: float | None
    deviation: float | None
    raw: float
    z: float
    momentum: float | None
    acceleration: float | None

    def readings(self) -> dict:
        return {"lookback_ready": self.ready, "mean": self.mean, "deviation": self.deviation,
                "raw_z": self.raw, "z": self.z, "momentum": self.momentum, "momentum_change": self.acceleration}


def rolling_scores(bars: Iterable[Bar], settings: Settings, cancelled: Callable[[], bool]) -> list[ZPoint]:
    """The Pine ternary produces zero while stdev is absent or zero."""
    sample: deque[float] = deque(maxlen=settings.lookback)
    points = []
    alpha = 2 / (settings.smoothing + 1)
    prior_z = prior_momentum = None
    for i, bar in enumerate(bars):
        if i % 128 == 0 and cancelled():
            raise Cancelled()
        sample.append(bar.close)
        ready = len(sample) == settings.lookback
        mean = fmean(sample) if ready else None
        deviation = pstdev(sample) if ready else None
        raw = (bar.close - mean) / deviation if deviation else 0.0
        smooth = raw if prior_z is None else prior_z + alpha * (raw - prior_z)
        momentum = smooth - prior_z if prior_z is not None else None
        change = momentum - prior_momentum if momentum is not None and prior_momentum is not None else None
        points.append(ZPoint(bar, ready, mean, deviation, raw, smooth, momentum, change))
        prior_z, prior_momentum = smooth, momentum
    return points


def oscillator(points: list[ZPoint], extreme: float, *, momentum_scale: float = 1) -> dict:
    bands = {"upper": extreme, "lower": -extreme, "positive": "#32ffd1", "negative": "#ff4551",
             "up_column": "#1d977d", "down_column": "#c72c43", "zero": "#8892a8"}
    bars = [point.bar for point in points]
    return {
        "unit": "Z", "bands": bands,
        "line": line("Z-Score", bands["positive"], bars, [point.z for point in points], unit="Z"),
        "histogram": line("Momentum", bands["up_column"], bars,
                          [point.momentum * momentum_scale if point.momentum is not None else None
                           for point in points],
                          unit="Z difference" if momentum_scale == 1 else f"{momentum_scale:g} × Z difference"),
        "table": {"columns": ["Metric", "Value", "Trend", "Change"],
                  "rows": [{"time": point.bar.opened_at, "first_known_at": point.bar.available_at,
                            "ready": point.ready,
                            "readings": point.readings(),
                            "metrics": [{"name": "Z-Score", "value": point.z, "change": point.momentum},
                                        {"name": "Momentum", "value": point.momentum, "change": point.acceleration}]}
                           for point in points]},
    }


def confirmed_price_pivots(points: list[ZPoint], cancelled: Callable[[], bool]) -> tuple[PivotPair, ...]:
    """Pair strict neighboring price swings at the next completed bar."""
    pairs = []
    last_high = last_low = None
    for index in range(1, len(points) - 1):
        if index % 128 == 0 and cancelled():
            raise Cancelled()
        left, pivot, right = points[index - 1], points[index], points[index + 1]
        if not pivot.ready:
            continue
        if pivot.bar.high > max(left.bar.high, right.bar.high):
            if last_high is not None:
                pairs.append(PivotPair(kind="highs", first_opened_at=last_high, second_opened_at=pivot.bar.opened_at,
                                       first_known_at=right.bar.available_at))
            last_high = pivot.bar.opened_at
        if pivot.bar.low < min(left.bar.low, right.bar.low):
            if last_low is not None:
                pairs.append(PivotPair(kind="lows", first_opened_at=last_low, second_opened_at=pivot.bar.opened_at,
                                       first_known_at=right.bar.available_at))
            last_low = pivot.bar.opened_at
    return tuple(pairs)


def divergence_guides(inputs: RunInputs, points: list[ZPoint], *, include_momentum: bool = False) -> list[dict]:
    """Compare supplied pivot anchors with their values at the completed bars."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    by_time = {point.bar.opened_at: point for point in points if point.ready}
    guides = []
    for pair in inputs.pivot_pairs:
        first, second = by_time.get(pair.first_opened_at), by_time.get(pair.second_opened_at)
        if not first or not second or pair.first_known_at < second.bar.available_at:
            continue
        known_day = datetime.fromtimestamp(pair.first_known_at, ZoneInfo(inputs.session_tz)).date()
        if not inputs.start_date <= known_day <= inputs.end_date:
            continue
        price = "high" if pair.kind == "highs" else "low"
        price_change = getattr(second.bar, price) - getattr(first.bar, price)
        z_change = second.z - first.z
        direction = 1 if pair.kind == "highs" else -1
        if direction*price_change <= 0 or direction*z_change >= 0:
            continue
        guide = {
            "kind": pair.kind, "date": str(known_day), "first_known_at": pair.first_known_at,
            "price": [{"time": point.bar.opened_at, "value": getattr(point.bar, price)} for point in (first, second)],
            "z": [{"time": point.bar.opened_at, "value": point.z} for point in (first, second)],
        }
        if include_momentum:
            guide["momentum"] = [{"time": point.bar.opened_at, "value": point.momentum}
                                 for point in (first, second)]
            guide["momentum_confirms"] = (
                first.momentum is not None and second.momentum is not None
                and 0 < direction * second.momentum < direction * first.momentum
            )
        guides.append(guide)
    return guides
