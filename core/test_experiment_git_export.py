"""Commit exact validated strategy exports in an isolated Git repository."""
from __future__ import annotations

import json
import subprocess

import pytest

from core.experiments.contracts import BatchRequest, ExpectedParent, RevisionBundle, RevisionReference
from core.experiments.git_export import GitExporter, GitUnavailable
from core.experiments.service import ExperimentService
from core.experiments.store import Conflict, ExperimentStore
from core.test_experiment_imports import specification
from core.test_experiments import bars


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout.decode().strip()


@pytest.fixture
def export_case(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    service = ExperimentService(ExperimentStore(tmp_path / "store"), enumerate_symbols=lambda *_: ["SPY"],
                                loader=lambda *_: bars())
    source_id = next(source["id"] for source in service.catalog() if source["number"] == 32)
    workspace = service.open_workspace(source_id)
    spec = specification()
    spec["variants"][0]["entry"] = {"op": "above", "left": "close", "right": 100000}
    exact = RevisionBundle.from_files({"notes.md": "Zero trades. Café\r\n".encode(),
                                      "rules.json": json.dumps(spec).encode()})
    parent = ExpectedParent(source_id=source_id, revision_id=workspace.draft_id)
    revision, _ = service.store.publish_candidate(parent, exact)
    reference = RevisionReference(source_id=source_id, revision_id=revision.revision_id, bundle_hash=revision.bundle_hash)
    service.store.save_revision(reference, "Saved proxy")
    batch = service.submit(BatchRequest(start_date="2021-06-01", end_date="2021-11-30", source_ids=[source_id],
                                        revision=reference, idempotency_key="export-fixture"), background=False)
    assert batch["state"] == "completed" and batch["runs"][0]["summary"]["trade_count"] == 0
    git(root, "init", "-q", "-b", "review")
    git(root, "config", "user.name", "Fixture Operator")
    git(root, "config", "user.email", "fixture@example.invalid")
    target = root / "experiment_strategies" / source_id
    target.mkdir(parents=True)
    (target / "strategy.py").write_text("# prior format\n")
    (root / "unrelated.txt").write_text("Original tracked file\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "Initial fixture")
    return GitExporter(service, root), root, target, reference, batch


def test_export_changes_format_and_commits_only_the_allowlist_once(export_case):
    exporter, root, target, reference, batch = export_case
    (root / "unrelated.txt").write_text("Keep this working edit\n")
    (target / "scratch.txt").write_text("Keep this untracked file\n")
    args = reference.source_id, reference.revision_id
    preview = exporter.preview(*args)
    assert preview["branch"] == "review" and preview["backtest"]["closed_trades"] == 0
    assert preview["backtest"]["batch_id"] == batch["id"]
    assert "+++ /dev/null" in preview["diff"]["strategy.py"]
    before = git(root, "rev-parse", "HEAD")
    message = "experiment-adjustments: fixture export $(literal)"
    result = exporter.commit(*args, preview["preview_token"], batch["id"], message)
    changed = set(git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", result["sha"]).splitlines())
    assert changed == {str((target / name).relative_to(root)) for name in ("strategy.py", "rules.json", "notes.md", "manifest.json")}
    assert git(root, "rev-parse", "HEAD^") == before
    assert git(root, "log", "-1", "--format=%B") == message
    assert (root / "unrelated.txt").read_text() == "Keep this working edit\n"
    assert (target / "scratch.txt").is_file() and not (target / "strategy.py").exists()
    expected = exporter.store.revision(*args).bundle.notes_md
    tracked = subprocess.run(["git", "-C", str(root), "show", f"HEAD:{(target / 'notes.md').relative_to(root)}"],
                             check=True, capture_output=True).stdout
    assert tracked == (target / "notes.md").read_bytes() == expected
    recorded = json.loads((target / "manifest.json").read_text())
    assert recorded["backtest"]["batch_id"] == batch["id"] and recorded["bundle_hash"] == reference.bundle_hash
    assert git(root, "diff", "--cached", "--name-only") == ""
    assert exporter.preview(*args)["sha"] == result["sha"]
    assert exporter.commit(*args, preview["preview_token"], batch["id"], message) == result
    assert git(root, "rev-list", "--count", "HEAD") == "2"


def test_export_rechecks_staged_changes_conflicts_and_detached_head(export_case):
    exporter, root, target, reference, batch = export_case
    args = reference.source_id, reference.revision_id
    preview = exporter.preview(*args)
    (root / "unrelated.txt").write_text("Staged unrelated change\n")
    git(root, "add", "unrelated.txt")
    with pytest.raises(Conflict, match="staged changes"):
        exporter.commit(*args, preview["preview_token"], batch["id"], preview["message"])
    assert git(root, "diff", "--cached", "--name-only") == "unrelated.txt"
    git(root, "restore", "--staged", "unrelated.txt")
    (target / "strategy.py").write_text("Keep my conflicting edit\n")
    with pytest.raises(Conflict, match="conflicting local edits"):
        exporter.preview(*args)
    assert (target / "strategy.py").read_text() == "Keep my conflicting edit\n"
    git(root, "restore", "--", str((target / "strategy.py").relative_to(root)))
    git(root, "switch", "-c", "different-branch")
    with pytest.raises(Conflict, match="fresh commit preview"):
        exporter.commit(*args, preview["preview_token"], batch["id"], preview["message"])
    git(root, "switch", "--detach")
    assert not exporter.capability()["available"]
    with pytest.raises(GitUnavailable, match="local branch"):
        exporter.commit(*args, preview["preview_token"], batch["id"], preview["message"])
    assert exporter.store.revision_commit(*args) is None
    assert not (target / "rules.json").exists()


def test_export_reconciles_a_commit_after_an_interruption(export_case, monkeypatch):
    exporter, root, target, reference, batch = export_case
    args = reference.source_id, reference.revision_id
    preview = exporter.preview(*args)

    def broken(*_):
        raise GitUnavailable("Interrupted during checkout sync")

    with monkeypatch.context() as patcher:
        patcher.setattr(exporter, "_materialize", broken)
        with pytest.raises(GitUnavailable, match="Interrupted"):
            exporter.commit(*args, preview["preview_token"], batch["id"], preview["message"])
    assert exporter.preview(*args)["state"] == "recovery"
    prepared = git(root, "rev-parse", "HEAD")
    result = exporter.commit(*args, preview["preview_token"], batch["id"], preview["message"])
    assert result["sha"] == prepared and (target / "rules.json").is_file()
    assert git(root, "rev-list", "--count", "HEAD") == "2"
    assert git(root, "status", "--porcelain") == ""
