"""Campaign mechanics: state machine, guardrails, pinning, findings (D2/D4/D6)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from core import self_improve_campaign as camp
from core.market import US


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


# ── arm configuration ───────────────────────────────────────────────────────
def test_arm_configs_are_written_once_and_read_back(sandbox):
    config = camp.ensure_arm_config("A0L")
    assert config["arm"] == "A0L"
    assert config["request"]["pattern_only"] is True
    assert config["request"]["volume_gate"] is False
    path = camp.CONFIG_DIR / "A0L.json"
    assert path.exists()

    config["purpose"] = "edited by a human"
    path.write_text(json.dumps(config), encoding="utf-8")
    assert camp.ensure_arm_config("A0L")["purpose"] == "edited by a human"


def test_unknown_arm_is_loud(sandbox):
    with pytest.raises(KeyError):
        camp.ensure_arm_config("A99")


def test_every_registered_arm_has_a_committed_config_shape(sandbox):
    paths = camp.write_default_configs()
    assert len(paths) == len(camp.ARM_REGISTRY)
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for key in ("arm", "market", "request", "knobs", "files", "universe"):
            assert key in payload


def test_config_digest_changes_with_the_knobs(sandbox):
    config = camp.ensure_arm_config("A0L")
    before = camp.config_sha256(config)
    config["knobs"] = {"signals.STOP_PCT_CEIL": 0.10}
    assert camp.config_sha256(config) != before


def test_baseline_arms_skip_the_approval_gate(sandbox):
    camp.ensure_arm_config("A0L")
    state = camp.new_state(["A0L"])
    state["step"] = "propose"
    camp.skip_inapplicable(state)
    assert state["step"] == "commit"
    assert state["skipped"][0]["arm"] == "A0L"

    state["step"] = "await_approval"
    camp.skip_inapplicable(state)
    assert state["step"] == "commit"


def test_a_variant_arm_still_waits_for_a_human(sandbox):
    camp.create_variant("A1", knobs={"signals.STOP_PCT_CEIL": 0.12},
                        files=["patterns_v2/signals.py"], hypothesis="H1")
    state = camp.new_state(["A1"])
    state["step"] = "await_approval"
    camp.skip_inapplicable(state)
    assert state["step"] == "await_approval"


# ── state machine ───────────────────────────────────────────────────────────
def test_variants_extend_a_baseline_within_one_knob(sandbox):
    config = camp.create_variant(
        "A1", base="A0L",
        knobs={"signals.STOP_PCT_CEIL": 0.12},
        files=["patterns_v2/signals.py"],
        hypothesis="H1", prediction="net mean R improves", kill_rule="fails holdout",
    )
    assert config["arm"] == "A1" and config["base_arm"] == "A0L"
    assert config["request"] == camp.ensure_arm_config("A0L")["request"]
    assert config["universe"] == camp.ensure_arm_config("A0L")["universe"]
    assert config["knobs"] == {"signals.STOP_PCT_CEIL": 0.12}
    assert (camp.CONFIG_DIR / "A1.json").exists()


def test_a_variant_cannot_reuse_a_baseline_id_or_an_existing_config(sandbox):
    with pytest.raises(ValueError, match="baseline arm"):
        camp.create_variant("A0L")
    camp.create_variant("A1")
    with pytest.raises(ValueError, match="already exists"):
        camp.create_variant("A1")


def test_advance_walks_steps_then_rotates_the_arm(sandbox):
    state = camp.new_state(["A0L", "A0-500"])
    assert state["step"] == "prepare" and state["arm"] == "A0L"
    for expected in ("preflight", "launch", "poll", "collect", "analyze",
                     "propose", "await_approval", "commit", "next_arm"):
        camp.advance(state)
        assert state["step"] == expected
    camp.advance(state)          # next_arm -> prepare on the next arm
    assert state["step"] == "prepare"
    assert state["arm"] == "A0-500"
    assert state["arms_done"] == ["A0L"]


def test_advance_finishes_into_the_report_step(sandbox):
    state = camp.new_state(["A0L"])
    for _ in range(10):
        camp.advance(state)
    assert state["step"] == "report"
    assert state["arm"] is None


def test_state_survives_save_and_load(sandbox):
    state = camp.new_state(["A0L"])
    state["step"] = "poll"
    camp.save_state(state)
    assert camp.load_state()["step"] == "poll"


def test_park_stores_a_reason_and_is_visible(sandbox):
    state = camp.new_state(["A0L"])
    camp.park(state, "stream server died")
    reloaded = camp.load_state()
    assert reloaded["parked"]["reason"] == "stream server died"


def test_progress_signature_and_stall_detector(sandbox):
    assert camp.progress_signature({"closed_count": 3, "sim_days": 40}) == "3:40"
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert camp.is_stalled(now - timedelta(minutes=21), now) is True
    assert camp.is_stalled(now - timedelta(minutes=5), now) is False
    assert camp.is_stalled(None, now) is False


# ── universe pinning ────────────────────────────────────────────────────────
def test_a_missing_pin_refuses_when_fetching_is_disabled(sandbox):
    config = camp.ensure_arm_config("A0L")
    config["universe"]["pin"] = str(sandbox / "missing.json")
    with pytest.raises(RuntimeError, match="pinned universe missing"):
        camp.ensure_universe_pin(config, fetch=False)


def test_pin_is_hashed_and_restored_over_the_cache(sandbox, monkeypatch):
    pin = sandbox / "universe_us_2000.json"
    pin.write_text(json.dumps([["AAA", "NASDAQ"], ["BBB", "NYSE"]]), encoding="utf-8")
    config = camp.ensure_arm_config("A0L")
    config["universe"]["pin"] = str(pin)
    config = camp.ensure_universe_pin(config, fetch=False)
    assert config["universe"]["sha256"] == camp.file_sha256(pin)

    cache = sandbox / "cache" / "symbols.json"
    from data.tv_client import TVClient

    monkeypatch.setattr(TVClient, "universe_cache_path", staticmethod(lambda *a, **k: cache))
    target = camp.restore_universe(config)
    assert target == cache
    assert json.loads(cache.read_text(encoding="utf-8")) == json.loads(pin.read_text(encoding="utf-8"))


# ── multiplicity ledger ────────────────────────────────────────────────────
def test_ledger_records_every_arm_including_abandoned_ones(sandbox):
    camp.record_ledger({"arm": "A0L", "event": "launched"})
    camp.record_ledger({"arm": "A0L", "event": "analyzed"})
    camp.record_ledger({"arm": "A1", "event": "launched"})
    camp.record_ledger({"arm": "A9", "event": "abandoned"})
    assert len(camp.ledger_entries()) == 4
    assert camp.search_size() == 3


# ── commit guardrail ───────────────────────────────────────────────────────
def test_dirty_paths_keep_the_first_column_intact(sandbox, monkeypatch):
    monkeypatch.setattr(
        camp, "git", lambda *a: " M docs/self-improve-findings.md\n?? core/new.py\n",
    )
    assert camp.git_dirty_paths() == ["docs/self-improve-findings.md", "core/new.py"]


def test_commit_scope_flags_undeclared_dirty_files(sandbox, monkeypatch):
    config = camp.ensure_arm_config("A0L")
    config["files"] = ["patterns_v2/signals.py"]
    monkeypatch.setattr(
        camp, "git_dirty_paths",
        lambda: ["patterns_v2/signals.py", "core/scanner.py",
                 "docs/self-improve-findings.md", "experiments/A0L/export.json"],
    )
    assert camp.commit_scope_problem(config) == ["core/scanner.py"]


def test_commit_scope_allows_the_findings_document_and_declared_knobs(sandbox, monkeypatch):
    config = camp.ensure_arm_config("A0L")
    config["files"] = ["patterns_v2/signals.py"]
    monkeypatch.setattr(
        camp, "git_dirty_paths",
        lambda: ["patterns_v2/signals.py", "docs/self-improve-findings.md"],
    )
    assert camp.commit_scope_problem(config) == []


# ── findings document ──────────────────────────────────────────────────────
def test_findings_append_is_deduplicated_by_content(sandbox):
    report = {
        "arm": "A0L",
        "generated_at": "2026-11-01T00:00:00+00:00",
        "market": "us",
        "engine_hashes": [],
        "ledger_path": None,
        "universe_note": "conditional on liquid-today names",
        "calibration": {"passed": True, "trades": 2},
        "metrics": {"n": 2, "mean_r": -0.5},
        "power": {"n_needed": {}, "statement": "stub", "mde_r": 1.0},
        "claims_refused": [],
    }
    path = camp.append_findings("A0L", report, body="# Arm A0L\n\nnumbers\n")
    first = path.read_text(encoding="utf-8")
    camp.append_findings("A0L", report, body="# Arm A0L\n\nnumbers\n")
    assert path.read_text(encoding="utf-8") == first


def test_findings_refresh_replaces_the_arm_section_in_place(sandbox):
    report = {"arm": "A0L", "calibration": {"passed": True}, "metrics": {"n": 1}}
    camp.append_findings("A0L", report, body="old numbers")
    camp.append_findings("A0", report, body="another arm")
    camp.refresh_findings("A0L", report, body="new numbers")
    text = camp.FINDINGS_PATH.read_text(encoding="utf-8")
    assert "new numbers" in text and "old numbers" not in text
    assert "another arm" in text          # later sections survive
    assert text.count("<!-- arm:A0L:") == 1


def test_termination_record_lists_k_and_every_arm(sandbox):
    camp.record_ledger({"arm": "A0L", "event": "analyzed", "calibration_passed": True,
                        "n": 40, "mean_r": -0.1, "mde_r": 0.62, "hypothesis": "H1"})
    path = camp.append_termination({"arms_done": ["A0L"]}, reason="6 weeks")
    text = path.read_text(encoding="utf-8")
    assert "search size k" in text
    assert "| A0L | PASS | 40 | -0.1 | 0.62 | H1 |" in text
    assert "6 weeks" in text


# ── one-arm orchestration ──────────────────────────────────────────────────
class FakeClient:
    def __init__(self, book: dict):
        self.book = book
        self.calls: list[tuple[str, dict]] = []

    def get(self, path, params=None):
        self.calls.append(("GET", {"path": path, "params": params}))
        payload = dict(self.book, market=(params or {}).get("market"))

        class _Response:
            def raise_for_status(self):
                return None

            def json(self):
                return payload

        return _Response()

    def post(self, path, json=None):
        self.calls.append(("POST", {"path": path, "json": json}))

        class _Response:
            status_code = 200
            text = '{"ok": true}'

        return _Response()


def test_preflight_refuses_a_non_flat_book(sandbox):
    config = camp.ensure_arm_config("A0L")
    book = {"running": False, "open_count": 1, "closed_count": 4,
            "scan_stats": {}, "ledger_override": True, "ledger_path": None}
    result = camp.preflight(config, client=FakeClient(book), check_db=False)
    assert result["ok"] is False
    assert "open position" in result["reason"]


def test_preflight_refuses_the_operator_ledger_without_consent(sandbox):
    config = camp.ensure_arm_config("A0L")
    book = {"running": False, "open_count": 0, "closed_count": 0,
            "scan_stats": {}, "ledger_override": False, "ledger_path": None}
    result = camp.preflight(config, client=FakeClient(book), check_db=False)
    assert result["ok"] is False
    assert "TRADING_PAPER_LEDGER_DIR" in result["reason"]


def test_preflight_passes_on_a_flat_arm_ledger(sandbox):
    config = camp.ensure_arm_config("A0L")
    book = {"running": False, "open_count": 0, "closed_count": 0,
            "scan_stats": {}, "ledger_override": True, "ledger_path": None}
    result = camp.preflight(config, client=FakeClient(book), check_db=False)
    assert result["ok"] is True
    assert (camp.arm_dir("A0L") / "preflight.json").exists()


def test_preflight_refuses_stale_bars(sandbox, monkeypatch):
    config = camp.ensure_arm_config("A0L")
    monkeypatch.setattr("data.check.run_check", lambda **_kw: 1)
    result = camp.preflight(config, client=None, check_db=True)
    assert result["ok"] is False
    assert "stale" in result["reason"]


def test_pid_alive_rejects_a_pid_that_is_not_our_follower(sandbox):
    import os

    assert camp._pid_alive(None) is False
    assert camp._pid_alive(2 ** 31 - 1) is False
    # The test process is alive but is not a tail reader.
    assert camp._pid_alive(os.getpid()) is False


def test_dead_census_is_restarted_not_trusted(sandbox, monkeypatch):
    camp.arm_dir("A0L").mkdir(parents=True, exist_ok=True)
    camp.save_arm_request("A0L", {
        "signal_follower": {"pid": 999999, "target": str(camp.arm_dir("A0L") / "signals_stream.jsonl")},
    })
    monkeypatch.setattr(camp, "_pid_alive", lambda *a, **k: False)
    monkeypatch.setattr(
        camp, "start_signal_follower",
        lambda arm, market="us": {"pid": 123, "target": "x", "unit": "u", "restarted": True},
    )
    info = camp.ensure_signal_follower("A0L")
    assert info["pid"] == 123 and info["alive"] is True


def test_a_live_unit_is_reused(sandbox, monkeypatch):
    target = camp.arm_dir("A0L") / "signals_stream.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("", encoding="utf-8")
    camp.save_arm_request("A0L", {
        "signal_follower": {"unit": "self-improve-census-a0l", "target": str(target)},
    })
    monkeypatch.setattr(camp, "_unit_active", lambda unit: True)
    monkeypatch.setattr(
        camp, "start_signal_follower",
        lambda *a, **k: pytest.fail("a live unit must not be restarted"),
    )
    assert camp.ensure_signal_follower("A0L")["alive"] is True


def test_poll_marks_done_when_the_book_stops(sandbox):
    config = camp.ensure_arm_config("A0L")
    book = {"running": False, "open_count": 0, "closed_count": 40,
            "scan_stats": {"sim_days": 261}, "ledger_override": True}
    result = camp.poll(config, client=FakeClient(book))
    assert result["done"] is True
    assert result["stalled"] is False
    request = camp.load_arm_request("A0L")
    assert request["progress"][-1]["signature"] == "40:261"


def _pin(config, sandbox):
    pin = sandbox / "pin.json"
    pin.write_text(json.dumps([["AAA", "NASDAQ"]]), encoding="utf-8")
    config["universe"]["pin"] = str(pin)
    return camp.ensure_universe_pin(config, fetch=False)


def test_launch_resets_only_the_arm_ledger(sandbox, monkeypatch):
    from data.tv_client import TVClient

    config = _pin(camp.ensure_arm_config("A0L"), sandbox)
    monkeypatch.setattr(camp, "start_signal_follower", lambda *a, **k: {"pid": 1})
    monkeypatch.setattr(TVClient, "universe_cache_path",
                        staticmethod(lambda *a, **k: sandbox / "cache.json"))
    book = {"running": False, "open_count": 0, "closed_count": 0,
            "scan_stats": {}, "ledger_override": True, "ledger_path": None}
    client = FakeClient(book)
    result = camp.launch(config, client=client)
    assert result["ok"] is True
    paths = [call[1].get("path") for call in client.calls if call[0] == "POST"]
    assert "/api/paper/reset" in paths
    assert "/api/paper/start" in paths
    request = camp.load_arm_request("A0L")
    assert request["config_sha256"]
    assert any(row.get("event") == "launched" for row in camp.ledger_entries())


def test_launch_refuses_to_reset_a_ledger_that_is_not_the_arms(sandbox):
    config = camp.ensure_arm_config("A0L")
    book = {"running": False, "open_count": 0, "closed_count": 0,
            "scan_stats": {}, "ledger_override": False, "ledger_path": None}
    result = camp.launch(config, client=FakeClient(book))
    assert result["ok"] is False
    assert "not the arm's own" in result["reason"]


def test_release_stream_port_reports_a_missing_fuser(sandbox, monkeypatch):
    import subprocess

    def _boom(*_a, **_k):
        raise FileNotFoundError("fuser")

    monkeypatch.setattr(subprocess, "run", _boom)
    result = camp.release_stream_port()
    assert result["released"] is False


def test_digest_is_deduplicated_per_day(sandbox):
    state = camp.new_state(["A0L"])
    path = camp.append_digest(state, open_questions=["does H1 hold on the holdout?"])
    first = path.read_text(encoding="utf-8")
    camp.append_digest(state)
    assert path.read_text(encoding="utf-8") == first
    assert "does H1 hold on the holdout?" in first
    assert "search size k" in first
