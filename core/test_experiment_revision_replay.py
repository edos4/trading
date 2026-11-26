"""Exact revision replay through the service and the spawned scan worker."""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from core.experiments.contracts import BatchRequest, ExpectedParent, RevisionBundle, RevisionReference
from core.experiments.history import frame
from core.experiments.python_evaluator import evaluate
from core.experiments.replay import replay
from core.experiments.service import ExperimentService
from core.experiments.store import Conflict, ExperimentStore, unpacked
from core.pattern_edit_worker import CandidateRunner
from core.test_experiment_imports import specification
from core.test_experiments import bearish_pullback_tape, reviewed_tape, vary_ohlcv


def _reviewed_worker(self, files, request, cancel=None, *, evaluator):
    assert evaluator == "experiment"
    assert files["strategy.py"].startswith(b"# Reviewed signal seed")
    with TemporaryDirectory() as working:
        root = Path(working)
        (root / "strategy.py").write_bytes(files["strategy.py"])
        (root / "request.json").write_text(json.dumps(request))
        return evaluate(root)


def _install_reviewed_worker():
    CandidateRunner.run = _reviewed_worker


def _reference(service, number):
    source_id = next(item["id"] for item in service.catalog() if item["number"] == number)
    workspace = service.open_workspace(source_id)
    seed = service.store.revision(source_id, workspace.draft_id)
    return RevisionReference(source_id=source_id, revision_id=seed.revision_id, bundle_hash=seed.bundle_hash)


def _request(reference, tape, key, *, holdout=None, **overrides):
    return BatchRequest.model_validate({"start_date": tape[1100]["date"], "end_date": tape[1540]["date"],
                                        "holdout_start": holdout, "source_ids": [reference.source_id],
                                        "symbols": ["SPY", "AAPL"], "short_policy": "assume-borrow",
                                        "idempotency_key": key, **overrides})


def _results(store, run_id):
    with store.connect() as con:
        return {row["symbol"]: unpacked(row["payload"]) for row in con.execute(
            "SELECT symbol,payload FROM results WHERE batch=?", (run_id,))}


@pytest.mark.parametrize("number", [406, 40, 431, 120])
def test_reviewed_daily_revision_matches_legacy_and_spawned_pool(tmp_path, reviewed_tape, monkeypatch, number):
    monkeypatch.setattr(CandidateRunner, "run", _reviewed_worker)
    monkeypatch.setattr(CandidateRunner, "available", lambda self: None)
    monkeypatch.setattr("core.experiments.service.ProcessPoolExecutor", lambda **kwargs: ProcessPoolExecutor(
        initializer=_install_reviewed_worker, **kwargs))
    store = ExperimentStore(tmp_path)
    service = ExperimentService(store, enumerate_symbols=lambda *_: ["SPY", "AAPL"], loader=lambda *_: reviewed_tape)
    if number == 120:
        vary_ohlcv(reviewed_tape)
    if number == 431:
        bearish_pullback_tape(reviewed_tape)
    reference = _reference(service, number)
    daily = service.checked_source(reference.source_id)
    daily.pop("native", None)
    original_id, _ = store.create(_request(reference, reviewed_tape, "legacy").model_dump(mode="json"), [daily])
    service.execute(original_id)
    original = service.snapshot(original_id)
    revision = service.submit(_request(reference, reviewed_tape, "draft", revision=reference), background=False)
    assert original["state"] == revision["state"] == "completed"
    native = _results(store, original["id"])
    assert native == _results(store, revision["id"])
    assert any(result["trades"] for result in native.values())
    if number == 431:
        trade = next(t for t in native["SPY"]["trades"] if len(t["legs"]) == 2)
        assert len(trade["legs"]) == 2 and trade["legs"][0]["index"] < trade["legs"][1]["index"]
        assert sum(leg["qty"] * leg["price"] + leg["fee"] for leg in trade["legs"]) <= 10000
    if number == 40:
        assert set(native) == {"SPY"} and native["SPY"]["control"]
        assert native["SPY"]["variants"]["spy-breakout"]["account_model"] == "finite-cash"
    service.workers = 2
    pooled = service.submit(_request(reference, reviewed_tape, "pooled", revision=reference), background=False)
    assert pooled["progress"]["scan_workers"] == 2 and pooled["state"] == "completed"
    assert native == _results(store, pooled["id"])
    assert pooled["progress"]["dataset_sha256"] == revision["progress"]["dataset_sha256"]
    detail = service.detail(revision["id"], reference.source_id)
    frozen = detail["source"]["revision"]
    assert frozen["bundle_hash"] == reference.bundle_hash and frozen["revision_id"] == reference.revision_id
    assert frozen["files"]["strategy.py"] and frozen["pins"]["writeup_sha256"]
    assert "native" not in detail["source"]
    assert "revision" not in service.detail(original["id"], reference.source_id)["source"]


