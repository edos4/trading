"""Read-only readiness check for a reader-first multi-source rollout.

Run this against a copy of the production store before enabling ordered writes:

    .venv/bin/python scripts/verify_experiment_rollout.py --store-dir logs/experiments

It prints one JSON object. `activation_ready` covers the shared-code contract
(compatibility readers, sibling observation hook and snapshot support).
`environment_ready` covers this host's media/analyzer/writer dependencies.
Actual deployment and live provider access remain operator actions.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.experiments.store import ExperimentStore  # noqa: E402


def _columns(path: Path, table: str) -> set[str]:
    if not path.is_file():
        return set()
    with sqlite3.connect(path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def rollout_status(store_root: Path) -> dict:
    from config import settings

    root = Path(store_root)
    if not root.is_absolute():
        root = ROOT / root
    store = ExperimentStore(root)
    # The initializer is idempotent and creates/backfills reader tables.
    from core.experiments.source_store import SourceStore
    SourceStore(store)
    database = root / "experiments.sqlite3"
    parent = _columns(database, "source_imports")
    items = _columns(database, "source_import_items")
    reader_ready = {"layout", "version", "progress_revision", "coverage"} <= parent and {
        "import_id", "member_id", "ordinal", "identity", "manifest_sha256"} <= items
    with sqlite3.connect(database) as con:
        flat = con.execute("SELECT count(*) FROM source_imports WHERE layout='flat'").fetchone()[0]
        ordered = con.execute("SELECT count(*) FROM source_imports WHERE layout='ordered'").fetchone()[0]
        generated = con.execute("SELECT count(*) FROM generated_sources").fetchone()[0]

    map_reduce = (ROOT / ".." / "video-analyzer/video_analyzer/summarizer/map_reduce.py").resolve()
    sibling_hook = map_reduce.is_file() and "observation_cb" in map_reduce.read_text()
    snapshot_source = (ROOT / "scripts/experiment_tradingview.py").read_text()
    snapshot_support = "snapshot.json" in snapshot_source and "SnapshotProvider" in snapshot_source

    from core.experiments.imports import SourceImportService
    capabilities = SourceImportService(store).capabilities()
    blockers = []
    if not reader_ready:
        blockers.append("Run the idempotent SourceStore migration before deployment")
    if not sibling_hook:
        blockers.append("Deploy the sibling video-analyzer map-reduce observation hook")
    if not snapshot_support:
        blockers.append("Snapshot attachment support is missing")
    if not settings.experiments_multi_source_enabled:
        blockers.append("EXPERIMENTS_MULTI_SOURCE_ENABLED is off (expected during reader-only rollout)")
    if not capabilities["writer_ready"]:
        blockers.append("The configured final writer is not ready on this host")
    if not capabilities["video_ready"]:
        blockers.append("The video media worker/analyzer is not ready on this host (Pine-only still works)")
    return {
        "store": str(root), "reader_ready": reader_ready,
        "parent_columns": sorted(parent), "item_columns": sorted(items),
        "legacy_flat_jobs": flat, "ordered_jobs": ordered, "published": generated,
        "sibling_hook": sibling_hook, "snapshot_support": snapshot_support,
        "multi_source_enabled": settings.experiments_multi_source_enabled,
        "capabilities": capabilities,
        "activation_ready": reader_ready and sibling_hook and snapshot_support,
        "environment_ready": capabilities["video_ready"],
        "blockers": blockers,
        "live_tradingview_provider": False,
        "note": "Live TradingView access is not tested. Use the authorized snapshot route when no provider is configured.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store-dir", default="logs/experiments")
    args = parser.parse_args()
    status = rollout_status(Path(args.store_dir))
    print(json.dumps(status, indent=2, sort_keys=True))
    return 0 if status["activation_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
