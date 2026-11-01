"""Cached daily bars for the self-improve campaign (docs/self-improve-11_1.md §6).

Every bar-dependent step reads through one provider so a report can say exactly
which bars it saw. Files are plain JSON in ``experiments/_bars/<SYMBOL>.json``:

    [{"date": "2026-08-14", "open": 1.0, "high": 1.1, "low": 0.9,
      "close": 1.05, "volume": 12000}, ...]

A directory is used first; the history database is only a fallback when the
caller explicitly allows it, and a fetch can be persisted so the report is
reproducible afterwards.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np


class BarsUnavailable(RuntimeError):
    """No bars for a symbol from either source."""


@dataclass(frozen=True)
class Bars:
    symbol: str
    dates: tuple[str, ...]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray

    def __len__(self) -> int:
        return len(self.dates)

    def index_on_or_before(self, day: str | None) -> int | None:
        """Last bar whose session date is <= ``day`` (ISO date or timestamp)."""
        needle = str(day or "")[:10]
        if not needle:
            return None
        lo, hi, found = 0, len(self.dates) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.dates[mid] <= needle:
                found = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return found

    def atr_pct(self, idx: int, period: int = 14) -> float | None:
        """Average true range over ``period`` bars, as a fraction of the close.

        Same simple-mean definition ``patterns_v2.signals.stop_pct_for`` uses,
        so a stop/ATR ratio compares like with like.
        """
        if idx is None or idx < 1 or idx >= len(self.dates):
            return None
        lo = max(1, idx - period + 1)
        trs = []
        for i in range(lo, idx + 1):
            high, low, prev = float(self.high[i]), float(self.low[i]), float(self.close[i - 1])
            tr = max(high - low, abs(high - prev), abs(low - prev))
            if math.isfinite(tr) and tr > 0:
                trs.append(tr)
        close = float(self.close[idx])
        if not trs or close <= 0:
            return None
        return (sum(trs) / len(trs)) / close

    def median_dollar_volume(self, idx: int, window: int = 60) -> float | None:
        if idx is None or idx < 0 or idx >= len(self.dates):
            return None
        lo = max(0, idx - window + 1)
        values = [
            float(self.close[i]) * float(self.volume[i])
            for i in range(lo, idx + 1)
            if math.isfinite(float(self.close[i])) and math.isfinite(float(self.volume[i]))
        ]
        if not values:
            return None
        return float(np.median(np.asarray(values, dtype=float)))


def _rows_to_bars(symbol: str, rows: Iterable[dict]) -> Bars:
    clean: list[dict] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or row.get("time") or row.get("timestamp") or "")[:10]
        try:
            values = [float(row[key]) for key in ("open", "high", "low", "close")]
        except (KeyError, TypeError, ValueError):
            continue
        try:
            volume = float(row.get("volume") or 0.0)
        except (TypeError, ValueError):
            volume = 0.0
        if not day or not all(math.isfinite(v) and v > 0 for v in values):
            continue
        clean.append({"date": day, "ohlcv": (*values, volume if math.isfinite(volume) else 0.0)})
    clean.sort(key=lambda item: item["date"])
    if not clean:
        raise BarsUnavailable(f"no usable bars for {symbol}")
    dates = tuple(item["date"] for item in clean)
    matrix = np.asarray([item["ohlcv"] for item in clean], dtype=float)
    return Bars(
        symbol=symbol,
        dates=dates,
        open=matrix[:, 0],
        high=matrix[:, 1],
        low=matrix[:, 2],
        close=matrix[:, 3],
        volume=matrix[:, 4],
    )


def _read_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    payload = json.loads(text)
    if isinstance(payload, dict):
        payload = payload.get("bars") or payload.get("rows") or []
    return payload if isinstance(payload, list) else []


def _rows_from_history_db(symbol: str, market: str) -> list[dict]:
    from data.history import load_daily_ohlcv_df

    frame = load_daily_ohlcv_df(symbol, tv_fallback=False, market=market)
    if frame is None or len(frame) == 0:
        return []
    rows = []
    for stamp, row in frame.iterrows():
        day = getattr(stamp, "strftime", None)
        rows.append({
            "date": day("%Y-%m-%d") if day else str(stamp)[:10],
            "open": row["open"], "high": row["high"], "low": row["low"],
            "close": row["close"], "volume": row.get("volume", 0.0),
        })
    return rows


class BarsProvider:
    """Directory first, history DB only when allowed; both are cached per run."""

    def __init__(
        self,
        directory: str | Path | None = None,
        *,
        market: str = "us",
        allow_db: bool = False,
    ) -> None:
        self.directory = Path(directory) if directory else None
        self.market = market
        self.allow_db = allow_db
        self._cache: dict[str, Bars | None] = {}
        self.misses: dict[str, str] = {}

    def get(self, symbol: str) -> Bars | None:
        symbol = str(symbol or "").strip().upper()
        if not symbol:
            return None
        if symbol in self._cache:
            return self._cache[symbol]
        bars = self._load(symbol)
        self._cache[symbol] = bars
        return bars

    def require(self, symbol: str) -> Bars:
        bars = self.get(symbol)
        if bars is None:
            raise BarsUnavailable(self.misses.get(str(symbol).upper(), f"no bars for {symbol}"))
        return bars

    def _load(self, symbol: str) -> Bars | None:
        if self.directory is not None:
            for name in (f"{symbol}.json", f"{symbol}.jsonl"):
                path = self.directory / name
                if not path.exists():
                    continue
                try:
                    return _rows_to_bars(symbol, _read_rows(path))
                except (OSError, json.JSONDecodeError, BarsUnavailable) as exc:
                    self.misses[symbol] = f"{path}: {exc}"
                    return None
        if self.allow_db:
            try:
                rows = _rows_from_history_db(symbol, self.market)
            except Exception as exc:  # DB down / not configured
                self.misses[symbol] = f"history database unavailable: {exc}"
                return None
            if not rows:
                self.misses[symbol] = "history database returned no daily bars"
                return None
            try:
                return _rows_to_bars(symbol, rows)
            except BarsUnavailable as exc:
                self.misses[symbol] = str(exc)
                return None
        self.misses[symbol] = (
            f"no cached bars in {self.directory}" if self.directory else "no bars source given"
        )
        return None

    def persist(self, symbol: str) -> Path | None:
        """Write one symbol's bars into the cache directory (fetch-once)."""
        if self.directory is None:
            return None
        bars = self.get(symbol)
        if bars is None:
            return None
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{bars.symbol}.json"
        payload = [
            {
                "date": bars.dates[i],
                "open": float(bars.open[i]),
                "high": float(bars.high[i]),
                "low": float(bars.low[i]),
                "close": float(bars.close[i]),
                "volume": float(bars.volume[i]),
            }
            for i in range(len(bars.dates))
        ]
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path
