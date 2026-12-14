"""Offline rehearsal for the reader-first multi-source rollout."""
from __future__ import annotations

from scripts.verify_experiment_rollout import rollout_status


def test_rollout_status_checks_readers_hook_and_snapshot_support(tmp_path):
    status = rollout_status(tmp_path)
    assert status["reader_ready"] is True
    assert status["sibling_hook"] is True
    assert status["snapshot_support"] is True
    assert status["activation_ready"] is True
    assert "layout" in status["parent_columns"]
    assert "manifest_sha256" in status["item_columns"]
    assert status["live_tradingview_provider"] is False
