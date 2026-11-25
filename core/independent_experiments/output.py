"""Common serialization for source evidence, replay records and chart layers."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

from core.independent_experiments.contracts import Bar, ExperimentOutput, Interval, RunInputs


def evidence_row(rule_id: str, label: str, reference: str, observed: str, symbol: str, check: str) -> dict:
    return {"rule_id": rule_id, "label": label, "reference": reference,
            "observed": observed, "symbol": symbol, "check": check}


def file_digest(filename: str) -> str:
    return hashlib.sha256(Path(filename).read_bytes()).hexdigest()


def result(inputs: RunInputs, source: dict, requirements: tuple[Interval, ...],
           evidence: tuple[dict, ...], assumptions: tuple[str, ...]) -> ExperimentOutput:
    streams = {interval: inputs.stream(interval) for interval in requirements}
    return {
        "source_id": source["id"], "implementation": "custom code", "code_version": source["version"],
        "evidence_version": source["writeup_sha256"], "symbol": inputs.symbol, "sample": inputs.sample,
        "input_digests": {interval: stream.digest for interval, stream in streams.items()},
        "timeframes": [interval for interval, stream in streams.items() if stream.bars],
        "coverage": {
            "intervals": {interval: {"bars": len(stream.bars),
                                     "in_range_bars": sum(inputs.includes(bar) for bar in stream.bars),
                                     "missing_bars": stream.missing_bars, "reason": stream.reason}
                          for interval, stream in streams.items()}
        },
        "result_kinds": [], "assumptions": list(assumptions),
        "unresolved": [row for row in evidence if row["label"] == "Unresolved"],
        "evidence": {**source, "rules": list(evidence), "market": inputs.market,
                     "calendar": inputs.calendar, "session_tz": inputs.session_tz,
                     "start_date": str(inputs.start_date), "end_date": str(inputs.end_date),
                     "execution": inputs.execution.model_dump(mode="json")},
        "custom_chart": None, "signals": [], "trades": [], "outcomes": [], "positions": [],
        "logs": [], "variants": {}, "equity": {}, "exposure": {}, "performance": None,
    }


def candles(bars: Iterable[Bar]) -> list[dict]:
    return [{"time": bar.opened_at, "first_known_at": bar.available_at, "open": bar.open,
             "high": bar.high, "low": bar.low, "close": bar.close}
            for bar in bars]


def chart_spec(output: ExperimentOutput, *, layout: str, frames: list[str], series: dict,
               panels: list[dict]) -> dict:
    return {"version": 1, "implementation": "custom code", "layout": layout,
            "source_id": output["source_id"], "code_sha256": output["evidence"]["code_sha256"],
            "video_sha256": output["evidence"]["video_sha256"], "symbol": output["symbol"],
            "sample": output["sample"], "session_tz": output["evidence"]["session_tz"],
            "timeframes": output["timeframes"], "frames": frames, "candles": series, "panels": panels}


def line(name: str, color: str, bars: Iterable[Bar],
         values: Iterable[float | None], *, unit: str = "price") -> dict:
    return {"name": name, "color": color, "unit": unit,
            "data": [{"time": bar.opened_at, "value": value}
                     for bar, value in zip(bars, values, strict=True)]}


def observation(inputs: RunInputs, bar: Bar, variant: str, action: str, status: str,
                reading: dict, *, reason: str | None = None) -> dict:
    record = {"symbol": inputs.symbol, "variant": variant, "date": str(bar.session_date),
              "time": bar.opened_at, "first_known_at": bar.available_at, "timestamp": bar.available_at,
              "action": action, "status": status, "evidence": reading}
    if reason:
        record["reason"] = reason
    return record


def study(output: ExperimentOutput, name: str, bars: int, *, reason: str | None = None,
          required_bars: int | None = None) -> None:
    if not bars:
        output["variants"][name] = {"status": "insufficient-history", "required_bars": required_bars}
        if reason:
            output["logs"].append({"symbol": output["symbol"], "variant": name,
                                   "date": output["evidence"]["start_date"], "status": "unavailable", "reason": reason})
        return
    count = sum(row["variant"] == name for row in output["signals"])
    output["variants"][name] = {"status": "completed", "kind": "event-study",
                                "account_model": "event-study", "funnel": {"raw": count},
                                "signal_count": count, "eligible_symbol_days": bars,
                                "realized_pnl": None, "unrealized_pnl": None, "fees": None,
                                "gross_profit": None, "gross_loss": None, "turnover": None}


def marker(bar: Bar, text: str, color: str, *, shape: str = "circle",
           position: str = "aboveBar", price: float | None = None) -> dict:
    return {"time": bar.opened_at, "first_known_at": bar.available_at, "text": text,
            "color": color, "shape": shape, "position": position, "price": price}
