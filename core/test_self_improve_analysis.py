"""Analyzer contract (docs/self-improve-11_1.md §6): fails closed, no free verdicts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.pattern_provenance import engine_hash
from core.self_improve_analysis import (
    bh_qvalues,
    build_report,
    calibration_gate,
    mde,
    n_for_effect,
    render_markdown,
    step_attribution,
    step_give_back,
    step_power,
    step_uniformity,
    trade_from_export,
)
from core.self_improve_bars import BarsProvider


def _rules(*, price: float, stop: float, cap: float, qty: float = 100.0) -> dict:
    return {
        "schema_version": 1,
        "stage": "fill",
        "engine_sha256": engine_hash(),
        "stop_loss": stop,
        "stop_loss_on_close": False,
        "take_profit": 120.0,
        "trailing_stop_pct": 0.16,
        "trailing_stop_mode": "highest_close",
        "trailing_stop_on_close": False,
        "stop_loss_pct_cap": cap,
        "reclaim_exit": False,
        "reclaim_lower_rail": None,
        "exit_fill_at_close": False,
        "trailing_ref_after_check": True,
        "exit_order": "stop_first",
        "neckline": None,
        "neckline_break_direction": None,
        "exit_bars_after_neckline_break": None,
        "exit_bars_after_entry": None,
        "trailing_activation_pct": 0.16,
        "time_exit_only_unfavorable": False,
        "time_exit_min_mfe_pct": None,
        "execution_model": "causal-v1",
        "action": "BUY",
        "qty": qty,
        "price": price,
    }


def _trade(
    symbol: str,
    *,
    pattern: str = "double_bottom",
    action: str = "BUY",
    qty: float = 100.0,
    entry: float = 100.0,
    stop: float = 90.0,
    exit_price: float = 92.0,
    reason: str = "stop_loss",
    decision: str = "2026-01-02",
    opened: str = "2026-01-05",
    closed: str = "2026-01-06",
    marks: list[dict] | None = None,
    txn: float = 0.001,
) -> dict:
    # Mirror the engine: the initial stop is the nearer of the structural stop
    # and entry*(1 +/- cap), which is exactly what makes F1 visible.
    cap = 0.08
    capped = entry * (1 - cap) if action == "BUY" else entry * (1 + cap)
    effective = max(stop, capped) if action == "BUY" else min(stop, capped)
    risk = abs(entry - effective)
    move = (exit_price - entry) if action == "BUY" else (entry - exit_price)
    entry_fee = entry * qty * txn
    exit_fee = exit_price * qty * txn
    pnl_dollars = move * qty - entry_fee - exit_fee
    return {
        "market": "us",
        "symbol": symbol,
        "action": action,
        "pattern": pattern,
        "qty": qty,
        "entry": entry,
        "exit": exit_price,
        "stop": stop,
        "target": 120.0,
        "pnl": pnl_dollars,
        "pnl_pct": (move - entry_fee / qty - exit_fee / qty) / entry * 100,
        "r": move / risk,
        "hold_bars": 1,
        "exit_reason": reason,
        "decision_date": decision,
        "sim_opened": opened,
        "sim_closed": closed,
        "requested_rules": _rules(price=entry, stop=stop, cap=cap),
        "resolved_rules": _rules(price=entry, stop=stop, cap=cap),
        "entry_fee_paid": entry_fee,
        "daily_marks": marks or [
            {"date": "2026-01-05", "r": 0.0, "close": entry, "status": "OPEN"},
            {"date": "2026-01-06", "r": move / risk, "close": exit_price, "status": reason},
        ],
    }


def _book(trades: list[dict], *, initial: float = 100_000.0, cash_shift: float = 0.0) -> dict:
    pnl = sum(t["pnl"] for t in trades)
    fees = 0.0
    for t in trades:
        qty, entry, exit_price = t["qty"], t["entry"], t["exit"]
        txn = t["entry_fee_paid"] / (entry * qty) if entry * qty else 0.0
        fees += t["entry_fee_paid"] + exit_price * qty * txn
    return {
        "market": "us",
        "initial_capital": initial,
        "cash": initial + pnl + cash_shift,
        "metrics": {"fees": fees},
        "settings": {"patterns_v2": True, "volume_gate": False},
        "scan_stats": {"sim_days": 3},
        "closed_trades": trades,
        "open_positions": [],
    }


def _export(book: dict) -> dict:
    return {"books": [book]}


def test_calibration_gate_reconciles_r_times_risk_to_cash():
    book = _book([_trade("AAA"), _trade("BBB", exit_price=121.0, reason="take_profit")])
    gate = calibration_gate(book)
    assert gate["passed"] is True
    assert gate["residual"] == pytest.approx(0.0, abs=0.01)
    assert gate["hurdle_r_median"] == pytest.approx(0.025, abs=1e-3)

def test_calibration_gate_fails_closed_on_a_broken_export():
    book = _book([_trade("AAA")], cash_shift=-500.0)
    gate = calibration_gate(book)
    assert gate["passed"] is False
    report = build_report(_export(book), arm="X")
    assert "findings_withheld" in report
    assert "metrics" not in report
    assert "Findings withheld" in render_markdown(report)


def test_metrics_lead_with_expectancy_and_net_r():
    book = _book([
        _trade("AAA"),
        _trade("BBB", exit_price=121.0, reason="take_profit"),
        _trade("CCC", exit_price=118.0, reason="target"),
    ])
    report = build_report(_export(book), arm="A0L")
    metrics = report["metrics"]
    assert metrics["n"] == 3
    assert metrics["wins"] == 2
    assert metrics["mean_r"] == pytest.approx((-1 + 2.625 + 2.25) / 3, abs=1e-4)
    lo, hi = metrics["ci95_r"]
    assert lo < metrics["mean_r"] < hi
    assert metrics["net_mean_r"] < metrics["mean_r"]
    assert metrics["exit_reason_breakdown"]["stop_loss"] == 1
    assert report["power"]["mde_r"] is not None


def test_uniformity_detects_the_cap_not_the_pattern():
    losers = [
        _trade("AAA", entry=100.0, stop=85.0, exit_price=92.0),
        _trade("BBB", entry=50.0, stop=42.0, exit_price=46.0),
    ]
    for row in losers:
        row["pnl_pct"] = -8.0
    uniformity = step_uniformity({"closed_trades": losers})
    assert uniformity["binds_cap"] is True
    assert uniformity["distinct_loser_pnl_pct"] == 1
    assert uniformity["trades_at_minus_one_r"] == 2


def test_attribution_leads_with_the_residual_when_one_trade_dominates():
    book = _book([
        _trade("NOW", exit_price=121.0, reason="take_profit"),
        _trade("AAA"),
        _trade("BBB"),
    ])
    attribution = step_attribution(book)
    assert attribution["single_trade_dominates"] is True
    assert attribution["residual_n"] == 2
    assert attribution["residual_dollars"] < 0


def test_give_back_reads_marks_not_just_the_exit():
    marks = [
        {"date": "2026-01-05", "r": 0.0, "close": 100.0},
        {"date": "2026-01-06", "r": 3.0, "close": 130.0},
        {"date": "2026-01-07", "r": 1.0, "close": 110.0},
    ]
    book = _book([_trade("AAA", exit_price=110.0, reason="trailing_stop", marks=marks)])
    give_back = step_give_back(book)
    assert give_back["max_give_back_r"] == pytest.approx(1.75)
    assert give_back["trail_arm_r"] == pytest.approx(2.0)
    assert give_back["trail_first_stop_r"] == pytest.approx(0.0)


def test_bh_qvalues_are_monotone_and_at_least_the_p_value():
    qs = bh_qvalues([0.01, 0.04, 0.03, None])
    assert qs[3] is None
    values = [q for q in qs if q is not None]
    assert values == sorted(values)
    assert all(q >= p for q, p in zip(values, [0.01, 0.03, 0.04]))


def test_power_statement_names_the_sample_it_would_need():
    sd = 1.37
    assert mde(sd, 9) == pytest.approx(1.44, abs=0.05)
    assert n_for_effect(0.5, sd) == pytest.approx(59, abs=2)
    assert n_for_effect(0.4, sd) == pytest.approx(92, abs=2)
    assert n_for_effect(0.3, sd) == pytest.approx(164, abs=2)
    assert n_for_effect(0.2, sd) == pytest.approx(368, abs=3)
    assert "too small" in step_power({"closed_trades": [_trade("AAA")]})["statement"]
    varied = _book([
        _trade("AAA", exit_price=92.0),
        _trade("BBB", exit_price=121.0, reason="take_profit"),
        _trade("CCC", exit_price=110.0, reason="trailing_stop"),
        _trade("DDD", exit_price=96.0),
    ])
    assert "unresolved" in step_power(varied)["statement"]


def test_missing_bars_are_reported_not_invented(tmp_path):
    book = _book([_trade("AAA"), _trade("BBB")])
    provider = BarsProvider(tmp_path / "empty", market="us")
    report = build_report(_export(book), arm="A0L", provider=provider, simulate=False)
    assert report["metrics"]["n"] == 2
    assert report["stop_realism"]["n"] == 0
    assert report["stop_realism"]["missing_bars"] == ["AAA", "BBB"]
    assert report["gates"]["cohorts"] is None


def test_bars_cache_drives_atr_and_buckets(tmp_path):
    rows = []
    price = 100.0
    for day in range(1, 61):
        date = f"2026-01-{day:02d}"
        rows.append({"date": date, "open": price, "high": price + 2.0,
                     "low": price - 2.0, "close": price, "volume": 1_000_000})
    (tmp_path / "AAA.json").write_text(json.dumps(rows), encoding="utf-8")
    book = _book([_trade("AAA", decision="2026-01-30")])
    provider = BarsProvider(tmp_path, market="us")
    report = build_report(_export(book), arm="A0L", provider=provider, simulate=False)
    assert report["stop_realism"]["n"] == 1
    assert report["stop_realism"]["ratio_median"] == pytest.approx(2.0, abs=0.05)
    assert report["buckets"]["families"]["price"]["cells"][0]["bucket"] == "100+"
    assert report["buckets"]["families"]["atr"]["cells"][0]["bucket"] == "0.04-0.06"


def test_trade_reconstruction_matches_the_engine_r():
    row = _trade("AAA")
    trade = trade_from_export(row)
    from core.backtester import trade_r_multiple

    assert trade_r_multiple(trade, trade.exit_price) == pytest.approx(row["r"])


def test_export_price_rounding_is_not_reported_as_field_map_drift():
    row = _trade("AAA")
    # 4 dp price rounding moves r by ~1e-4; that is not a mapping defect.
    row["r"] = row["r"] + 2e-4
    book = _book([row])
    report = build_report(_export(book), arm="A0L", simulate=False)
    assert report["metrics"]["export_r_drift"] == []


def test_a_genuine_r_mismatch_is_flagged():
    row = _trade("AAA")
    row["r"] = -0.5   # cash still reconciles; the field map does not
    book = _book([row])
    report = build_report(_export(book), arm="A0L", simulate=False)
    assert report["metrics"]["export_r_drift"][0]["symbol"] == "AAA"


def test_validation_reports_split_half_folds_and_holdout():
    from core.self_improve_analysis import step_validation

    trades = [
        _trade("AAA", decision="2026-01-05", exit_price=92.0),
        _trade("BBB", decision="2026-02-05", exit_price=121.0, reason="take_profit"),
        _trade("CCC", decision="2026-03-05", exit_price=92.0),
        _trade("DDD", decision="2026-04-05", exit_price=121.0, reason="take_profit"),
        _trade("EEE", decision="2026-08-05", exit_price=92.0),
        _trade("FFF", decision="2026-10-05", exit_price=121.0, reason="take_profit"),
    ]
    result = step_validation({"closed_trades": trades})
    assert result["available"] is True
    assert result["window"] == {"first": "2026-01-05", "last": "2026-10-05"}
    total = result["odd_sessions"]["n"] + result["even_sessions"]["n"]
    assert total == 6
    assert result["first_half"]["n"] + result["second_half"]["n"] == 6
    assert result["holdout"]["n"] == 2
    assert len(result["folds"]) == 6
    assert result["fold_sign_agreement"].endswith("/6")
    assert "purged walk-forward" in result["caveat"]


def test_validation_without_dates_is_unavailable_not_guessed():
    from core.self_improve_analysis import step_validation

    trade = _trade("AAA")
    trade.pop("decision_date")
    trade.pop("sim_opened")
    assert step_validation({"closed_trades": [trade]})["available"] is False


def test_a_quiet_book_analyses_and_renders(tmp_path):
    """Zero trades is a result (§4.1), not a crash."""
    book = _book([])
    provider = BarsProvider(tmp_path / "empty", market="us")
    report = build_report(_export(book), arm="A0-500", provider=provider, simulate=False)
    assert report["calibration"]["passed"] is True
    assert report["metrics"]["n"] == 0
    assert "no closed trades" in report["attribution"]["statement"]
    assert report["validation"]["available"] is False
    markdown = render_markdown(report)
    assert "no closed trades" in markdown
    json.dumps(report, default=str)


def test_report_json_is_serializable_and_complete(tmp_path):
    book = _book([_trade("AAA"), _trade("BBB", exit_price=121.0, reason="take_profit")])
    report = build_report(_export(book), arm="A0L", simulate=False)
    for section in ("calibration", "metrics", "uniformity", "give_back",
                    "fill_geometry", "attribution", "power", "buckets", "gates"):
        assert section in report
    json.dumps(report, default=str)
    markdown = render_markdown(report)
    for header in ("§6.0", "§6.1", "§6.2", "§6.6", "§6.8", "§6.9", "§6.11", "§6.12"):
        assert header in markdown
