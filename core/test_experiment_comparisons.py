"""Frozen-input baseline replay and per-variant comparison regressions."""
from __future__ import annotations

import json

import pytest

from core.experiments.comparisons import comparison_detail, start_comparison
from core.experiments.contracts import BatchRequest, ExpectedParent, RevisionBundle, RevisionReference
from core.experiments.history import HistoryUnavailable
from core.experiments.service import ExperimentService
from core.experiments.store import ExperimentStore
from core.test_experiment_imports import specification
from core.test_experiments import bars


def _case(tmp_path, *, partial=False, rename=False, holdout=None):
    def load(symbol, *_):
        if symbol == "MISSING":
            raise HistoryUnavailable("Fixture has no history")
        return bars()

    symbols = ["SPY", "MISSING"] if partial else ["SPY"]
    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=lambda *_: symbols, loader=load)
    source_id = next(value["id"] for value in service.catalog() if value["number"] == 32)
    ws = service.open_workspace(source_id)

    def publish(parent, spec, notes):
        expected = ExpectedParent(source_id=source_id, revision_id=parent)
        draft, selected = service.store.publish_candidate(
            expected, RevisionBundle.from_files({"notes.md": notes, "rules.json": json.dumps(spec).encode()}))
        assert selected
        return RevisionReference(source_id=source_id, revision_id=draft.revision_id, bundle_hash=draft.bundle_hash)

    baseline = publish(ws.draft_id, specification(), b"Baseline proxy")
    service.store.save_revision(baseline, "Saved proxy")
    spec = specification()
    if rename:
        spec["variants"][0]["name"] = "new-variant"
    candidate = publish(baseline.revision_id, spec, b"Candidate proxy")
    request = BatchRequest(start_date="2021-06-01", end_date="2021-11-30", holdout_start=holdout,
                           source_ids=[source_id], revision=candidate, idempotency_key="candidate")
    run = service.submit(request, background=False)
    assert run["state"] == "completed"
    return service, source_id, baseline, candidate, run


def test_baseline_uses_frozen_warmup_universe_errors_and_effective_settings(tmp_path):
    service, source_id, baseline, candidate, run = _case(tmp_path, partial=True, holdout="2021-09-01")

    def forbidden(*_):
        pytest.fail("Baseline replay consulted the live universe or history")

    service.loader = service.enumerate_symbols = forbidden
    before = comparison_detail(service, run["id"], source_id)
    assert before["can_start"] and before["baseline"] is None
    view = start_comparison(service, run["id"], source_id, baseline.revision_id, "comparison", background=False)
    assert view["state"] == "ready" and view["candidate"]["revision_id"] == candidate.revision_id
    assert view["baseline"]["revision_id"] == baseline.revision_id
    baseline_id = view["baseline"]["run_id"]
    assert baseline_id != run["id"]
    a, b = (service.store.frozen_inputs(run_id) for run_id in (run["id"], baseline_id))
    for key in ("digests", "errors"):
        assert a[key] == b[key]
    assert set(a["errors"]) == {"MISSING"}
    assert a["progress"]["effective_settings"] == b["progress"]["effective_settings"]
    assert [sample["name"] for sample in view["samples"]] == ["training", "holdout"]
    for sample in view["samples"]:
        assert sample["partial"]
        variant, = sample["variants"]
        assert variant["name"] == "two-three" and variant["delta"]["net_pnl"] == 0
    assert service.workspace_detail(source_id)["latest_run"]["batch_id"] == run["id"]
    assert start_comparison(service, run["id"], source_id, baseline.revision_id, "comparison")["baseline"]["run_id"] == baseline_id


def test_comparison_keeps_unmatched_variants_and_rejects_digest_mismatch(tmp_path):
    service, source_id, baseline, _, run = _case(tmp_path, rename=True)
    view = start_comparison(service, run["id"], source_id, baseline.revision_id, "comparison", background=False)
    variants = {variant["name"]: variant for variant in view["samples"][0]["variants"]}
    assert set(variants) == {"new-variant", "two-three"}
    assert variants["new-variant"]["baseline"] is None and "No matching baseline" in variants["new-variant"]["reason"]
    assert all(variant["delta"] is None for variant in variants.values())
    with service.store.connect() as con:
        con.execute("UPDATE datasets SET digest=? WHERE batch=?", ("0" * 64, run["id"]))
    stale = comparison_detail(service, run["id"], source_id)
    assert stale["state"] == "incomparable" and "digest" in stale["message"]
    with pytest.raises(ValueError, match="digest"):
        start_comparison(service, run["id"], source_id, baseline.revision_id, "bad-digest")


def test_frozen_replay_detects_corrupt_dataset_bytes(tmp_path):
    service, source_id, baseline, _, run = _case(tmp_path)
    with service.store.connect() as con:
        con.execute("UPDATE datasets SET payload=? WHERE batch=?", (b"corrupt", run["id"]))
    view = start_comparison(service, run["id"], source_id, baseline.revision_id, "corrupt", background=False)
    assert view["state"] == "unavailable" and "digest" in view["message"]
    assert view["candidate"]["state"] == "completed"
