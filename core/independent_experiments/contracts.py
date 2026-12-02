"""Immutable, JSON-serializable inputs to a single source invocation."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Callable, Literal, TypedDict
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

Interval = Literal["1d", "15m", "1h", "4h"]
Market = Literal["us", "ph"]
Sample = Literal["training", "holdout"]
INTERVAL_SECONDS: dict[Interval, int] = {"1d": 86400, "15m": 900, "1h": 3600, "4h": 14400}
INPUT_VERSION = 1


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Bar(FrozenModel):
    """Unix seconds for the open, close and first availability of this print."""

    opened_at: int
    closed_at: int
    available_at: int
    session_date: date
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_bar(self) -> Bar:
        if not self.opened_at < self.closed_at <= self.available_at:
            raise ValueError("Expected open < close <= availability")
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("Candle body must lie within its wick bounds")
        return self


class FrozenStream(FrozenModel):
    """A session-filtered stream plus explicit coverage of gaps or missing data."""

    version: Literal[1] = INPUT_VERSION
    interval: Interval
    bars: tuple[Bar, ...] = ()
    missing_bars: int = Field(0, ge=0)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_stream(self) -> FrozenStream:
        duration = INTERVAL_SECONDS[self.interval]
        for previous, current in zip(self.bars, self.bars[1:]):
            if (previous.closed_at > current.opened_at or previous.available_at > current.available_at
                    or previous.session_date > current.session_date):
                raise ValueError("Bars must be ordered, nonoverlapping and available in order")
        if self.interval != "1d" and any(b.closed_at - b.opened_at != duration for b in self.bars):
            raise ValueError(f"Expected complete {self.interval} bars")
        if self.interval == "1d" and any(a.session_date == b.session_date for a, b in zip(self.bars, self.bars[1:])):
            raise ValueError("Expected at most one daily bar per session")
        return self

    @property
    def digest(self) -> str:
        return hashlib.sha256(canonical_json(self.model_dump(mode="json")).encode()).hexdigest()

    def through(self, end: date, session_tz: str) -> FrozenStream:
        zone = ZoneInfo(session_tz)
        prefix = tuple(bar for bar in self.bars if bar.session_date <= end
                       and datetime.fromtimestamp(bar.available_at, timezone.utc).astimezone(zone).date() <= end)
        return self.model_copy(update={
            "bars": prefix,
            # Full-snapshot coverage and failure reasons can depend on holdout bars.
            "missing_bars": 0,
            "reason": None if prefix else f"No completed {self.interval} bars through {end}",
        })


class Execution(FrozenModel):
    initial_capital: float = Field(100000, gt=0)
    position_notional: float = Field(10000, gt=0)
    txn_cost_pct: float | None = Field(None, ge=0, lt=0.1)
    slippage_pct: float = Field(0.0005, ge=0, lt=0.1)
    end_policy: Literal["keep-open", "force-close"] = "keep-open"
    short_policy: Literal["exclude", "assume-borrow"] = "exclude"
    borrow_rate: float = Field(0.03, ge=0, le=5)
    participation: float = Field(0.01, gt=0, le=1)


class PivotPair(FrozenModel):
    """Explicitly supplied, already identified matching price and oscillator pivots."""

    kind: Literal["highs", "lows"]
    first_opened_at: int
    second_opened_at: int
    first_known_at: int

    @model_validator(mode="after")
    def validate_times(self) -> PivotPair:
        if not self.first_opened_at < self.second_opened_at < self.first_known_at:
            raise ValueError("Expected two ordered pivots followed by their confirmation")
        return self


class RunInputs(FrozenModel):
    """One symbol and sample, with pre-window bars included for warmup."""

    version: Literal[1] = INPUT_VERSION
    market: Market
    symbol: str = Field(min_length=1)
    session_tz: str
    calendar: str = Field(min_length=1)
    start_date: date
    end_date: date
    effective_daily_end: date | None = None
    sample: Sample = "training"
    streams: tuple[FrozenStream, ...]
    execution: Execution = Execution()
    preset: str = "baseline"
    pivot_pairs: tuple[PivotPair, ...] = ()

    @model_validator(mode="after")
    def validate_run(self) -> RunInputs:
        if self.start_date > self.end_date:
            raise ValueError("Start date must be on or before end date")
        if self.effective_daily_end and self.effective_daily_end > self.end_date:
            raise ValueError("Effective daily end must be within the requested history")
        if len(self.streams) != len({stream.interval for stream in self.streams}):
            raise ValueError("Use one frozen stream per interval")
        zone = ZoneInfo(self.session_tz)
        for stream in self.streams:
            for bar in stream.bars:
                local_open = datetime.fromtimestamp(bar.opened_at, timezone.utc).astimezone(zone)
                if local_open.date() != bar.session_date:
                    raise ValueError("Bar open must match its exchange session date")
            if stream.bars:
                last = stream.bars[-1]
                available = datetime.fromtimestamp(last.available_at, timezone.utc).astimezone(zone)
                if max(last.session_date, available.date()) > self.end_date:
                    raise ValueError("Frozen input extends beyond the sample end")
        return self

    def stream(self, interval: Interval) -> FrozenStream:
        for stream in self.streams:
            if stream.interval == interval:
                return stream
        return FrozenStream(interval=interval, reason=f"No {interval} history supplied for {self.symbol}")

    def includes(self, bar: Bar) -> bool:
        return self.start_date <= bar.session_date <= self.end_date


class ExperimentOutput(TypedDict):
    source_id: str
    implementation: Literal["custom code"]
    code_version: str
    evidence_version: str
    symbol: str
    sample: Sample
    input_digests: dict[str, str]
    timeframes: list[str]
    coverage: dict
    result_kinds: list[str]
    assumptions: list[str]
    unresolved: list[dict]
    evidence: dict
    custom_chart: dict | None
    signals: list[dict]
    trades: list[dict]
    positions: list[dict]
    outcomes: list[dict]
    logs: list[dict]
    variants: dict[str, dict]
    equity: dict
    exposure: dict
    performance: dict | None


Program = Callable[..., ExperimentOutput]
