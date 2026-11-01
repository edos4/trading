"""The step driver's one-step contract (D4): resume, never self-approve."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from core import self_improve_campaign as camp

STEP_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "self_improve_step.py"


def _load_step_module():
    spec = importlib.util.spec_from_file_location("self_improve_step_mod", STEP_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def step_module(sandbox):
    return _load_step_module()


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    experiments = tmp_path / "experiments"
    monkeypatch.setattr(camp, "EXPERIMENTS", experiments)
    monkeypatch.setattr(camp, "CONFIG_DIR", experiments / "config")
    monkeypatch.setattr(camp, "STATE_PATH", experiments / "campaign_state.json")
    monkeypatch.setattr(camp, "LEDGER_PATH", experiments / "multiplicity_ledger.jsonl")
    monkeypatch.setattr(camp, "OPERATOR_STATE", experiments / "_operator_state")
    monkeypatch.setattr(camp, "BARS_DIR", experiments / "_bars")
    monkeypatch.setattr(camp, "FINDINGS_PATH", tmp_path / "docs" / "self-improve-findings.md")
    return tmp_path


def test_await_approval_waits_without_a_decision(sandbox, step_module):
    state = camp.new_state(["A0L"])
    state["step"] = "await_approval"
    camp.save_state(state)
    outcome = step_module.run_once()
    assert outcome["ok"] is True
    assert outcome["advanced"] is False
    assert "decision.json" in outcome["detail"]["waiting_for"]
    assert camp.load_state()["step"] == "await_approval"


def test_await_approval_advances_on_a_human_decision(sandbox, step_module):
    state = camp.new_state(["A0L"])
    state["step"] = "await_approval"
    camp.save_state(state)
    decision = {"decision": "approve", "by": "operator"}
    camp.arm_dir("A0L").mkdir(parents=True, exist_ok=True)
    (camp.arm_dir("A0L") / "decision.json").write_text(
        json.dumps(decision), encoding="utf-8",
    )
    outcome = step_module.run_once()
    assert outcome["advanced"] is True
    assert camp.load_state()["step"] == "commit"
    assert any(row.get("event") == "decision" for row in camp.ledger_entries())


def _persist(config: dict) -> dict:
    path = camp.CONFIG_DIR / f"{config['arm']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config), encoding="utf-8")
    return config


def test_commit_parks_when_the_tree_holds_undeclared_files(sandbox, step_module, monkeypatch):
    config = _persist({**camp.ensure_arm_config("A0L"),
                       "files": ["patterns_v2/signals.py"]})
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    camp.arm_dir("A0L").mkdir(parents=True, exist_ok=True)
    (camp.arm_dir("A0L") / "decision.json").write_text(
        json.dumps({"decision": "approve", "by": "operator"}), encoding="utf-8",
    )
    monkeypatch.setattr(camp, "git_dirty_paths", lambda: ["core/scanner.py"])
    outcome = step_module.run_once()
    assert outcome["parked"] is True
    assert "outside the arm's declared knob set" in outcome["reason"]
    assert camp.load_state()["parked"]


def test_commit_with_no_approved_change_is_a_recorded_no_op(sandbox, step_module, monkeypatch):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    monkeypatch.setattr(camp, "git_dirty_paths", lambda: [])
    outcome = step_module.run_once()
    assert outcome["advanced"] is True
    assert outcome["detail"]["committed"] is False
    assert any(row.get("event") == "no_change" for row in camp.ledger_entries())


def test_baseline_arm_commits_its_record_without_an_approval(sandbox, step_module, monkeypatch):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    calls: list[tuple] = []

    def fake_git(*args):
        calls.append(args)
        return "beef" if args[0] == "rev-parse" else ""

    monkeypatch.setattr(camp, "git", fake_git)
    monkeypatch.setattr(camp, "git_dirty_paths", lambda: ["docs/self-improve-findings.md"])
    outcome = step_module.run_once()
    assert outcome["detail"]["committed"] is True
    assert outcome["detail"]["kind"] == "record-only"
    assert "docs/self-improve-findings.md" in calls[0]
    assert "record A0L" in " ".join(calls[1])


def test_record_commit_is_path_scoped_and_leaves_other_work_alone(sandbox, step_module, monkeypatch):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    calls: list[tuple] = []

    def fake_git(*args):
        calls.append(args)
        return "beef" if args[0] == "rev-parse" else ""

    monkeypatch.setattr(camp, "git", fake_git)
    monkeypatch.setattr(
        camp, "git_dirty_paths",
        lambda: ["docs/self-improve-findings.md", "data/update_hourly.py"],
    )
    outcome = step_module.run_once()
    assert outcome["detail"]["committed"] is True
    assert outcome["detail"]["files"] == ["docs/self-improve-findings.md"]
    assert outcome["detail"]["untouched"] == ["data/update_hourly.py"]
    assert calls[0] == ("add", "--", "docs/self-improve-findings.md")


def test_commit_requires_the_driver_diff_review(sandbox, step_module, monkeypatch):
    config = _persist({**camp.ensure_arm_config("A0L"),
                       "files": ["patterns_v2/signals.py"],
                       "knobs": {"signals.STOP_PCT_CEIL": 0.10}})
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    camp.arm_dir("A0L").mkdir(parents=True, exist_ok=True)
    (camp.arm_dir("A0L") / "decision.json").write_text(
        json.dumps({"decision": "approve", "by": "operator"}), encoding="utf-8",
    )
    monkeypatch.setattr(
        camp, "git_dirty_paths",
        lambda: ["patterns_v2/signals.py", "docs/self-improve-findings.md"],
    )
    parked = step_module.run_once()
    assert parked["parked"] is True
    assert "diff has not been reviewed" in parked["reason"]

    calls: list[tuple] = []

    def fake_git(*args):
        calls.append(args)
        if args[:2] == ("diff", "--cached"):
            return "patterns_v2/signals.py"
        if args[0] == "rev-parse":
            return "c0ffee"
        return ""

    monkeypatch.setattr(camp, "git", fake_git)
    camp.record_review("A0L", ["patterns_v2/signals.py"])
    # A parked campaign is a no-op until a human clears it (§9.6).
    state = camp.load_state()
    state["parked"] = None
    state["failures"] = 0
    camp.save_state(state)
    outcome = step_module.run_once()
    assert not outcome.get("parked")
    assert outcome["detail"]["committed"] is True
    assert outcome["detail"]["commit"] == "c0ffee"
    message = next(args for args in calls if args[0] == "commit")
    assert "Co-Authored-By" not in " ".join(message)
    assert "a0l" in " ".join(message).lower()


def test_analyze_without_an_export_is_refused_not_faked(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "analyze"
    camp.save_state(state)
    outcome = step_module.run_once()
    assert outcome["ok"] is False
    assert "export.json" in outcome["reason"]
    assert camp.load_state()["failures"] == 1


def test_a_parked_arm_is_repaired_and_retried_without_a_human(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "analyze"
    camp.save_state(state)
    camp.park(state, "boom")
    outcome = step_module.run_once()
    assert outcome["recovery"] == "other"
    assert outcome["advanced"] is False
    reloaded = camp.load_state()
    assert reloaded["parked"] is None          # the next tick can run the step
    assert reloaded["step"] == "analyze"
    assert reloaded["recovery"]["attempts"] == 1


def test_a_broken_arm_is_skipped_after_the_recovery_budget(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L", "A0"])
    state["step"] = "analyze"
    camp.save_state(state)
    for _ in range(step_module.MAX_RECOVERY + 1):
        state = camp.load_state()
        camp.park(state, "boom")
        outcome = step_module.run_once()
    assert outcome["skipped_arm"] == "A0L"
    assert outcome["advanced"] is True
    reloaded = camp.load_state()
    assert "A0L" in reloaded["arms_done"]
    assert reloaded["step"] == "next_arm"
    assert any(row.get("event") == "arm_skipped" for row in camp.ledger_entries())


def test_a_calibration_failure_skips_the_arm_and_continues(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L", "A0"])
    state["step"] = "analyze"
    camp.save_state(state)
    camp.park(state, "calibration gate failed for A0L: residual 12.00 — findings withheld")
    outcome = step_module.run_once()
    assert outcome["skipped_arm"] == "A0L"
    reloaded = camp.load_state()
    assert reloaded["step"] == "next_arm"
    assert any(row.get("event") == "failed_calibration" for row in camp.ledger_entries())


def test_a_stalled_arm_aborts_collects_and_moves_on(sandbox, step_module, monkeypatch):
    from core import self_improve_campaign as camp_mod

    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "poll"
    camp.save_state(state)
    camp.park(state, "arm stalled: no closed_count/sim_days movement for 20 minutes")
    monkeypatch.setattr(camp_mod, "release_stream_port", lambda: {"released": True})
    monkeypatch.setattr(camp_mod, "api_client", lambda: (_ for _ in ()).throw(OSError("down")))
    outcome = step_module.run_once()
    assert outcome["recovery"] == "stall"
    assert camp.load_state()["step"] == "collect"


def test_an_unreachable_service_is_restarted_not_skipped(sandbox, step_module, monkeypatch):
    from core import self_improve_campaign as camp_mod

    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "preflight"
    camp.save_state(state)
    camp.park(state, "web service client unavailable: connection refused")
    monkeypatch.setattr(
        camp_mod, "restart_web_service",
        lambda **k: {"restarted": True, "healthy": True, "unit": "trading-web.service"},
    )
    outcome = step_module.run_once()
    assert outcome["recovery"] == "api"
    assert outcome["healthy"] is True
    reloaded = camp.load_state()
    assert reloaded["parked"] is None
    assert "A0L" not in (reloaded["arms_done"] or [])


def test_a_refused_change_is_recorded_and_skipped(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "commit"
    camp.save_state(state)
    camp.park(state, "commit refused: working tree holds files outside the arm's declared knob set")
    outcome = step_module.run_once()
    assert outcome["skipped_arm"] == "A0L"
    assert any(row.get("event") == "change_rejected" for row in camp.ledger_entries())


def test_unpark_clears_the_park_and_the_counter(sandbox, step_module, monkeypatch):
    state = camp.new_state(["A0L"])
    state["failures"] = 7
    camp.save_state(state)
    camp.park(state, "boom")
    monkeypatch.setattr(sys, "argv", ["self_improve_step.py", "--unpark"])
    assert step_module.main() == 0
    reloaded = camp.load_state()
    assert reloaded["parked"] is None and reloaded["failures"] == 0


def test_collect_does_not_wait_for_a_report_it_cannot_produce(sandbox):
    arm_dir = camp.arm_dir("A0L")
    arm_dir.mkdir(parents=True, exist_ok=True)
    (arm_dir / "export.json").write_text("{}", encoding="utf-8")
    (arm_dir / "signals_stream.jsonl").write_text("", encoding="utf-8")
    camp.save_arm_request("A0L", {"arm": "A0L"})
    assert camp.collected_complete("A0L")["complete"] is True
    # ...but the D5 record is still incomplete until analyze writes the report.
    assert camp.artifacts_complete("A0L")["missing"] == ["report.json"]


def test_three_consecutive_failures_park_the_campaign(sandbox, step_module):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "analyze"
    camp.save_state(state)
    for _ in range(camp.MAX_CONSECUTIVE_FAILURES):
        outcome = step_module.run_once()
    assert outcome["parked"] is True
    assert "3 consecutive failures" in camp.load_state()["parked"]["reason"]


def test_report_finishes_the_campaign(sandbox, step_module):
    state = camp.new_state(["A0L"])
    state["step"] = "report"
    state["arms_done"] = ["A0L"]
    camp.save_state(state)
    outcome = step_module.run_once()
    assert outcome["finished"] is True
    assert camp.load_state()["finished"] is True
    assert "Termination record" in camp.FINDINGS_PATH.read_text(encoding="utf-8")


def test_runner_and_driver_share_one_code_path():
    """Both entry points must delegate to the campaign module, not reimplement it."""
    runner = (STEP_SCRIPT.parent / "self_improve_run.py").read_text(encoding="utf-8")
    assert "self_improve_campaign" in runner
    assert "httpx" not in runner
    assert "flat_book_gate" not in runner
    assert "flat_book_gate" in Path(camp.__file__).read_text(encoding="utf-8")
