"""Read-only exchange-session inputs for the native experiment programs."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from core.experiments.history import is_session
from core.independent_experiments.contracts import Bar, FrozenStream, INTERVAL_SECONDS, Interval, Market
from core.market import get_market

CALENDARS = {"us": "us-cash-v1", "ph": "pse-cash-v1"}
CANDLE_FIELDS = ("open", "high", "low", "close", "volume")
QUARTER = INTERVAL_SECONDS["15m"]


@lru_cache(maxsize=32768)
def cash_bounds(market: Market, day: date) -> tuple[int, int] | None:
    """Cash-session bounds. Intraday PSE history is unavailable from this reader."""
    if not is_session(market, day):
        return None
    zone = ZoneInfo(get_market(market).session_tz)
    if market == "ph":
        close_time = time(15)
    else:
        thanksgiving_friday = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
        early_close = thanksgiving_friday or (day.month, day.day) in {(7, 3), (12, 24)}
        close_time = time(13 if early_close else 16)
    opening = datetime.combine(day, time(9, 30), zone)
    closing = datetime.combine(day, close_time, zone)
    return int(opening.timestamp()), int(closing.timestamp())


def _sample_bounds(start: date, end: date) -> list[tuple[date, int, int]]:
    bounds = []
    while start <= end:
        if session := cash_bounds("us", start):
            bounds.append((start, *session))
        start += timedelta(days=1)
    return bounds


def daily_stream(rows: list[dict], market: Market) -> FrozenStream:
    bars = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        if bounds := cash_bounds(market, day):
            bars.append(Bar(opened_at=bounds[0], closed_at=bounds[1], available_at=bounds[1],
                            session_date=day, **{key: row[key] for key in CANDLE_FIELDS}))
    return FrozenStream(interval="1d", bars=tuple(bars),
                        reason=None if bars else "No normalized daily bars")


def intraday_stream(rows: list[dict], start: date, end: date, *, now: int,
                    symbol: str) -> FrozenStream:
    """Select cash-session intervals from exchange-local, bar-open prints."""
    sessions = {day: (opening, closing) for day, opening, closing in _sample_bounds(start, end)}
    by_open: dict[int, Bar] = {}
    conflicts: set[int] = set()
    zone = ZoneInfo(get_market("us").session_tz)
    for row in rows:
        opened = int(row["ts"])
        closed = opened + QUARTER
        day = datetime.fromtimestamp(opened, timezone.utc).astimezone(zone).date()
        if day not in sessions or closed > now:
            continue
        left, right = sessions[day]
        if not left <= opened < closed <= right or (opened - left) % QUARTER:
            continue
        if str(row["date"]) != day.isoformat():
            conflicts.add(opened)
            continue
        try:
            bar = Bar(opened_at=opened, closed_at=closed, available_at=closed,
                      session_date=day, **{key: row[key] for key in CANDLE_FIELDS})
        except ValueError:
            conflicts.add(opened)
            continue
        if opened in by_open and by_open[opened] != bar:
            conflicts.add(opened)
        by_open[opened] = bar
    bars = tuple(by_open[stamp] for stamp in sorted(by_open.keys() - conflicts))
    expected = sum(max(0, (min(now, closing) - opening) // QUARTER)
                   for opening, closing in sessions.values())
    return FrozenStream(interval="15m", bars=bars, missing_bars=expected-len(bars),
                        reason=None if bars else f"No 15m cash-session history for {symbol}")


def aggregate(quarters: FrozenStream, interval: Literal["1h", "4h"], start: date,
              end: date, *, now: int) -> FrozenStream:
    """Bucket by session open and require every constituent of a full interval."""
    if quarters.interval != "15m":
        raise ValueError("Aggregation requires 15m bars")
    if not quarters.bars and quarters.reason:
        return FrozenStream(interval=interval, reason=quarters.reason)
    duration = INTERVAL_SECONDS[interval]
    by_open = {bar.opened_at: bar for bar in quarters.bars}
    bars = []
    missing = 0
    for day, left, right in _sample_bounds(start, end):
        for opening in range(left, min(right, now) - duration + 1, duration):
            closing = opening + duration
            stamps = range(opening, closing, QUARTER)
            if any(stamp not in by_open for stamp in stamps):
                missing += 1
                continue
            parts = [by_open[stamp] for stamp in stamps]
            bars.append(Bar(opened_at=opening, closed_at=closing,
                            available_at=max(bar.available_at for bar in parts),
                            session_date=day, open=parts[0].open, close=parts[-1].close,
                            high=max(bar.high for bar in parts), low=min(bar.low for bar in parts),
                            volume=sum(bar.volume for bar in parts)))
    return FrozenStream(interval=interval, bars=tuple(bars), missing_bars=missing,
                        reason=None if bars else f"No complete {interval} bars in the 15m history")


def read_quarters(symbol: str, market: Market, start: date, end: date, *, now: int) -> FrozenStream:
    """Read through the existing owner-only Postgres route and freeze the result."""
    from data.history import local_history_backfill_enabled

    if market != "us":
        return FrozenStream(interval="15m", reason=f"No 15m history reader for PH symbol {symbol}")
    if not local_history_backfill_enabled():
        return FrozenStream(interval="15m", reason=f"15m history for {symbol} requires the history owner")
    from data.db import load_15m_ohlcv_rows

    zone = ZoneInfo(get_market(market).session_tz)
    after = int(datetime.combine(start, time(9, 30), zone).timestamp()) - 1
    rows = load_15m_ohlcv_rows(symbol, after_ts=after, market=market)
    return intraday_stream(rows, start, end, now=now, symbol=symbol)


def load_streams(symbol: str, market: Market, intervals: tuple[Interval, ...], *,
                 rows: list[dict] | None, start: date, end: date, now: int) -> tuple[FrozenStream, ...]:
    """Load one daily reference and one 15m source for all requested intervals."""
    streams: dict[Interval, FrozenStream] = {}
    if "1d" in intervals:
        streams["1d"] = daily_stream(rows or [], market)
    if set(intervals) - {"1d"}:
        quarters = read_quarters(symbol, market, start, end, now=now)
        streams["15m"] = quarters
        for interval in ("1h", "4h"):
            if interval in intervals:
                streams[interval] = aggregate(quarters, interval, start, end, now=now)
    return tuple(streams[interval] for interval in intervals)
