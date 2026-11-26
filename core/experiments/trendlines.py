"""Causal two-anchor trendline adaptations for the two copies of the tutorial."""
from __future__ import annotations

import numpy as np
import pandas as pd


def trendline_setups(df: pd.DataFrame, k: np.ndarray) -> tuple:
    high, low, close = (df[name].to_numpy(dtype=float) for name in ("high", "low", "close"))
    support, resistance = [], []
    bounce = np.zeros(len(df), dtype=int)
    breakout = np.zeros(len(df), dtype=int)
    bounce_levels = [{} for _ in close]
    break_levels = [{} for _ in close]
    for i in range(5, len(df)):
        # Each anchor had two bars on both sides before the current session opened.
        pivot = i - 3
        for values, points, is_low in ((low, support, True), (high, resistance, False)):
            neighbors = [values[pivot+j] for j in (-2, -1, 1, 2)]
            confirmed = values[pivot] < min(neighbors) if is_low else values[pivot] > max(neighbors)
            if confirmed:
                points.append(pivot)
                del points[:-2]
        for side, values, points, opposite in ((1, low, support, resistance), (-1, high, resistance, support)):
            if len(points) < 2:
                continue
            a, b = points
            slope = (values[b] - values[a]) / (b - a)
            if slope * side <= 0:
                continue
            line = values[b] + slope * (i-b)
            margin = abs(line) * .005
            # A structural break can occur while the stochastic is undefined.
            stochastic = float(k[i]) if np.isfinite(k[i]) else None
            evidence = {"anchor_a": a, "anchor_b": b, "line": float(line), "k": stochastic, "target_r": 2.}
            leaves_band = k[i-1] <= 20 < k[i] if side > 0 else k[i-1] >= 80 > k[i]
            touched = low[i] <= line + margin and high[i] >= line - margin
            if touched and leaves_band and (close[i] - line)*side > 0:
                bounce[i] = side
                extreme = min(low[i], values[b]) if side > 0 else max(high[i], values[b])
                bounce_levels[i] = {**evidence, "stop_loss": float(extreme * (1 - .001*side))}
            if len(opposite) < 2:
                continue
            opposite_values = high if side > 0 else low
            weakening = (opposite_values[opposite[-1]] - opposite_values[opposite[-2]]) * side < 0
            crossed = (close[i] - line)*side < -margin and (close[i-1] - (line-slope))*side >= -margin
            if weakening and crossed:
                breakout[i] = -side
                extreme = high[i] if side > 0 else low[i]
                break_levels[i] = {**evidence, "stop_loss": float(extreme * (1 + .001*side))}
    return bounce, bounce_levels, breakout, break_levels