def test_revision_replay_keeps_training_on_its_prefix(tmp_path, reviewed_tape, monkeypatch):
    monkeypatch.setattr(CandidateRunner, "run", _reviewed_worker)
    monkeypatch.setattr(CandidateRunner, "available", lambda self: None)
    service = ExperimentService(ExperimentStore(tmp_path))
    reference = _reference(service, 406)
    request = _request(reference, reviewed_tape, "prefix", holdout=reviewed_tape[1320]["date"], revision=reference)
    source = service._freeze_revision(service.checked_source(reference.source_id), reference, request)["revision"]
    original = replay(406, "SPY", frame(reviewed_tape), request, revision=source)
    changed = [dict(row) for row in reviewed_tape]
    for row in changed[1320:]:
        row.update({key: row[key] * 2 for key in ("open", "high", "low", "close")})
    perturbed = replay(406, "SPY", frame(changed), request, revision=source)
    assert original.pop("holdout") != perturbed.pop("holdout")
    assert original == perturbed


def test_revision_admission_fences_owner_hash_market_and_borrow(tmp_path, reviewed_tape):
    service = ExperimentService(ExperimentStore(tmp_path), loader=lambda *_: pytest.fail("Admission touched history"))
    spy, short, blocked = (_reference(service, number) for number in (40, 115, 32))
    with pytest.raises(ValueError, match="exactly one matching"):
        _request(spy, reviewed_tape, "scope", revision=short)
    for reference in (spy, short):
        with pytest.raises(ValueError, match="unsupported in the selected market"):
            service.submit(_request(reference, reviewed_tape, "ph", revision=reference, market="ph"), background=False)
    with pytest.raises(ValueError, match="assumed-borrow"):
        service.submit(_request(short, reviewed_tape, "borrow", revision=short, short_policy="exclude"), background=False)
    with pytest.raises(ValueError, match="exclude every symbol"):
        service.submit(_request(spy, reviewed_tape, "symbol", revision=spy, symbols=["AAPL"]), background=False)
    with pytest.raises(Conflict, match="hash changed"):
        service.submit(_request(spy, reviewed_tape, "hash", revision=spy.model_copy(update={"bundle_hash": "0" * 64})))
    with pytest.raises(KeyError):
        service.submit(_request(spy, reviewed_tape, "wrong-owner", revision=spy.model_copy(update={"revision_id": short.revision_id})))
    with pytest.raises(ValueError, match="notes-only"):
        service.submit(_request(blocked, reviewed_tape, "notes", revision=blocked))


