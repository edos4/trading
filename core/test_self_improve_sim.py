"""§8 fast path: the simulator must reproduce the arm before it advises anything."""

from __future__ import annotations

import json

import pytest

from core.pattern_provenance import engine_hash
from core.self_improve_bars import BarsProvider
from core.self_improve_sim import (
    SimulationRefused,
    calibrate,
    signal_from_rules,
    simulate,
)

BARS = [
    {"date": "2026-01-02", "open": 99.0, "high": 100.5, "low": 98.0, "close": 100.0, "volume": 1_000_000},
    {"date": "2026-01-05", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 900_000},
    {"date": "2026-01-06", "open": 100.0, "high": 100.0, "low": 89.0, "close": 90.0, "volume": 800_000},
]


def _rules(stop: float = 90.0, cap: float = 0.08, hash_value: str | None = None) -> dict:
    return {
        "stage": "decision-close",
        "engine_sha256": hash_value or engine_hash(),
        "stop_loss": stop,
        "take_profit": 130.0,
        "stop_loss_pct_cap": cap,
        "trailing_stop_pct": 0.16,
        "trailing_stop_mode": "highest_close",
        "trailing_activation_pct": 0.16,
        "trailing_ref_after_check": True,
        "exit_order": "stop_first",
        "action": "BUY",
        "qty": 0.0,
        "price": 100.0,
    }


def _row(**overrides) -> dict:
    row = {
        "symbol": "AAA",
        "action": "BUY",
        "pattern": "double_bottom",
        "timeframe": "1d",
        "confidence": 0.8,
        "entry": 100.0,
        "exit": 92.0,
        "exit_reason": "stop_loss",
        "r": -1.0,
        "qty": 100.0,
        "decision_date": "2026-01-02",
        "sim_opened": "2026-01-05",
        "provenance": "patternsv2",
        "requested_rules": _rules(),
    }
    row.update(overrides)
    return row


@pytest.fixture
def provider(tmp_path):
    (tmp_path / "AAA.json").write_text(json.dumps(BARS), encoding="utf-8")
    return BarsProvider(tmp_path, market="us")


def test_simulator_reproduces_the_engine_stop_out(provider):
    outcome = simulate(_row(), provider.require("AAA"))
    assert outcome.error is None
    assert outcome.exit_reason == "stop_loss"
    assert outcome.r == pytest.approx(-1.0)


def test_calibration_requires_exact_r_and_reason(provider):
    book = {"market": "us", "closed_trades": [_row()]}
    result = calibrate(book, provider)
    assert result["attempted"] == 1
    assert result["reproduced"] == 1
    assert result["calibrated"] is True

    broken = {"market": "us", "closed_trades": [_row(r=-0.5)]}
    assert calibrate(broken, provider)["calibrated"] is False


def test_calibration_tolerates_export_price_rounding(provider):
    near = _row(r=-1.0 + 2e-5)
    assert calibrate({"market": "us", "closed_trades": [near]}, provider)["calibrated"] is True

    off = _row(r=-0.98)
    assert calibrate({"market": "us", "closed_trades": [off]}, provider)["calibrated"] is False


def test_calibration_reports_missing_bars_instead_of_guessing(provider):
    book = {"market": "us", "closed_trades": [_row(symbol="ZZZ")]}
    result = calibrate(book, provider)
    assert result["attempted"] == 0
    assert result["calibrated"] is False
    assert result["missing_bars"] == ["ZZZ"]


def test_simulator_refuses_a_trade_from_a_different_engine(provider):
    row = _row(requested_rules=_rules(hash_value="0" * 64))
    outcome = simulate(row, provider.require("AAA"))
    assert outcome.filled is False
    assert "engine_sha256" in (outcome.error or "")


def test_rule_overrides_drive_the_variant(provider):
    # A 3R trail is far from this trade's path; the shipped stop still fires.
    wide = simulate(_row(), provider.require("AAA"),
                    overrides={"trailing_activation_pct": 3.0, "trailing_stop_pct": 1.0})
    assert wide.exit_reason == "stop_loss"
    assert wide.r == pytest.approx(-1.0)


def test_signal_from_rules_ignores_rule_keys_the_signal_does_not_own():
    rules = _rules()
    rules["execution_model"] = "causal-v1"
    signal = signal_from_rules({**_row(), "requested_rules": rules})
    assert signal.stop_loss == 90.0
    assert signal.requested_rules["execution_model"] == "causal-v1"


def test_signal_from_rules_refuses_an_empty_snapshot():
    with pytest.raises(SimulationRefused):
        signal_from_rules({"symbol": "AAA", "action": "BUY"})
