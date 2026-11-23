"""Source 115 confirmation, frozen levels and daily short execution."""
from __future__ import annotations

import pandas as pd
import pytest

from core.experiments.adapters import variants
from core.experiments.history import frame
from core.experiments.replay import replay
from core.test_experiments import bars, request


def setup_tape():
    rows = bars(55, flat=True)
    weeks = pd.to_datetime([r["date"] for r in rows]).to_period("W-FRI")
    groups = [[i for i, week in enumerate(weeks) if week == w] for w in weeks.unique()]
    rows[groups[2][1]].update(high=108, low=80)
    i = groups[6][2]
    rows[i-2].update(open=107.1, close=107.5, high=108, low=106.5)
    rows[i-1].update(open=107.3, close=107.8, high=108.1, low=106.8)
    rows[i].update(open=108, close=105, high=108.2, low=104)
    rows[i+1].update(open=104.5, close=102, high=106, low=100)
    return rows, i


def run(rows, i, **changes):
    req = request(start_date=rows[i]["date"], end_date=rows[i+2]["date"], short_policy="assume-borrow",
                  txn_cost_pct=0, slippage_pct=0, borrow_rate=0, participation=1, **changes)
    return replay(115, "TEST", frame(rows), req)


def test_completed_levels_and_candle_confirmation():
    rows, i = setup_tape()
    panel, = variants(115, frame(rows))
    assert panel.entry[i] == -1 and max(panel.entry) == 0
    levels = panel.evidence(i)
    assert levels["resistance"] == 108 and levels["take_profit"] == 80
    assert levels["stop_loss"] == pytest.approx(108.2 * 1.001)
    for row in rows[i+1:]:
        row.update(high=320, low=2)
    assert variants(115, frame(rows[:i+1]))[0].evidence(i) == variants(115, frame(rows))[0].evidence(i) == levels
    for change in ({"open": 107.7}, {"close": 107.4}, {"open": 104}):
        altered = [dict(r) for r in rows]
        altered[i].update(**change)
        assert not variants(115, frame(altered))[0].entry[i]
    rows[i-2].update(close=101, high=102, low=99)
    assert not variants(115, frame(rows))[0].entry[i]


@pytest.mark.parametrize("bar,reason,price", [
    ({"high": 109, "low": 77}, "resistance-stop", 108.2 * 1.001),
    ({"open": 115, "high": 120}, "resistance-stop", 115),
    ({"open": 75, "low": 74, "close": 79}, "support-target", 75),
    ({"low": 79}, "support-target", 80),
])
def test_short_bracket_exit_and_gaps(bar, reason, price):
    rows, i = setup_tape()
    rows[i+2].update(**bar)
    trade, = run(rows, i)["trades"]
    assert trade["action"] == "SELL" and trade["signal_date"] == rows[i]["date"]
    assert trade["entry_date"] == rows[i+1]["date"] and trade["entry_price"] == 104.5
    assert trade["exit_date"] == rows[i+2]["date"] and trade["exit_reason"] == reason
    assert trade["exit_price"] == pytest.approx(price)
    assert trade["stop_loss"] == trade["evidence"]["stop_loss"] and trade["take_profit"] == 80
    assert trade["r"] == pytest.approx((104.5-price)/(trade["stop_loss"]-104.5))


def test_protection_on_entry_day_and_gap_invalidating_setup():
    rows, i = setup_tape()
    rows[i+1]["low"] = 79
    trade, = run(rows, i)["trades"]
    assert trade["exit_date"] == trade["entry_date"] and trade["exit_price"] == 80
    rows[i+1].update(open=85, low=84)
    result = run(rows, i)
    assert not result["trades"] and not result["positions"]
    assert any(r["status"] == "rejected" for r in result["logs"])


def test_new_rules_can_retest_a_saved_tape_under_a_different_engine(tmp_path):
    from core.experiments.service import ExperimentService
    from core.experiments.store import ExperimentStore, packed

    rows, i = setup_tape()
    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=lambda *_: ["XYZ"], loader=lambda *_: rows)
    folder = next(s["id"] for s in service.catalog() if s["number"] == 115)
    req = request(start_date=rows[i]["date"], end_date=rows[i+2]["date"], short_policy="assume-borrow", source_ids=[folder])
    first = service.submit(req, background=False)
    before = first["progress"]["dataset_sha256"]
    with service.store.connect() as con:
        con.execute("UPDATE batches SET progress=? WHERE id=?", (packed({**first["progress"], "engine_sha256": "older"}), first["id"]))
    service.loader = lambda *_: pytest.fail("A frozen retest read fresh history")
    again = service.submit(req.model_copy(update={"idempotency_key": "new-engine", "history_batch_id": first["id"]}), background=False)
    assert again["state"] == "completed" and again["progress"]["dataset_sha256"] == before
    assert again["progress"]["frozen_inputs_batch_id"] == first["id"]
    assert again["runs"][0]["summary"] == first["runs"][0]["summary"]
    with pytest.raises(ValueError, match="original market, dates and universe"):
        service.submit(req.model_copy(update={"history_batch_id": first["id"], "symbols": ["NEW"]}))


@pytest.mark.parametrize("edited", [True, False])
def test_upgrade_only_advances_untouched_legacy_seeds(tmp_path, edited):
    from core.experiments.contracts import ExpectedParent, RevisionBundle, SourcePins
    from core.experiments.service import ExperimentService
    from core.experiments.store import ExperimentStore
    from core.experiments.strategy_validation import revision_scope

    service = ExperimentService(ExperimentStore(tmp_path))
    folder = next(s["id"] for s in service.catalog() if s["number"] == 115)
    source = service.checked_source(folder)
    old_pins = SourcePins(writeup_sha256=source["writeup_sha256"], plan_sha256=source["plan_sha256"],
                          execution_policy="research-hold20-v3", adapter_version="experiments-v3", family_id="candle-color")
    original = service.store.initialize_workspace(folder, RevisionBundle.from_files({"notes.md": b"Historical proxy", "strategy.py": b"# original"}), old_pins)
    if edited:
        draft, _ = service.store.publish_candidate(ExpectedParent(source_id=folder, revision_id=original.draft_id),
                                                   RevisionBundle.from_files({"notes.md": b"Custom draft", "strategy.py": b"# draft"}))
    upgraded = service.open_workspace(folder)
    assert original.baseline_id in service.store.checkpoints(folder)
    assert original.baseline_id != upgraded.baseline_id
    assert service.store.revision(folder, upgraded.baseline_id).pins.execution_policy == "trade-dna-weekly-daily-v1"
    assert upgraded.draft_id == (draft.revision_id if edited else upgraded.baseline_id)
    assert revision_scope(source, service.store.revision(folder, original.baseline_id)) == (
        "research-hold20-v3", frozenset({-1, 1}), None)
    assert service.open_workspace(folder) == upgraded
    assert len(service.store.checkpoints(folder)) == 2