def test_derived_rules_run_without_isolation_and_keep_original_blocker(tmp_path, reviewed_tape):
    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=lambda *_: ["SPY"], loader=lambda *_: reviewed_tape)
    seed = _reference(service, 32)

    def publish(notes):
        parent = ExpectedParent(source_id=seed.source_id, revision_id=seed.revision_id)
        bundle = RevisionBundle.from_files({"notes.md": notes, "rules.json": json.dumps(specification()).encode()})
        draft, _ = service.store.publish_candidate(parent, bundle)
        return RevisionReference(source_id=draft.source_id, revision_id=draft.revision_id, bundle_hash=draft.bundle_hash)

    first = publish(b"Derived daily proxy")
    batch = service.submit(_request(first, reviewed_tape, "derived", revision=first), background=False)
    assert batch["state"] == "completed" and batch["runs"][0]["summary"]["trade_count"] > 0
    assert service.checked_source(seed.source_id)["availability"] == "blocked"
    assert service.detail(batch["id"], seed.source_id)["source"]["source_availability"] == "blocked"
    assert service.submit(_request(first, reviewed_tape, "derived", revision=first))["id"] == batch["id"]
    second = publish(b"A distinct revision")
    with pytest.raises(Conflict, match="different inputs"):
        service.submit(_request(second, reviewed_tape, "derived", revision=second))
    assert service.detail(batch["id"], first.source_id)["source"]["revision"]["revision_id"] == first.revision_id


@pytest.mark.parametrize("number,policy", [(120, "daily-measurements-v1"), (431, "daily-events-v1")])
def test_legacy_workspace_opens_trading_baseline_and_keeps_saved_revision(tmp_path, number, policy):
    from core.experiments.contracts import RevisionBundle, SourcePins
    from core.experiments.strategy_validation import revision_scope

    service = ExperimentService(ExperimentStore(tmp_path))
    source = next(s for s in service.catalog() if s["number"] == number)
    folder = source["id"]
    pins = SourcePins(writeup_sha256=source["writeup_sha256"], plan_sha256=source["plan_sha256"],
                      execution_policy=policy, adapter_version="experiments-v4", family_id="old-study")
    old = service.store.initialize_workspace(folder, RevisionBundle.from_files({"notes.md": b"Original study"}), pins)
    current = service.open_workspace(folder)
    assert current.draft_id == current.baseline_id != old.baseline_id
    assert service.store.revision(folder, current.draft_id).pins.execution_policy == service.checked_source(folder)["policy_id"]
    historical = service.store.revision(folder, old.baseline_id)
    assert historical.pins.execution_policy == policy
    assert "predates trade simulation" in revision_scope(service.checked_source(folder), historical)[2]
    assert service.open_workspace(folder) == current


def test_v5_two_sided_431_remains_runnable_in_ph_after_upgrade(tmp_path, monkeypatch, reviewed_tape):
    from core.experiments.contracts import SourcePins

    monkeypatch.setattr(CandidateRunner, "run", _reviewed_worker)
    monkeypatch.setattr(CandidateRunner, "available", lambda self: None)
    service = ExperimentService(ExperimentStore(tmp_path))
    folder = next(s["id"] for s in service.catalog() if s["number"] == 431)
    source = service.checked_source(folder)
    pins = SourcePins(writeup_sha256=source["writeup_sha256"], plan_sha256=source["plan_sha256"],
                      adapter_version="experiments-v5", family_id="ema50-200-cross",
                      execution_policy="research-hold20-v3")
    strategy = b"""# Reviewed signal seed test fixture.
def strategy(bars):
    n = len(bars)
    return [dict(name="saved", warmup=1, entry=[1]*n, exit=[False]*n, evidence=[{} for _ in bars])]
"""
    old = service.store.initialize_workspace(folder, RevisionBundle.from_files(
        {"strategy.py": strategy, "notes.md": b"Saved v5 seed"}), pins)
    revision = service.store.revision(folder, old.baseline_id)
    ref = RevisionReference(source_id=folder, revision_id=revision.revision_id, bundle_hash=revision.bundle_hash)
    current = service.open_workspace(folder)
    assert current.baseline_id != old.baseline_id
    req = _request(ref, reviewed_tape, "old-ph", market="ph", short_policy="exclude", symbols=["BDO"])
    frozen = service._freeze_revision(source, ref, req)
    assert frozen["revision"]["files"]["strategy.py"] == strategy.decode()
    assert frozen["revision"]["allowed_sides"] == [-1, 1]
    assert frozen["adapter_version"] == "experiments-v5" and not frozen["requires_borrow"]
    assert frozen["family_id"] == pins.family_id
