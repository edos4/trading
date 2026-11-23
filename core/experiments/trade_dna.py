"""Declared weekly/daily interpretation of Trade DNA's resistance rejection."""
from __future__ import annotations

import numpy as np
import pandas as pd


def trade_dna_setup(df: pd.DataFrame) -> tuple[np.ndarray, list[dict]]:
    """Freeze weekly swing levels before the two-day approach, then test the daily close."""
    week = pd.to_datetime(df["date"]).dt.to_period("W-FRI")
    weeks = df.groupby(week, sort=False).agg({"high": "max", "low": "min", "close": "last"})
    if not weeks.empty:
        weeks = weeks.reindex(pd.period_range(week.iloc[0], week.iloc[-1], freq="W-FRI"))
    week_index = weeks.index.get_indexer(week)
    weekly_high = weeks.high.to_numpy()
    weekly_low = weeks.low.to_numpy()
    weekly_close = weeks.close.to_numpy()
    # A swing needs a completed week on each side. Discard the potentially
    # partial first week, including as a neighbor for a swing.
    levels = []
    for w in range(len(weeks)):
        resistance, support = [], []
        for p in range(max(2, w - 12), w - 2):
            hi, lo = float(weekly_high[p]), float(weekly_low[p])
            if (weekly_high[p-1] < hi > weekly_high[p+1]
                    and not np.any(weekly_close[p+1:w] > hi * 1.01)):
                resistance.append(hi)
            if (weekly_low[p-1] > lo < weekly_low[p+1]
                    and not np.any(weekly_close[p+1:w] < lo)):
                support.append(lo)
        levels.append((resistance, support))
    open_ = df.open.to_numpy(dtype=float)
    close = df.close.to_numpy(dtype=float)
    high = df.high.to_numpy(dtype=float)
    low = df.low.to_numpy(dtype=float)
    body = (df.close - df.open).abs()
    mean_body = body.rolling(20).mean().shift(1).to_numpy()
    entries = np.zeros(len(df), dtype=int)
    readings = [{} for _ in range(len(df))]
    for i in range(20, len(df)):
        if not (close[i-1] > open_[i-1] and open_[i] >= close[i-1]
                and close[i] <= open_[i-1] and open_[i] - close[i] >= mean_body[i]):
            continue
        if min(high[i-2:i]) < max(low[i-2:i]):
            continue
        resistance, support = levels[week_index[i-2]]
        setup_high = float(max(high[i-2:i+1]))
        candidates = [r for r in resistance if all(abs(c-r) <= 0.01*r for c in close[i-2:i])
                      and setup_high >= r and close[i] < r]
        targets = [s for s in support if s < close[i]]
        if not candidates or not targets:
            continue
        level = min(candidates, key=lambda r: abs(r - close[i-1]))
        target = max(targets)
        stop = max(level, setup_high) * 1.001
        if close[i] - target < stop - close[i]:
            continue
        entries[i] = -1
        readings[i] = {"resistance": level, "stop_loss": stop, "take_profit": target,
                       "signal_close": float(close[i]), "body": float(open_[i] - close[i]),
                       "prior_mean_body": float(mean_body[i]), "consolidation_start": str(df.date.iloc[i-2]),
                       "setup": "Bearish engulfing at weekly resistance"}
    return entries, readings
