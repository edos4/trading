"""Pinned inputs and omission accounting for one experiment coding request."""
from __future__ import annotations

import hashlib
from unittest.mock import patch

import pytest

from core.experiments import coding_context
from core.experiments.coding_context import RunReference, freeze_context
from core.experiments.contracts import ExpectedParent, RevisionBundle, RevisionMessageInput
from core.experiments.imports import SourceImportService
from core.experiments.service import ExperimentService
from core.experiments.store import ExperimentStore
from core.test_experiment_imports import Generator, URL, preparer


def parent(service, number):
    source = next(entry for entry in service.catalog() if entry["number"] == number)
    workspace = service.open_workspace(source["id"])
    return ExpectedParent(source_id=source["id"], revision_id=workspace.draft_id)


def frozen(service, expected, instruction, **options):
    key = freeze_context(service, expected, instruction, **options)
    return key, service.store.coding_input(expected.source_id, key)


def publish(service, expected, note, *messages):
    current = service.store.revision(expected.source_id, expected.revision_id)
    files = {**current.bundle.files, "notes.md": note.encode()}
    proposed, _ = service.store.publish_candidate(expected, RevisionBundle.from_files(files), messages=messages)
    return ExpectedParent(source_id=expected.source_id, revision_id=proposed.revision_id)


def test_406_context_preserves_exact_parent_and_excludes_siblings_and_other_folders(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    seed = parent(service, 406)
    draft = publish(service, seed, "Exact parent notes\r\n", RevisionMessageInput(role="user", content="Use daily SPY bars."))
    publish(service, seed, "Distinct sibling text", RevisionMessageInput(role="user", content="Distinct sibling decision"))
    other = parent(service, 167)
    publish(service, other, "Unrelated workspace content")
    original = service.checked_source(seed.source_id)

    key, context = frozen(service, draft, "Use AND on panel four")
    saved = context["input"]
    revision = service.store.revision(draft.source_id, draft.revision_id)
    assert original["writeup"] in saved and original["plan"] in saved
    assert revision.bundle.strategy_py.decode() in saved and "Exact parent notes\r\n" in saved
    assert coding_context.PYTHON_CONTRACT in saved and "Use AND on panel four" in saved
    assert all(value in saved for value in ("'OR'", "core/experiments/adapters.py:cross_above",
                                           "indicators/_math.py:ema", "common_warmup", "Use daily SPY bars."))
    assert all(value not in saved for value in ("Distinct sibling", "Unrelated workspace", "runs/summary"))
    manifest = context["manifest"]
    assert hashlib.sha256(saved.encode()).hexdigest() == manifest["input_sha256"]
    assert next(item for item in manifest["items"] if item["path"] == "writeup.md")["sha256"] == original["writeup_sha256"]
    assert manifest["message_ids"] == [service.store.branch_messages(draft.source_id, draft.revision_id)[0].message_id]
    with pytest.raises(KeyError):
        service.store.coding_input(other.source_id, key)
    publish(service, draft, "Another current head")
    with patch.object(service, "checked_source", return_value={**original, "plan": "Changed current plan"}):
        with pytest.raises(ValueError, match="33ai-integration.md"):
            freeze_context(service, draft, "Try a new edit")
        assert service.store.coding_input(draft.source_id, key) == context


def test_url_rules_and_blocked_context_supply_their_applicable_contracts(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    source_id = imports.submit(URL, background=False)["source_id"]
    workspace = service.open_workspace(source_id)
    expected = ExpectedParent(source_id=source_id, revision_id=workspace.draft_id)
    revision = service.store.revision(source_id, workspace.draft_id)
    _, generated = frozen(service, expected, "Use the SMA caption from the transcript")
    assert revision.bundle.rules_json.decode() in generated["input"]
    assert '"title": "RuleSpecification"' in generated["input"]
    assert "validate_rules/_check" in generated["input"]
    assert "Daily OHLCV" in generated["input"] and "Daily equity close SMA2/3" in generated["input"]
    assert service.checked_source(source_id)["evidence_sha256"] in generated["input"]

    blocked = parent(service, 32)
    _, notes = frozen(service, blocked, "Describe the missing IV wall inputs")
    assert '"format": "notes-only"' in notes["input"]
    assert service.checked_source(blocked.source_id)["blocker"] in notes["input"]
    assert all(item["path"] not in {"rules.json", "strategy.py"} for item in notes["manifest"]["items"])


def test_budget_keeps_required_input_and_reports_optional_omissions(tmp_path, monkeypatch):
    service = ExperimentService(ExperimentStore(tmp_path))
    seed = parent(service, 406)
    draft = publish(service, seed, "small notes", RevisionMessageInput(role="assistant", content="a" * 100000))
    _, complete = frozen(service, draft, "Keep the source logic")
    assert not complete["manifest"]["omissions"]
    monkeypatch.setattr(coding_context, "MAX_CONTEXT_BYTES", 36000)
    _, trimmed = frozen(service, draft, "Keep the source logic")
    assert trimmed["manifest"]["omissions"][0].startswith("Input limit omitted messages/")
    assert complete["manifest"]["message_ids"] and not trimmed["manifest"]["message_ids"]
    large = publish(service, draft, "x" * 100000)
    with pytest.raises(ValueError, match="notes.md"):
        freeze_context(service, large, "Keep the source logic")
    with service.store.connect() as con:
        assert con.execute("SELECT count(*) FROM experiment_coding_inputs").fetchone()[0] == 2


def test_fix_and_run_summary_require_exact_revision_and_explicit_request(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    seed = parent(service, 406)
    first = publish(service, seed, "First failed draft")
    second = publish(service, seed, "Second failed draft")
    for expected, diagnostic in ((first, "First diagnostic only"), (second, "Selected diagnostic only")):
        revision = service.store.revision(expected.source_id, expected.revision_id)
        service.store.save_strategy_validation({**expected.model_dump(), "bundle_hash": revision.bundle_hash,
                                                "status": "invalid", "diagnostic": diagnostic})
    _, context = frozen(service, second, "Fix this draft", fix=True)
    assert "Selected diagnostic only" in context["input"] and "First diagnostic only" not in context["input"]
    reference = RunReference(batch_id="c" * 32, sample="holdout", variant="ema-10-50")
    summary = {"source": {"revision": {"revision_id": first.revision_id}},
               "run": {"summary": {"holdout": {"variants": {"ema-10-50": {"net_pnl": 5}}}}}}
    with patch.object(service, "detail", return_value=summary) as read_run:
        frozen(service, first, "Adjust the rules")
        read_run.assert_not_called()
        _, with_run = frozen(service, first, "Include the selected holdout summary", run=reference)
        assert '"sample": "holdout"' in with_run["input"] and '"net_pnl": 5' in with_run["input"]
        with pytest.raises(ValueError, match="different revision"):
            freeze_context(service, second, "Include the selected holdout summary", run=reference)


def test_every_ready_folder_assembles_its_coding_input(tmp_path):
    """Excerpt boundaries follow the trusted replay source instead of fixed strings."""
    service = ExperimentService(ExperimentStore(tmp_path))
    ready = [entry for entry in service.catalog() if entry["availability"] == "ready"]
    for entry in ready:
        expected = parent(service, entry["number"])
        _, context = frozen(service, expected, "Tighten the entry trigger")
        assert "core/experiments/replay.py:replay" in context["input"]
        assert context["manifest"]["items"], entry["id"]

