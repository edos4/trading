"""Regressions from the execution and measurement audit."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from core.experiments.history import normalize_bars



def timed_gap_replay(symbol, df, req):
    """Exercise the trusted timed policy used by historical research revisions."""
    from unittest.mock import patch

    import numpy as np
    from core.experiments.adapters import book
    from core.experiments.replay import replay

    def panels(number, frame):
        high, low = frame.high.to_numpy(), frame.low.to_numpy()
        entries = np.zeros(len(frame), dtype=int)
        entries[2:] = np.where(low[2:] > high[:-2], 1, np.where(high[2:] < low[:-2], -1, 0))
        return [book("fvg-geometry", 2, entries, lambda i: {})]

    with patch("core.experiments.replay.variants", panels):
        return replay(48, symbol, df, req)


def test_quarantine_holiday_weekend_and_ambiguous_monthly_bars():
    def print_at(day, hour, minute, **extra):
        ts = datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=ZoneInfo("America/New_York"))
        return dict(ts=int(ts.timestamp()), date=day, open=1, high=5, low=1, close=5, volume=500, **extra)

    rows = [print_at("2026-01-01", 0, 0), print_at("2026-01-02", 9, 30),
            print_at("2026-02-01", 0, 0), print_at("2026-04-01", 0, 0),
            print_at("2026-04-02", 9, 30, interval="1mo"),
            print_at("2026-04-06", 0, 0, interval="1d")]
    issues = []
    clean = normalize_bars(rows, "us", date(2026, 4, 10), issues=issues)
    assert [r["date"] for r in clean] == ["2026-01-02", "2026-04-06"]
    assert {r["ts"] for r in issues} == {rows[i]["ts"] for i in (0, 2, 3, 4)}


def test_daily_liquidity_proxy_has_causal_size_and_rejects_impossible_fills():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(35, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], txn_cost_pct=0,
                  slippage_pct=0, participation=.002)
    def run(volume):
        rows[5]["volume"] = volume
        return timed_gap_replay("TEST", frame(rows), req)
    for v in (100, 1000000):
        trade = run(v)["trades"][0]
        assert trade["entry_filled_qty"] == trade["exit_filled_qty"] == 19
        assert trade["entry_requested_qty"] > 19
    for v in (0, 18):
        assert any(log["date"] == rows[5]["date"] and log.get("filled_qty") == 0 for log in run(v)["logs"])
    rows[25]["volume"] = 0
    result = run(10000)
    assert result["trades"][0]["exit_date"] == rows[26]["date"]


def test_independent_books_aggregate_concurrent_capital_without_reference_nav():
    from core.experiments.service import _empty_summary, _merge, _present
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(32, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    rows[7].update(low=94, close=95)
    req = request(start_date=rows[4]["date"], end_date=rows[8]["date"], initial_capital=10000)
    summary = _empty_summary({"kind": "trades"})
    for symbol in ("AAA", "BBB"):
        _merge(summary, timed_gap_replay(symbol, frame(rows), req))
    small = _present(summary, req)
    large = _present(summary, req.model_copy(update={"initial_capital": 1000000}))
    assert small == large
    m = small["variants"]["fvg-geometry"]
    assert m["max_drawdown_pct"] is None and m["max_drawdown_cash"] > 0
    assert m["peak_committed_basis"] > req.initial_capital
    assert all(point["equity"] is None for point in small["equity"]["fvg-geometry"])


def test_session_hold_and_missing_next_open():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(45, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], txn_cost_pct=0, slippage_pct=0)
    trade = timed_gap_replay("X", frame(rows[:12]+rows[15:]), req)["trades"][0]
    assert trade["exit_date"] == trade["scheduled_exit"] == rows[25]["date"]
    assert (trade["elapsed_sessions"], trade["bars"]) == (20,17)
    missing = timed_gap_replay("X", frame(rows[:5]+rows[6:]), req)
    assert any(x["status"]=="expired" and x["signal_date"]==rows[4]["date"] for x in missing["logs"])
    assert not any(t["signal_date"]==rows[4]["date"] for t in missing["trades"])
    assert any(o["date"] == rows[4]["date"] and not o["complete"] for o in missing["outcomes"])


def test_gap_down_cannot_increase_a_queued_share_order():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(32, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    rows[5].update(low=69, open=70)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], participation=1,
                  txn_cost_pct=0, slippage_pct=0)
    r = timed_gap_replay("X", frame(rows), req)
    assert r["signals"][0]["requested_qty"] == r["trades"][0]["qty"] == 97
    rows[5].update(open=140, high=141)
    r = timed_gap_replay("X", frame(rows), req)
    assert r["trades"][0]["entry_requested_qty"] == 97 and r["trades"][0]["qty"] == 71


def test_borrow_assumption_and_daily_accrual():
    import pytest
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(32, flat=True)
    rows[4].update(low=95, open=96, high=97, close=96)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], txn_cost_pct=0, slippage_pct=0)
    assert timed_gap_replay("X", frame(rows), req)["signals"][0]["status"] == "ineligible"
    result = timed_gap_replay("X", frame(rows), req.model_copy(update={"short_policy":"assume-borrow", "borrow_rate":.365}))
    t = result["trades"][0]
    days = (date.fromisoformat(t["exit_date"]) - date.fromisoformat(t["entry_date"])).days
    assert t["borrow_fee"] == pytest.approx(.001 * days * t["qty"] * t["entry_price"])
    assert t["pnl"] == pytest.approx((t["entry_price"]-t["exit_price"])*t["qty"] - t["borrow_fee"])


def test_ph_band_boundaries_and_dated_seller_tax():
    import pytest
    from core.market import pse_execution_price
    from core.experiments.history import frame
    from core.experiments.replay import fee_rate, replay
    from core.test_experiments import bars, request

    assert pse_execution_price(9.994995, buy=True) == 10
    assert pse_execution_price(9.994995, buy=False) == 9.99
    assert pse_execution_price(.00995, buy=False) == .0099
    req = request(market="ph", initial_capital=1000000, position_notional=100000,
                  start_date="2019-06-03", end_date="2019-06-07", participation=1)
    rows = bars(5, flat=True)
    for row in rows:
        row.update(open=9.99, high=10, low=9.98, close=10, volume=1000000)
    rows[0].update(high=9.97, low=9.96, open=9.96, close=9.97)
    pos = timed_gap_replay("TEST.PS", frame(rows), req)["positions"][0]
    assert pos["entry_price"] == 10 and pos["qty"] % 100 == 0
    assert pos["qty"] * pos["entry_price"] + pos["entry_fee"] <= req.position_notional
    for day, tax in ((date(2017,12,29),.005), (date(2025,6,30),.006), (date(2025,7,1),.001)):
        assert fee_rate(req,day,buy=False) - fee_rate(req,day,buy=True) == pytest.approx(tax)


def test_spy_prior_trail_close_and_gap_evidence():
    import numpy as np
    from unittest.mock import patch
    from core.experiments.adapters import Variant
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(10, flat=True)
    for row in rows:
        row.update(open=100, high=102, low=99, close=100)
    rows[3].update(close=110, high=110)
    rows[4].update(low=100, close=106, high=110)
    rows[5].update(close=104, high=106)
    rows[6].update(open=80, low=78)
    entries = np.zeros(10, dtype=int)
    entries[1] = 1
    v = Variant("spy-breakout", 1, entries, np.zeros(10, dtype=bool), lambda i: {"atr14":2},
                kind="trades", policy={"finite_account":True,"risk_fraction":.005,"trail_atr":2.5,
                                       "atr":np.full(10,2)})
    req = request(start_date=rows[1]["date"], end_date=rows[-1]["date"], txn_cost_pct=0, slippage_pct=0, participation=.1)
    with patch("core.experiments.replay.variants", return_value=[v]):
        r = replay(40,"SPY",frame(rows),req)
    t = r["trades"][0]
    assert t["initial_stop"] == 95 and t["exit_trigger"]["active_stop"] == 105
    assert t["exit_trigger"]["date"] == rows[5]["date"] and t["exit_trigger"]["close"] == 104
    assert t["exit_price"] == 80 and t["exit_reason"] == "atr-trail" and t["r"] == -4
    assert r["variants"]["spy-breakout"]["loss_r_over_2"] == 1


def test_missing_final_session_keeps_last_traded_mark():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(10, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    rows[7].update(high=501, close=500, volume=0)
    req = request(start_date=rows[4]["date"], end_date=rows[9]["date"], end_policy="force-close")
    result = timed_gap_replay("X", frame(rows[:8]), req)
    pos = result["positions"][0]
    assert not result["trades"] and pos["current"] == rows[6]["close"]
    assert pos["mark_date"] == rows[6]["date"] and pos["mark_age_days"] > 0
    assert pos["valuation"] == "stale; security status unresolved"
    assert result["variants"]["fvg-geometry"]["stale_exposure"] == pos["value"]
    assert any("final-session" in row.get("reason", "") for row in result["logs"])


def test_evaluable_session_stops_at_the_last_closed_session(monkeypatch):
    from datetime import date
    from core.experiments.history import evaluable_session, is_session

    closed = date(2026, 11, 17)
    monkeypatch.setattr("core.experiments.history.last_closed_session_date", lambda *args, **kwargs: closed)
    assert is_session("us", closed)
    assert evaluable_session("us", date(2026, 11, 18)) == closed
    assert evaluable_session("us", date(2021, 11, 30)) == date(2021, 11, 30)
    # last_closed_session_date does not skip US holidays; the evaluable session does.
    monkeypatch.setattr("core.experiments.history.last_closed_session_date", lambda *args, **kwargs: date(2026, 1, 19))
    assert evaluable_session("us", date(2026, 1, 20)) == date(2026, 1, 16)


def test_unclosed_end_date_is_the_last_traded_close(monkeypatch):
    from core.experiments.history import frame, shift_session
    from core.experiments.replay import replay
    from core.test_experiments import bars, request
    from datetime import date

    rows = bars(10, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    closed = date.fromisoformat(rows[-1]["date"])
    monkeypatch.setattr("core.experiments.history.last_closed_session_date", lambda *args, **kwargs: closed)
    end = shift_session("us", closed, 1)
    req = request(start_date=rows[4]["date"], end_date=end)
    result = timed_gap_replay("X", frame(rows), req)
    pos = result["positions"][0]
    assert pos["mark_date"] == rows[-1]["date"]
    assert pos["valuation"] == "last traded close"
    assert pos["liquidation_pnl_estimate"] is not None
    assert result["variants"]["fvg-geometry"]["stale_exposure"] == 0


def test_bar_missing_on_the_last_closed_session_stays_unresolved(monkeypatch):
    from datetime import date
    from core.experiments.history import frame, shift_session
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(10, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    closed = date.fromisoformat(rows[-1]["date"])
    monkeypatch.setattr("core.experiments.history.last_closed_session_date", lambda *args, **kwargs: closed)
    req = request(start_date=rows[4]["date"], end_date=shift_session("us", closed, 1), end_policy="force-close")
    result = timed_gap_replay("X", frame(rows[:8]), req)
    pos = result["positions"][0]
    assert pos["mark_date"] < closed.isoformat()
    assert pos["valuation"] == "stale; security status unresolved"
    assert result["variants"]["fvg-geometry"]["stale_exposure"] == pos["value"]
    assert not any(row.get("exit_reason") == "end-date-liquidation" for row in result["trades"])


def test_force_close_liquidates_the_last_closed_session(monkeypatch):
    from datetime import date
    from core.experiments.history import frame, shift_session
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(10, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    closed = date.fromisoformat(rows[-1]["date"])
    monkeypatch.setattr("core.experiments.history.last_closed_session_date", lambda *args, **kwargs: closed)
    req = request(start_date=rows[4]["date"], end_date=shift_session("us", closed, 1), end_policy="force-close")
    result = timed_gap_replay("X", frame(rows), req)
    assert result["trades"] and result["trades"][-1]["exit_reason"] == "end-date-liquidation"
    assert result["trades"][-1]["exit_date"] == closed.isoformat()
    assert not result["positions"]


def test_short_mark_and_estimated_cover_cost():
    import pytest
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(8, flat=True)
    rows[4].update(low=95, open=96, high=97, close=96)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], short_policy="assume-borrow",
                  txn_cost_pct=.001, slippage_pct=.002)
    p = timed_gap_replay("X", frame(rows), req)["positions"][0]
    assert p["signed_exposure"] == -p["value"]
    cover = p["current"] * 1.002
    assert p["liquidation_pnl_estimate"] == pytest.approx(p["unrealized_pnl"] -
        (cover-p["current"] + cover*.001)*p["qty"])


def test_distribution_and_no_loss_profit_factor():
    from core.experiments.service import _empty_summary, _merge, _present
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(32, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    req = request(start_date=rows[4]["date"], end_date=rows[26]["date"], txn_cost_pct=0, slippage_pct=0)
    summary = _empty_summary({"kind":"trades"})
    for symbol, exit_price in (("A",100), ("B",110), ("C",200)):
        rows[25].update(open=exit_price,high=exit_price+1)
        _merge(summary,timed_gap_replay(symbol,frame(rows),req))
    stats = _present(summary,req,final=True)["variants"]["fvg-geometry"]
    assert stats["p05_pnl"] < stats["median_pnl"] < stats["p95_pnl"]
    assert stats["profit_factor_status"] == "profits without losses"
    assert list(stats["best_symbols"]) == ["C","B","A"]
    assert abs(stats["realized_without_best_three"]) < .000001


def test_entry_funnel_reconciles():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request
    from core.experiments.adapters import SPECS

    req = request()
    r = replay(368,"TEST",frame(bars()),req)
    m = r["variants"]["average-cross-context"]
    f = m["funnel"]
    assert f["raw"] == f["suppressed"] + f["ineligible"] + f["eligible"]
    assert f["filled"] == f["open"] + f["closed"]
    assert f["queued"] == f["filled"] + f["expired"] + f["rejected"]
    assert f["ineligible"] > 0 and f["exit_signals"] > 0
    assert SPECS[431]["requires_borrow"] and SPECS[431]["markets"] == ["us"]


def test_indicator_evidence_identifies_the_firing_branch():
    from core.experiments.adapters import variants, SPECS
    from core.experiments.history import frame
    from core.test_experiments import bars

    df = frame(bars(700))
    panel = variants(406, df)[-1]
    for i in range(panel.warmup, len(df)):
        evidence = panel.evidence(i)
        assert bool(panel.entry[i]) == (evidence["crossed_up"] or evidence["price_above_100"])
    for v in variants(56, df):
        assert v.evidence(100)["branch"] == v.name
    assert SPECS[56]["parameters"]["outcome_horizons"] == [20]


def test_cross_symbol_chronology_survives_page_boundary(tmp_path):
    from core.experiments.store import ExperimentStore
    st = ExperimentStore(tmp_path)
    for symbol,days in (("A",["2025-06-01","2025-06-03"]), ("B",["2025-06-01","2025-06-02"])):
        st.save_result("b","s",symbol,{"signals":[{"date":d,"symbol":symbol} for d in days]})
    one = st.evidence("b","s","signals",limit=2,chronological=True)
    two = st.evidence("b","s","signals",after=one["next"],chronological=True)
    rows = one["rows"] + two["rows"]
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    assert len({r["cursor"] for r in rows}) == one["total"] == 4


def test_matched_control_and_finite_buy_hold_use_same_execution():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request
    rows = bars(65, flat=True)
    rows[25].update(low=102, open=103, high=104, close=103)
    req = request(start_date=rows[25]["date"], end_date=rows[-1]["date"], participation=1)
    result = timed_gap_replay("X",frame(rows),req)
    t = result["trades"][0]
    control = result["control"]["trades"][0]
    assert t["action"] == control["action"]
    assert control["entry_date"] == rows[31]["date"] and control["elapsed_sessions"] == 20
    spy = replay(40,"SPY",frame(rows),req)["control"]
    assert len(spy["positions"]) == 1 and not spy["trades"]
    assert spy["positions"][0]["entry_date"] == rows[26]["date"]


def test_holdout_mutation_leaves_training_evidence_unchanged():
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request
    rows = bars(450)
    req = request(start_date=rows[12]["date"], holdout_start=rows[300]["date"], end_date=rows[-1]["date"])
    first = replay(368,"X",frame(rows),req)
    for row in rows[300:]:
        row.update(open=40,low=39,high=41,close=40)
    second = replay(368,"X",frame(rows),req)
    untouched = first.pop("holdout")
    changed = second.pop("holdout")
    assert first == second and untouched != changed
    assert all(t["signal_date"] >= str(req.holdout_start) for t in untouched["trades"])
    assert all(o["outcome_date"] < str(req.holdout_start) for o in first["outcomes"] if o["complete"])


def test_performance_reconciles_overlapping_longs_shorts_and_costs(monkeypatch):
    import numpy as np
    import pytest
    from core.experiments.adapters import Variant
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.experiments.service import _empty_summary, _merge, _present
    from core.test_experiments import bars, request

    rows = bars(6, flat=True)
    for row, opening, closing in zip(rows, [100, 100, 100, 110, 110, 95], [100, 100, 120, 110, 95, 97]):
        row.update(open=opening, close=closing, high=max(opening, closing), low=min(opening, closing))
    req = request(start_date=rows[0]["date"], end_date=rows[-1]["date"], position_notional=1050,
                  txn_cost_pct=.01, slippage_pct=.01, short_policy="assume-borrow", borrow_rate=.365)
    summary = _empty_summary({"kind": "trades"})
    for symbol, side, closes in (("A", 1, True), ("B", -1, True), ("C", -1, False)):
        panel = Variant("book", 0, np.array([side, 0, 0, 0, 0, 0]), np.array([0, 0, closes, 0, 0, 0]),
                        lambda i: {}, kind="trades")
        monkeypatch.setattr("core.experiments.replay.variants", lambda *_: [panel])
        _merge(summary, replay(406, symbol, frame(rows), req))
    view = _present(summary, req, final=True)
    stats = view["variants"]["book"]
    # Ten shares per order. A closes at 108.90, B covers at 111.10,
    # and C stays short through Monday at 97, six calendar days after entry.
    expected = dict(realized_pnl=-85.98, unrealized_pnl=4.16, net_pnl=-81.82, gross_pnl=30,
                    execution_shortfall=52, fees=51.9, borrow_fees=7.92, turnover=5190,
                    long_pnl=58.01, short_pnl=-139.83, gross_exposure=970, net_exposure=-970,
                    peak_committed_basis=3019.90, max_drawdown_cash=261.88, evaluated_symbols=3,
                    eligible_symbol_days=18, trade_count=2, open_count=1, wins=1, win_rate=.5,
                    profit_factor=58.01/143.99, expectancy=-42.99, median_pnl=-42.99,
                    p05_pnl=-133.89, p95_pnl=47.91, realized_without_best_three=0)
    for key, value in expected.items():
        assert stats[key] == pytest.approx(value), key
    assert stats["worst_symbol"] == pytest.approx({"B": -143.99})
    assert stats["average_r"] is None and stats["max_drawdown_pct"] is None
    points = view["equity"]["book"]
    assert points[1]["gross_exposure"] == 3000 and points[1]["net_exposure"] == -1000
    assert points[-1]["pnl"] == pytest.approx(stats["net_pnl"])


def test_rejected_open_still_evaluates_close_and_untraded_bar_cannot_trigger_stop(monkeypatch):
    import numpy as np
    from core.experiments.adapters import Variant, setup_policy
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.test_experiments import bars, request

    rows = bars(6, flat=True)
    rows[3].update(low=60, volume=0)
    panel = Variant("setup", 0, np.array([1, 1, 0, 0, 0, 0]), np.zeros(6),
                    lambda i: {"stop_loss": 110 if i == 0 else 90}, kind="trades", policy=setup_policy())
    monkeypatch.setattr("core.experiments.replay.variants", lambda *_: [panel])
    result = replay(120, "X", frame(rows), request(start_date=rows[0]["date"], end_date=rows[-1]["date"]))
    funnel = result["variants"]["setup"]["funnel"]
    assert (funnel["raw"], funnel["rejected"], funnel["filled"], funnel["open"]) == (2, 1, 1, 1)
    assert result["positions"][0]["signal_date"] == rows[1]["date"]
    assert list(result["equity"]["setup"]) == [row["date"] for row in rows]


def test_missing_sessions_accrue_short_borrow_and_keep_the_last_mark():
    import pytest
    from core.experiments.history import frame
    from core.experiments.service import _empty_summary, _merge, _present
    from core.test_experiments import bars, request

    rows = bars(15, flat=True)
    rows[4].update(low=95, open=96, high=97, close=96)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"], short_policy="assume-borrow",
                  txn_cost_pct=0, slippage_pct=0, borrow_rate=.365)
    result = timed_gap_replay("X", frame(rows[:6] + rows[8:10]), req)
    pos, = result["positions"]
    summary = _empty_summary({"kind": "trades"})
    _merge(summary, result)
    view = _present(summary, req)
    name = pos["variant"]
    for point in view["equity"][name][1:]:
        elapsed = (date.fromisoformat(point["date"]) - date.fromisoformat(pos["entry_date"])).days
        expected = pos["qty"] * (pos["entry_price"] - 100 - .001 * elapsed * pos["entry_price"])
        assert point["pnl"] == pytest.approx(expected)
        assert point["net_exposure"] == -100 * pos["qty"]
    assert [p["date"] for p in view["equity"][name]] == [r["date"] for r in rows[4:]]
    assert pos["mark_date"] == rows[9]["date"]
    assert pos["date"] == rows[-1]["date"] and pos["elapsed_sessions"] == 9
    assert pos["unrealized_pnl"] == pytest.approx(view["equity"][name][-1]["pnl"])
    assert view["variants"][name]["net_pnl"] == pytest.approx(pos["unrealized_pnl"])


def test_outcomes_keep_observable_returns_and_exclude_incomplete_excursions():
    import pytest
    from core.experiments.history import frame
    from core.experiments.service import _empty_summary, _merge, _present
    from core.test_experiments import bars, request

    rows = bars(26, flat=True)
    rows[4].update(low=102, open=103, high=104, close=103)
    rows[25].update(open=110, high=111)
    req = request(start_date=rows[4]["date"], end_date=rows[-1]["date"])
    summary = _empty_summary({"kind": "trades"})
    for symbol, history in (("A", rows), ("B", rows[:10] + rows[11:])):
        result = timed_gap_replay(symbol, frame(history), req)
        _merge(summary, result)
    outcome = _present(summary, req)["variants"]["fvg-geometry"]["outcomes"]["20"]
    assert outcome["complete"] == 2 and outcome["excursion_count"] == 1
    assert outcome["mean_return_pct"] == pytest.approx(100 * (110 / 99.8 - 1))
    assert outcome["mean_mfe_pct"] == pytest.approx(outcome["mean_return_pct"])
    assert outcome["mean_mae_pct"] == pytest.approx(100 * (98.8 / 99.8 - 1))


def test_daily_pnl_interval_includes_the_last_partial_block():
    from core.experiments.service import _block_interval
    from core.test_experiments import bars

    points = [{"date": row["date"], "pnl": 0} for row in bars(81)]
    points[-1]["pnl"] = 8100
    assert "mean_daily_pnl_95" not in _block_interval(points[:79], "us")
    interval = _block_interval(points, "us")
    lo, hi = interval["mean_daily_pnl_95"]
    assert interval["complete_blocks"] == 4 and interval["unused_tail"] == 0
    assert lo == 0 and hi >= 100


def test_finite_drawdown_preserves_small_losses_and_benchmark_first_traded_close(monkeypatch):
    import numpy as np
    import pytest
    from core.experiments.adapters import Variant
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.experiments.service import _empty_summary, _merge, _present
    from core.test_experiments import bars, request

    rows = bars(3, flat=True)
    rows[0]["volume"] = 0
    rows[2].update(open=100, close=100 - .000001)
    panel = Variant("cash", 0, np.array([0, 1, 0]), np.zeros(3), lambda i: {},
                    kind="trades", policy={"cash_account": True})
    monkeypatch.setattr("core.experiments.replay.variants", lambda *_: [panel])
    req = request(start_date=rows[0]["date"], end_date=rows[-1]["date"],
                  txn_cost_pct=0, slippage_pct=0, initial_capital=1e12)
    result = replay(40, "SPY", frame(rows), req)
    summary = _empty_summary({"kind": "trades"})
    _merge(summary, result)
    stats = _present(summary, req)["variants"]["cash"]
    assert result["control"]["positions"][0]["signal_date"] == rows[1]["date"]
    assert stats["max_drawdown_cash"] == pytest.approx(.00005)
    assert stats["max_drawdown_pct"] == pytest.approx(5e-15, abs=1e-22)
    assert stats["benchmark"]["net_pnl"] == pytest.approx(-.00005)
    assert stats["benchmark"]["net_difference"] == 0


def test_two_leg_short_counts_triggers_and_uses_each_legs_entry_cost(monkeypatch):
    import numpy as np
    import pytest
    from core.experiments.adapters import Variant, pyramid_policy
    from core.experiments.history import frame
    from core.experiments.replay import replay
    from core.experiments.service import _empty_summary, _merge, _present
    from core.test_experiments import bars, request

    rows = bars(5, flat=True)
    rows[1]["open"] = 100
    rows[2].update(open=90, low=89, close=95)
    rows[4].update(open=130, high=131)
    panel = Variant("short", 0, np.array([-1, -1, 0, 0, 0]), np.array([0, 0, 0, 1, 0]),
                    lambda i: {"stop_loss": 120}, kind="trades", policy=pyramid_policy())
    monkeypatch.setattr("core.experiments.replay.variants", lambda *_: [panel])
    req = request(start_date=rows[0]["date"], end_date=rows[-1]["date"], position_notional=1000,
                  txn_cost_pct=0, slippage_pct=0, short_policy="assume-borrow", borrow_rate=.365)
    summary = _empty_summary({"kind": "trades"})
    _merge(summary, replay(431, "X", frame(rows), req))
    stats = _present(summary, req)["variants"]["short"]
    funnel = stats["funnel"]
    assert funnel["raw"] == funnel["eligible"] == 2
    assert funnel["filled"] == funnel["additions_filled"] == funnel["closed"] == 1
    assert stats["borrow_fees"] == pytest.approx(2.4)
    assert stats["gross_pnl"] == pytest.approx(-350)
    assert stats["average_r"] == pytest.approx(-352.4 / 250)
    assert stats["loss_r_1_to_2"] == 1 and stats["peak_committed_basis"] == 950
