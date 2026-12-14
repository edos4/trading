"""Background all-folder batches with frozen history and independent results."""
from __future__ import annotations

import hashlib
import multiprocessing
import os
import shutil
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from importlib.metadata import version
from urllib.parse import quote

import numpy as np
from collections import defaultdict
from pathlib import Path
from datetime import date, timedelta

from core.experiments.adapters import V5_RESEARCH
from core.experiments.catalog import catalog, pending_entry, source_by_id, sources
from core.experiments.contracts import BatchRequest, ExperimentRevision, ExperimentWorkspace, RevisionReference, SourcePins
from core.experiments.history import evaluable_session, is_session, raw_symbol, resolve_universe
from core.experiments.replay import Cancelled
from core.experiments.revision_replay import format_contract
from core.experiments.scan_worker import load_native_streams, native_requirements, prepare_history, scan_symbol
from core.experiments.seeds import workspace_seed
from core.experiments.store import Conflict, ExperimentStore
from core.experiments.strategy_validation import parse_rules, revision_scope, validate_strategy, validation_tape
from core.experiments.writeups import (WriteupMetadata, WriteupStorageError, WriteupStore,
                                      baseline_version, document_diff, version_summary)
from core.independent_experiments.history import load_streams
from core.market import get_market, last_closed_session_date
from utils.logger import log


SYSTEM_THREADS = 5
# Rewriting every folder summary for every symbol made the single coordinator
# the throughput ceiling; the UI only needs a cadence.
SUMMARY_EVERY = 10


def _available_threads() -> int:
    return os.process_cpu_count() or os.cpu_count() or 1


def _ordinary_worker_budget(total_threads: int, custom_workers: int) -> int:
    return max(1, total_threads - custom_workers - SYSTEM_THREADS)


class ExperimentService:
    def __init__(self, store: ExperimentStore, *, enumerate_symbols=None, loader=None, workers: int = 1,
                 total_threads: int | None = None, stream_loader=None, writeups: WriteupStore | None = None):
        self.store = store
        self.writeups = writeups
        self.enumerate_symbols = enumerate_symbols or resolve_universe
        self.loader = loader or raw_symbol
        self.workers = max(1, int(workers))
        self.total_threads = _available_threads() if total_threads is None else total_threads
        self.stream_loader = stream_loader or load_streams
        self._threads: dict[str, threading.Thread] = {}
        self._processes: dict[str, multiprocessing.process.BaseProcess] = {}
        self._lock = threading.Lock()
        self._imports = None
        self._coding = None

    @property
    def imports(self):
        with self._lock:
            if self._imports is None:
                from core.experiments.imports import SourceImportService
                self._imports = SourceImportService(self.store)
            return self._imports

    @property
    def coding(self):
        with self._lock:
            if self._coding is None:
                from core.experiments.coding_jobs import CodingJobs
                self._coding = CodingJobs(self)
            return self._coding

    def catalog(self) -> list[dict]:
        jobs = self.imports.jobs
        pending = jobs.listing()
        return catalog(jobs.sources(), writeups=self.writeups.heads() if self.writeups else None,
                       hidden=self.store.hidden_sources(), pending=pending)

    def _source_record(self, source_id: str) -> dict:
        return self.checked_source(source_id)

    @staticmethod
    def _with_writeup(source: dict, version: dict) -> dict:
        return {**source, "writeup": version["content"], "writeup_sha256": version["sha256"],
                "writeup_version_id": version["version"] if version["version"] > 1 else None,
                "writeup_version": version_summary(version)}

    def checked_source(self, source_id: str, *, pins: SourcePins | None = None) -> dict:
        """Check either the current source or the exact version pinned to a revision."""
        additional = self.imports.jobs.sources()
        baseline = source_by_id(source_id, additional)
        if pins is not None:
            version = (self._writeup_store().version(baseline, pins.writeup_version_id)
                       if pins.writeup_version_id is not None else baseline_version(baseline))
        else:
            version = self.writeups.current(baseline) if self.writeups else baseline_version(baseline)
        overrides = {source_id: version} if version["version"] > 1 else None
        entries = catalog(additional, writeups=overrides, pinned_revision=pins is not None,
                          hidden=self.store.hidden_sources())
        checked = next((entry for entry in entries if entry["id"] == source_id), None)
        if checked is None:
            raise KeyError("Unknown experiment folder")
        return {**self._with_writeup(baseline, version), **checked}

    def pinned_source(self, revision: ExperimentRevision) -> dict:
        return self.checked_source(revision.source_id, pins=revision.pins)

    def _writeup_store(self) -> WriteupStore:
        if self.writeups is None:
            raise WriteupStorageError("PostgreSQL writeup storage is unavailable")
        return self.writeups

    def writeup_history(self, source_id: str) -> dict:
        source = source_by_id(source_id, self.imports.jobs.sources())
        versions = self._writeup_store().history(source)
        return {"current_version": versions[0]["version"], "versions": versions}

    def writeup_version(self, source_id: str, version: int) -> dict:
        source = source_by_id(source_id, self.imports.jobs.sources())
        return self._writeup_store().version(source, version)

    def save_writeup(self, source_id: str, metadata: WriteupMetadata, *,
                     content: str | None = None, restore: int | None = None) -> dict:
        source = source_by_id(source_id, self.imports.jobs.sources())
        store = self._writeup_store()
        if restore is not None:
            content = store.version(source, restore)["content"]
        if content is None:
            raise ValueError("Writeup content is required")
        return store.append(source, content, metadata)

    def writeup_diff(self, source_id: str, before: int, after: int) -> dict:
        left = self.writeup_version(source_id, before)
        right = self.writeup_version(source_id, after)
        return {"from": before, "to": after,
                "diff": document_diff(left["content"], right["content"], "a/writeup.md", "b/writeup.md")}

    def open_workspace(self, source_id: str) -> ExperimentWorkspace:
        """Open a published folder or persist its initial seed without loading history."""
        source = self.checked_source(source_id)
        try:
            workspace = self.store.workspace(source_id)
        except KeyError:
            bundle, pins = workspace_seed(source)
            return self.store.initialize_workspace(source_id, bundle, pins)

        if source.get("adapter_version") in {"experiments-v4", "experiments-v5", "experiments-v6"} and source["availability"] == "ready":
            for revision_id in {workspace.draft_id, workspace.baseline_id}:
                revision = self.store.revision(source_id, revision_id)
                if revision.pins.adapter_version in {"experiments-v3", "experiments-v4", "experiments-v5"} and revision.pins.adapter_version != source["adapter_version"]:
                    return self.store.upgrade_proxy_seed(source_id, *workspace_seed(source))
        return workspace

    def workspace_detail(self, source_id: str, session_id: str | None = None) -> dict:
        workspace = self.open_workspace(source_id)
        if session_id:
            workspace = self.store.workspace(source_id, session_id)
        checkpoints = self.store.checkpoints(source_id)
        validation = self.store.strategy_validation(source_id, workspace.baseline_id)
        completed = self.store.completed_revision_runs(source_id, workspace.baseline_id) if validation and validation["status"] == "ready" else []
        recorded = self.store.revision_commit(source_id, workspace.baseline_id)
        draft = self.workspace_revision(source_id, workspace.draft_id, session_id=session_id)
        return {**workspace.model_dump(), "draft": draft, "session_id": session_id,
                "sessions": self.store.adjustment_sessions(source_id),
                "latest_run": self.store.latest_revision_run(source_id, session_id),
                "commit_available": bool(completed or recorded), "commit_sha": recorded.get("sha") if recorded else None,
                "checkpoints": [{"revision_id": revision_id, "name": name}
                                for revision_id, name in checkpoints.items()]}

    def workspace_revision(self, source_id: str, revision_id: str, *, session_id: str | None = None) -> dict:
        revision = self.store.revision(source_id, revision_id)
        files = {name: content.decode() for name, content in revision.bundle.files.items()}
        before = {}
        if revision.parent_id:
            parent = self.store.revision(source_id, revision.parent_id)
            before = {name: content.decode() for name, content in parent.bundle.files.items()}
        diff = {}
        for name in sorted(before.keys() | files.keys()):
            if before.get(name) == files.get(name):
                continue
            diff[name] = document_diff(before.get(name, ""), files.get(name, ""),
                                       f"a/{name}" if name in before else "/dev/null",
                                       f"b/{name}" if name in files else "/dev/null")
        return {**revision.model_dump(exclude={"bundle"}), "bundle_hash": revision.bundle_hash,
                "format": revision.bundle.format, "files": files, "diff": diff,
                "validation": self.store.strategy_validation(source_id, revision_id),
                "messages": [item.model_dump() for item in self.store.adjustment_messages(source_id, revision_id, session_id)]}

    def source(self, source_id: str) -> dict:
        job = next((item for item in self.imports.jobs.listing() if item["id"] == source_id), None)
        published = job is not None and job["state"] == "completed" and job.get("source_id") == source_id
        if job is not None and not published:
            return self._import_source(job)
        found = self._source_record(source_id)
        return {**found, "video_url": self.video_url(found)}

    def _import_source(self, job: dict) -> dict:
        """A generation job is a folder row until its source document is published."""
        detail = self.imports.detail(job["id"])
        video = next((name for name in detail["files"]
                      if name.rsplit("/", 1)[-1] in {"video.mp4", "video.webm", "video.mkv"}), None)
        return {**pending_entry(job), "sources": detail["sources"],
                "source_count": detail["source_count"], "ready_count": detail["ready_count"],
                "progress_revision": detail.get("progress_revision"),
                "video_url": (f"/api/experiments/imports/{quote(job['id'], safe='')}/files/{video}"
                              if video else None)}

    def delete_source(self, source_id: str) -> dict:
        """Delete a generated folder outright; hide a committed catalog folder."""
        jobs = {job["id"]: job for job in self.imports.jobs.listing()}
        job = jobs.get(source_id)
        if job:
            if job["state"] not in {"completed", "failed", "blocked", "interrupted", "cancelled",
                                    "awaiting_partial_decision"}:
                raise Conflict("Cancel this generation before deleting it")
            self.store.delete_source(source_id)
            removed = self.imports.jobs.delete(source_id, identity=job["id"])
            if job.get("source_id") and job["source_id"] != source_id:
                self.store.delete_source(job["source_id"])
                self.imports.jobs.delete(job["source_id"])
                removed["jobs"].append(job["source_id"])
            for identity in {source_id, job.get("source_id"), *removed["jobs"]} - {None}:
                self.imports.jobs.remove_directory(identity)
                shutil.rmtree(self.store.root / "harness" / identity, ignore_errors=True)
            return {"deleted": True, "hidden": False}
        source_by_id(source_id, self.imports.jobs.sources())
        self.store.hide_source(source_id)
        return {"deleted": False, "hidden": True}

    def restore_source(self, source_id: str) -> dict:
        source_by_id(source_id, self.imports.jobs.sources())
        self.store.unhide_source(source_id)
        return {"deleted": False, "hidden": False}

    def locate_video(self, source: dict) -> Path | None:
        """The folder clip is video.mp4 beside that folder's writeup."""
        identity = str(source.get("id") or "")
        if not identity or any(part in identity for part in ("/", "\\", "\x00")) or identity in {".", ".."}:
            return None
        roots = (
            (Path(__file__).resolve().parents[2] / "indicator-vides").resolve(),
            (self.store.root / "sources").resolve(),
        )
        for root in roots:
            directory = (root / identity).resolve()
            if not directory.is_dir() or not directory.is_relative_to(root):
                continue
            candidates = [directory, *sorted(path for path in (directory / "evidence").glob("*")
                                             if path.is_dir())]
            for holder in candidates:
                for suffix in (".mp4", ".webm", ".mkv"):
                    path = (holder / f"video{suffix}").resolve()
                    if path.is_file() and path.parent == holder and path.suffix == suffix \
                            and path.is_relative_to(directory):
                        return path
        return None

    def video_url(self, source: dict) -> str | None:
        if self.locate_video(source) is None:
            return None
        return "/api/experiments/sources/" + quote(str(source["id"]), safe="") + "/video"

    def source_video(self, source_id: str) -> Path:
        path = self.locate_video(source_by_id(source_id, self.imports.jobs.sources()))
        if path is None:
            raise KeyError("No saved video for this folder")
        return path

    def _freeze_revision(self, source_id: str, reference: RevisionReference, request: BatchRequest) -> dict:
        if source_id != reference.source_id:
            raise ValueError("Selected revision belongs to a different experiment folder")
        revision = self.store.revision(source_id, reference.revision_id)
        if reference.bundle_hash != revision.bundle_hash:
            raise Conflict("Selected revision hash changed. Reload the workspace.")
        source = {key: value for key, value in self.pinned_source(revision).items() if key not in {"native", "writeup_version"}}
        policy, sides, blocker = revision_scope(source, revision)
        if blocker:
            raise ValueError(blocker)
        if policy == "research-hold20-v3" and revision.pins.adapter_version == "experiments-v5" and source["number"] in V5_RESEARCH:
            source = {**source, "requires_borrow": False, **V5_RESEARCH[source["number"]]}
        if policy == "research-hold20-v3" and revision.pins.adapter_version == "experiments-v3":
            short_only = source["number"] == 431
            source = {**source, "adapter_version": revision.pins.adapter_version, "kind": "trades",
                      "family_id": revision.pins.family_id, "policy_id": policy,
                      "scope": "Historical 20-session research proxy", "tested_label": "Historical 20-session research proxy",
                      "markets": ["us"] if short_only else ["us", "ph"], "requires_borrow": short_only,
                      "parameters": {"hold_bars": 20, "outcome_horizons": [20], "outcome_basis": "all eligible triggers"},
                      "assumptions": ["Fixed notional, next-open fills, scheduled exit after 20 sessions."],
                      "limitations": ["Historical proxy with its original signal revision."]}
        contract = format_contract(revision.bundle.format)
        if contract is None:
            raise ValueError("A notes-only revision has no runnable strategy")
        markets = source.get("markets") if revision.pins.execution_policy else ["us", "ph"]
        symbols = (source.get("symbols") or []) if revision.pins.execution_policy else []
        requires_borrow = bool(source.get("requires_borrow")) if revision.pins.execution_policy else False
        if revision.bundle.rules_json is not None:
            spec = parse_rules(revision.bundle.rules_json)
            markets = [market for market in markets if market in spec.markets]
            if spec.symbols:
                symbols = [symbol for symbol in symbols if symbol in spec.symbols] if symbols else spec.symbols
                if not symbols:
                    raise ValueError("The revision's symbols do not overlap its approved source universe")
            requires_borrow = requires_borrow or all(variant.side == "short" for variant in spec.variants)
        if request.market not in markets:
            raise ValueError("This revision's source universe is unsupported in the selected market")
        if request.market == "ph" and requires_borrow:
            raise ValueError("The PH book is long-only")
        if requires_borrow and request.short_policy != "assume-borrow":
            raise ValueError("Short-only study requires the assumed-borrow research setting")
        if symbols and request.symbols and not set(symbols).intersection(request.symbols):
            raise ValueError("The requested symbols exclude every symbol supported by this revision")
        validation = self.store.strategy_validation(revision.source_id, revision.revision_id)
        if validation is None or validation["status"] == "unavailable":
            validation = validate_strategy(revision, validation_tape(), allowed_sides=sides, policy=policy).model_dump()
            self.store.save_strategy_validation(validation)
        if (validation["status"] != "ready" or validation["bundle_hash"] != revision.bundle_hash
                or validation.get("contract_version") != contract or validation.get("execution_policy") != policy):
            raise ValueError(validation.get("diagnostic") or "The exact revision must pass validation before backtesting")
        if revision.bundle.format == "python":
            from core.pattern_edit_worker import CandidateRunner, SandboxUnavailable

            try:
                CandidateRunner().available()
            except SandboxUnavailable as exc:
                raise ValueError(str(exc)) from exc
        frozen = {**revision.model_dump(exclude={"bundle"}), "bundle_hash": revision.bundle_hash,
                  "format": revision.bundle.format, "contract_version": contract, "policy_id": policy,
                  "allowed_sides": sorted(sides), "files": {name: text.decode() for name, text in revision.bundle.files.items()}}
        tested = source.get("tested_label") if revision.pins.execution_policy else "Derived daily OHLCV research"
        return {**source, "availability": "ready", "source_availability": source["availability"],
                "source_blocker": source.get("blocker"), "blocker": None,
                "kind": source["kind"] if revision.pins.execution_policy else "trades",
                "markets": markets, "symbols": symbols, "requires_borrow": requires_borrow,
                "policy_id": policy, "tested_label": f"User revision · {tested}", "revision": frozen}

    def submit(self, request: BatchRequest, *, background: bool = True) -> dict:
        manifest = []
        additional = self.imports.jobs.sources()
        originals = {s["id"]: s for s in (*sources(), *additional)}
        available = catalog(additional, writeups=self.writeups.heads() if self.writeups else None,
                            hidden=self.store.hidden_sources())
        if set(request.source_ids) - {s["id"] for s in available}:
            raise ValueError("Unknown selected experiment source")
        for entry in available:
            if request.source_ids and entry["id"] not in request.source_ids:
                continue
            if request.revision is not None:
                manifest.append(self._freeze_revision(entry["id"], request.revision, request))
                continue
            baseline = originals[entry["id"]]
            if version_id := entry.get("writeup_version_id"):
                version = self._writeup_store().version(baseline, version_id)
                baseline = {**baseline, "writeup": version["content"]}
            entry = {**baseline, **entry}
            if native := entry.get("native"):
                entry.update(kind=native["kind"], tested_label=native["scope"], scope=native["scope"],
                             markets=native["markets"], assumptions=native["assumptions"],
                             limitations=native["limitations"],
                             parameters={"timeframes": native["requirements"], "code_version": native["version"]})
                if request.market not in native["markets"]:
                    entry.update(availability="blocked", blocker="Custom code is unavailable for the selected market")
            elif entry["availability"] == "ready" and request.market not in entry["markets"]:
                entry = {**entry, "availability": "blocked", "blocker": "Source universe/contract is unsupported in this market"}
            if entry.get("requires_borrow") and request.market == "us" and request.short_policy == "exclude":
                entry = {**entry, "availability": "blocked", "blocker": "Short-only study requires the assumed-borrow research setting"}
            manifest.append(entry)
        payload = request.model_dump(mode="json")
        if request.history_batch_id:
            frozen = self.store.frozen_inputs(request.history_batch_id)
            if any(frozen["request"].get(k) != payload[k] for k in ("market", "start_date", "end_date", "n_symbols", "symbols")):
                raise ValueError("Retesting saved history requires the original market, dates and universe")
            manifest[0]["frozen_inputs"] = {"batch_id": request.history_batch_id,
                                             "dataset_sha256": frozen["progress"]["dataset_sha256"],
                                             "retest_engine_sha256": _engine_hash()}
        else:
            payload.pop("history_batch_id")
        if request.revision is None:
            payload.pop("revision")
        batch_id, created = self.store.create(payload, manifest)
        if created:
            self._launch(batch_id, background=background)
        return self.snapshot(batch_id)

    def _isolated(self) -> bool:
        """Only the production loaders are safe to reconstruct in a worker process."""
        return (self.enumerate_symbols is resolve_universe and self.loader is raw_symbol
                and self.stream_loader is load_streams)

    def _launch(self, batch_id: str, *, background: bool) -> None:
        if not background:
            self.execute(batch_id)
            return
        if self._isolated():
            process = multiprocessing.get_context("spawn").Process(
                target=_execute_batch,
                args=(str(self.store.root), batch_id, self.workers, self.total_threads),
                name=f"experiments-{batch_id[:8]}")
            process.start()
            with self._lock:
                self._processes[batch_id] = process
            threading.Thread(target=self._reap, args=(batch_id, process), daemon=True,
                             name=f"experiments-reap-{batch_id[:8]}").start()
            return
        thread = threading.Thread(target=self.execute, args=(batch_id,),
                                  name=f"experiments-{batch_id[:8]}", daemon=True)
        with self._lock:
            self._threads[batch_id] = thread
        thread.start()

    def _reap(self, batch_id: str, process) -> None:
        process.join()
        with self._lock:
            self._processes.pop(batch_id, None)

    def snapshot(self, batch_id: str) -> dict:
        batch = self.store.batch(batch_id, manifest=True)
        batch["sources"] = [{k:v for k,v in source.items() if k not in {"writeup", "plan"}}
                            for source in batch.pop("manifest")]
        batch["runs"] = self.store.runs(batch_id)
        counts = defaultdict(int)
        for run in batch["runs"]:
            counts[run["state"]] += 1
        batch["counts"] = dict(counts)
        return batch

    def status(self, batch_id: str) -> dict:
        """Polling payload: lifecycle and counters without manifests or summaries."""
        batch = self.store.batch(batch_id)
        runs = self.store.runs(batch_id, summaries=False)
        counts = defaultdict(int)
        for run in runs:
            counts[run["state"]] += 1
        progress = {key: value for key, value in batch["progress"].items()
                    if key not in {"symbols", "stream_digests"}}
        return {"id": batch["id"], "state": batch["state"], "error": batch["error"],
                "created": batch["created"], "updated": batch["updated"],
                "progress": progress, "runs": runs, "counts": dict(counts)}

    def _native_streams(self, batch_id: str, symbol: str, rows: list[dict], request: BatchRequest,
                        requirements: tuple[str, ...], progress: dict) -> list[dict] | None:
        """Freeze the intraday streams this symbol uses and report their digests."""
        if not requirements:
            return None
        warmup = request.start_date - timedelta(days=min(370, request.start_date.toordinal() - 1))
        streams = load_native_streams(symbol, request.market, requirements, rows=rows, start=warmup,
                                      end=request.end_date, now=int(time.time()), loader=self.stream_loader)
        digests = {}
        try:
            for stream in streams:
                digests[stream.interval] = self.store.save_stream(batch_id, symbol, stream)
        except Conflict:
            if self.store.cancelled(batch_id):
                raise Cancelled() from None
            raise
        progress.setdefault("stream_digests", {})[symbol] = digests
        return [stream.model_dump(mode="json") for stream in streams]

    def _frozen_media(self, source: dict) -> bool:
        """Frozen media is available only when its bytes match the recorded hash."""
        path = self.locate_video(source)
        if path is None:
            return False
        expected = next((member["media"] for member in source.get("sources", ())
                         if member.get("media")), None)
        if expected and expected.get("sha256"):
            with path.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != expected["sha256"]:
                    return False
        return True

    def detail(self, batch_id: str, source_id: str) -> dict:
        batch = self.store.batch(batch_id, manifest=True)
        entry = next((s for s in batch["manifest"] if s["id"] == source_id), None)
        run = next((r for r in self.store.runs(batch_id) if r["source"] == source_id), None)
        if entry is None or run is None:
            raise KeyError("Experiment folder not found in this batch")
        media = self._frozen_media(entry)
        return {"batch_id": batch_id, "request": batch["request"],
                "source": {**entry, "media_available": media,
                           "video_url": self.video_url(entry) if media else None}, "run": run,
                "provenance": batch["progress"]}

    def execute(self, batch_id: str) -> None:
        stop = threading.Event()
        # Network loading and a single expensive adapter can outlive a polling
        # interval; heartbeat the lease independently of that work.
        progress = {"stage": "loading", "completed_symbols": 0, "total_symbols": None,
                    "tape_version": 2, "quarantined_rows": 0, "data_errors": [], "engine_sha256": _engine_hash(),
                    "stream_digests": {},
                    "universe_membership": "current snapshot; historical membership/delistings unverified",
                    "corporate_actions": "provider adjustments unverified",
                    "price_basis": "provider OHLC for signals and fills; adjustment status unknown",
                    "security_type": "unverified", "delistings": "no delisting or recovery feed",
                    "distributions": "no dividend or split entitlement ledger"}

        def beat() -> None:
            while not stop.wait(15):
                try:
                    stage = "loading" if progress["stage"] == "loading" else "processing"
                    snapshot = {**progress,
                                "stream_digests": dict(progress.get("stream_digests") or {}),
                                "data_errors": list(progress.get("data_errors") or [])}
                    if not self.store.heartbeat(batch_id, stage, snapshot):
                        return
                except Exception:
                    log.exception("Experiments | heartbeat failed")

        heartbeat = threading.Thread(target=beat, daemon=True, name=f"experiment-lease-{batch_id[:8]}")
        heartbeat.start()
        try:
            batch = self.store.batch(batch_id, manifest=True)
            request = BatchRequest.model_validate(batch["request"])
            active = [s for s in batch["manifest"] if s["availability"] == "ready"]
            frozen_reference = active[0].get("frozen_inputs") if len(active) == 1 else None
            frozen = self.store.frozen_inputs(frozen_reference["batch_id"]) if frozen_reference else None
            if frozen:
                base_progress = frozen["progress"]
                expected_engine = (frozen_reference["retest_engine_sha256"] if request.history_batch_id
                                   else base_progress["engine_sha256"])
                if (progress["engine_sha256"] != expected_engine
                        or base_progress["dataset_sha256"] != frozen_reference["dataset_sha256"]):
                    raise ValueError("Frozen comparison inputs or engine version changed")
                progress.update({key: base_progress[key] for key in ("effective_last_session", "history_closed_through")})
                progress["frozen_inputs_batch_id"] = frozen_reference["batch_id"]
                if request.market == "us" and request.txn_cost_pct is None and not active[0].get("native"):
                    request = request.model_copy(update={"txn_cost_pct": base_progress["txn_cost_pct"]})
            else:
                closed_through = last_closed_session_date(request.market)
                progress["effective_last_session"] = evaluable_session(request.market, request.end_date,
                                                                         closed_through=closed_through).isoformat()
                progress["history_closed_through"] = closed_through.isoformat()
            progress["trial_families"] = sorted({s["family_id"] for s in active if s.get("family_id")})
            progress["evaluation"] = {"holdout_start": str(request.holdout_start) if request.holdout_start else None,
                                      "metric": "net P&L per variant", "selection": "all trials retained",
                                      "window_policy": "flat start; outcomes censored at each boundary"}
            if not self.store.heartbeat(batch_id, "loading", progress):
                raise Cancelled()
            if not active:
                self.store.finish(batch_id, "completed-with-blockers")
                return
            symbols = frozen["progress"]["symbols"] if frozen else self.enumerate_symbols(request.market, request.symbols, request.n_symbols)
            if not symbols:
                raise ValueError("No history symbols were available; the batch cannot be evaluated")
            progress.update(total_symbols=len(symbols), symbols=symbols,
                            history_market=request.market,
                            currency=get_market(request.market).currency,
                            fee_model="ph-broker-0.25pct-vat-and-dated-stt-v1" if request.market == "ph" and request.txn_cost_pct is None else "fixed-per-side",
                            txn_cost_pct=get_market("us").txn_cost_pct if request.market == "us" and request.txn_cost_pct is None else request.txn_cost_pct)
            if request.n_symbols and not request.symbols:
                progress["universe_rank"] = {
                    "requested": request.n_symbols,
                    "with_history": len(symbols),
                    "order": get_market(request.market).universe_order,
                }
            progress["effective_settings"] = {**request.model_dump(mode="json", exclude={"idempotency_key", "source_ids", "revision"}),
                                               "txn_cost_pct": progress["txn_cost_pct"], "fee_model": progress["fee_model"],
                                               "effective_last_session": progress["effective_last_session"]}
            summaries = {s["id"]: _empty_summary(s) for s in active}
            failures = set()
            dataset_hash = hashlib.sha256()
            # One symbol stays on this thread. Two or more share a process pool;
            # results are still merged in symbol order.
            progress["scan_workers"] = min(self.workers, len(symbols)) if not frozen else 1
            custom = sum(1 for source in active if source.get("native"))
            progress.update(scan_mode="single-process" if progress["scan_workers"] == 1 else "process-pool",
                            custom_workers=custom, ordinary_workers=len(active) - custom)
            if frozen:
                self._scan_frozen(batch_id, request, active, summaries, failures, dataset_hash, progress, frozen)
            elif progress["scan_workers"] > 1:
                self._scan_parallel(batch_id, request, active, symbols, summaries, failures, dataset_hash, progress)
            else:
                self._scan_sequential(batch_id, request, active, symbols, summaries, failures, dataset_hash, progress)
            if frozen and dataset_hash.hexdigest() != frozen_reference["dataset_sha256"]:
                raise ValueError("Baseline replay dataset differs from the candidate inputs")
            for source in active:
                source_id = source["id"]
                if source_id in failures:
                    continue
                summary = _present(summaries[source_id], request, final=True)
                coverage = summary["coverage"]
                state, error = "completed", None
                evaluated = coverage["evaluated_symbols"] or summary.get("holdout", {}).get("coverage", {}).get("evaluated_symbols")
                if (coverage["history_failed"] and not evaluated
                        and not coverage["outside_source_universe"]):
                    state, error = "failed", "History failed for every symbol; partial results are retained"
                elif not evaluated:
                    required = source.get("symbols") or []
                    if required:
                        state, error = "blocked", (
                            "Strategy and benchmark unavailable for required symbols: "
                            + ", ".join(required))
                    else:
                        state, error = "blocked", (
                            next(iter(summary.get("unavailable_reasons", {})), None)
                            or "No eligible symbol has sufficient in-range history and warm-up for this source")
                self.store.update_run(batch_id, source_id, state, len(symbols), summary, error)
            states = {r["state"] for r in self.store.runs(batch_id)}
            status = "failed" if "failed" in states else "completed-with-blockers" if "blocked" in states else "completed"
            progress.update(stage="pruning")
            self.store.heartbeat(batch_id, "processing", progress)
            try:
                from config import settings

                pruned = self.store.prune(settings.experiments_retain_batches, protect=batch_id)
                if pruned["batches"]:
                    log.info(f"Experiments | pruned {pruned['batches']} old batches "
                             f"({pruned['rows']:,} rows, {pruned['freelist_bytes']/1e9:.1f} GB freed)")
            except Exception:
                log.exception("Experiments | retention prune failed")
            progress.update(stage="finished", dataset_sha256=dataset_hash.hexdigest())
            if not self.store.heartbeat(batch_id, "processing", progress):
                raise Cancelled()
            self.store.finish(batch_id, status, "Some folder runs failed; review their retained results" if status == "failed" else None)
        except Cancelled:
            self.store.finish(batch_id, "cancelled", "Cancelled by user; partial results are retained")
        except Exception as exc:
            log.exception("Experiments | batch failed")
            from core.experiments.history import HistoryUnavailable

            error = str(exc) if isinstance(exc, (HistoryUnavailable,ValueError)) else "Experiment batch failed while preparing history; check history access and server logs"
            self.store.finish(batch_id, "failed", error)
        finally:
            stop.set()
            with self._lock:
                self._threads.pop(batch_id, None)

    def _scan_sequential(self, batch_id: str, request: BatchRequest, active: list[dict], symbols: list[str],
                         summaries: dict, failures: set[str], dataset_hash, progress: dict) -> None:
        closed_through = date.fromisoformat(progress["history_closed_through"])
        requirements = native_requirements(active)
        for index, symbol in enumerate(symbols):
            if self.store.cancelled(batch_id):
                raise Cancelled()
            progress.update(stage="loading", current_symbol=symbol)
            prepared = prepare_history(self.loader, symbol, request.market, request.end_date,
                                       closed_through=closed_through)
            if prepared["error"] is None and self.store.cancelled(batch_id):
                raise Cancelled()
            if prepared["error"] is not None:
                outcome = {"issues": prepared["issues"], "error": prepared["error"],
                           "cancelled": False, "results": []}
            else:
                progress["stage"] = "processing"
                job = {"symbol": symbol, "request": request.model_dump(mode="json"), "sources": active,
                       "store_root": str(self.store.root), "batch_id": batch_id, "load": False,
                       "rows": prepared["rows"], "issues": prepared["issues"],
                       "effective_session": progress["effective_last_session"],
                       "history_closed_through": progress["history_closed_through"]}
                if requirements:
                    job["streams"] = self._native_streams(batch_id, symbol, prepared["rows"], request,
                                                          requirements, progress)
                outcome = scan_symbol(job)
            self._record_parallel_symbol(
                batch_id, request, active, summaries, failures, dataset_hash, progress,
                index=index, symbol=symbol, record={"outcome": outcome, "parent_rows": prepared["rows"]})

    def _scan_frozen(self, batch_id: str, request: BatchRequest, active: list[dict], summaries: dict,
                     failures: set[str], dataset_hash, progress: dict, frozen: dict) -> None:
        from core.independent_experiments.contracts import FrozenStream
        from core.independent_experiments.history import daily_stream

        requirements = native_requirements(active)
        previous = progress["frozen_inputs_batch_id"]
        for index, symbol in enumerate(progress["symbols"]):
            if self.store.cancelled(batch_id):
                raise Cancelled()
            progress["current_symbol"] = symbol
            rows, issues = self.store.frozen_symbol(previous, symbol, frozen["digests"].get(symbol))
            if rows is None:
                outcome = {"issues": issues, "frozen_history_error": frozen["errors"][symbol]}
            else:
                job = {"symbol": symbol, "request": request.model_dump(mode="json"), "sources": active,
                       "store_root": str(self.store.root), "batch_id": batch_id, "rows": rows,
                       "effective_session": progress["effective_last_session"], "issues": issues}
                if requirements:
                    saved = frozen["progress"].get("stream_digests", {}).get(symbol, {})
                    streams = []
                    for interval in requirements:
                        if interval in saved:
                            streams.append(self.store.frozen_stream(previous, symbol, interval,
                                                                   expected_digest=saved[interval]))
                        elif interval == "1d":
                            streams.append(daily_stream(rows or [], request.market))
                        else:
                            streams.append(FrozenStream(interval=interval,
                                                        reason=f"No frozen {interval} history for {symbol}"))
                    progress.setdefault("stream_digests", {})[symbol] = {
                        stream.interval: stream.digest for stream in streams}
                    job["streams"] = [stream.model_dump(mode="json") for stream in streams]
                outcome = scan_symbol(job)
            self._record_parallel_symbol(batch_id, request, active, summaries, failures, dataset_hash, progress,
                                         index=index, symbol=symbol, record={"outcome": outcome, "parent_rows": rows})

    def _scan_parallel(self, batch_id: str, request: BatchRequest, active: list[dict], symbols: list[str],
                       summaries: dict, failures: set[str], dataset_hash, progress: dict) -> None:
        """Replay symbols on a process pool and merge them in list order."""
        pool_size = min(self.workers, len(symbols))
        worker_load = self.loader is raw_symbol
        requirements = native_requirements(active)
        parent_load = not worker_load or bool(requirements)
        closed_through = date.fromisoformat(progress["history_closed_through"])
        log.info(f"Experiments | scanning {len(symbols)} symbols on {pool_size} workers")
        compact = [{"id": source["id"], "number": source["number"], "symbols": source.get("symbols"),
                    "rule_spec": source.get("rule_spec"), "revision": source.get("revision"),
                    "native": source.get("native")}
                   for source in active]
        request_payload = request.model_dump(mode="json")
        ready: dict[int, dict] = {}
        inflight: dict = {}
        cursor = 0
        next_commit = 0
        stop = False
        announced = False
        pool: ProcessPoolExecutor | None = None
        saved_blas = _blas_single_thread()

        def submit(job: dict, spec: dict) -> None:
            nonlocal pool
            if pool is None:
                pool = ProcessPoolExecutor(max_workers=pool_size, mp_context=multiprocessing.get_context("spawn"))
            inflight[pool.submit(scan_symbol, job)] = spec

        try:
            while next_commit < len(symbols):
                while not stop and cursor < len(symbols) and len(inflight) < pool_size:
                    if self.store.cancelled(batch_id):
                        stop = True
                        break
                    index = cursor
                    symbol = symbols[cursor]
                    cursor += 1
                    progress.update(stage="loading", current_symbol=symbol, inflight=len(inflight) + 1)
                    job = {"symbol": symbol, "request": request_payload, "sources": compact,
                           "store_root": str(self.store.root), "batch_id": batch_id, "load": worker_load,
                           "effective_session": progress["effective_last_session"],
                           "history_closed_through": progress["history_closed_through"]}
                    if not parent_load:
                        submit(job, {"index": index, "symbol": symbol})
                        continue
                    prepared = prepare_history(self.loader, symbol, request.market, request.end_date, closed_through=closed_through)
                    if prepared["error"] is not None or self.store.cancelled(batch_id):
                        ready[index] = {"symbol": symbol, "parent_rows": prepared["rows"], "outcome": {
                            "issues": prepared["issues"], "error": prepared["error"],
                            "cancelled": prepared["error"] is None and self.store.cancelled(batch_id),
                            "results": []}}
                        if self.store.cancelled(batch_id):
                            stop = True
                            break
                        continue
                    job["load"] = False
                    job["rows"] = prepared["rows"]
                    job["issues"] = prepared["issues"]
                    if requirements:
                        job["streams"] = self._native_streams(batch_id, symbol, prepared["rows"], request,
                                                              requirements, progress)
                    submit(job, {"index": index, "symbol": symbol, "parent_rows": prepared["rows"]})
                progress["current_symbol"] = symbols[next_commit]
                progress["inflight"] = len(inflight)
                if not announced and len(inflight) > 1:
                    self.store.heartbeat(batch_id, "processing", dict(progress))
                    announced = True
                if next_commit in ready:
                    self._record_parallel_symbol(
                        batch_id, request, active, summaries, failures, dataset_hash, progress,
                        index=next_commit, symbol=symbols[next_commit], record=ready.pop(next_commit))
                    next_commit += 1
                    if self.store.cancelled(batch_id):
                        self._stop_parallel(batch_id, progress)
                        raise Cancelled()
                    continue
                if not inflight:
                    if self.store.cancelled(batch_id) or stop:
                        self._stop_parallel(batch_id, progress)
                        raise Cancelled()
                    raise RuntimeError("Experiment scan stopped before every symbol was recorded")
                done, _ = wait(set(inflight), return_when=FIRST_COMPLETED)
                for future in done:
                    spec = inflight.pop(future)
                    try:
                        outcome = future.result()
                    except Cancelled:
                        outcome = {"issues": [], "error": None, "cancelled": True, "results": []}
                    except BrokenProcessPool:
                        raise
                    except Exception as exc:
                        log.exception(f"Experiments | symbol scan failed: {spec['symbol']}")
                        outcome = {"issues": [], "error": exc, "cancelled": False, "results": []}
                    record = {"symbol": spec["symbol"], "outcome": outcome}
                    if "parent_rows" in spec:
                        record["parent_rows"] = spec["parent_rows"]
                    ready[spec["index"]] = record
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)
            _restore_blas(saved_blas)

    def _stop_parallel(self, batch_id: str, progress: dict) -> None:
        progress["inflight"] = 0
        self.store.heartbeat(batch_id, "processing", dict(progress))

    def _record_parallel_symbol(self, batch_id: str, request: BatchRequest, active: list[dict], summaries: dict,
                                failures: set[str], dataset_hash, progress: dict, *, index: int, symbol: str,
                                record: dict) -> None:
        outcome = record["outcome"]
        issues = outcome.get("issues") or []
        frozen_error = outcome.get("frozen_history_error")
        error = outcome.get("error") or frozen_error
        if error is None and outcome.get("error_type"):
            error = _history_exception(outcome["error_type"], outcome.get("error_text") or "")
        cancelled = bool(outcome.get("cancelled"))
        results = outcome.get("results") or []
        rows = record["parent_rows"] if "parent_rows" in record else outcome.get("rows")
        if issues:
            self.store.save_quarantine(batch_id, symbol, issues)
            progress["quarantined_rows"] += len(issues)
        if error is not None:
            log.warning(f"Experiments | history failed for {symbol}: {type(error).__name__}")
            progress["data_errors"].append({"symbol": symbol, "reason": frozen_error or _data_error(error)})
            progress["completed_symbols"] = index + 1
            for source in active:
                summary = summaries[source["id"]]
                if "native" in source and source["native"]["requirements"] != ["1d"]:
                    continue  # intraday folders read their own streams, not this daily frame
                summary["coverage"]["history_failed"] += 1
                self.store.update_run(batch_id, source["id"], "processing", index + 1, _present(summary, request))
            self.store.heartbeat(batch_id, "loading", dict(progress))
            return
        if cancelled and not results:
            self._stop_parallel(batch_id, progress)
            raise Cancelled()
        if rows is None:
            raise ValueError(f"Experiment scan returned no history for {symbol}")
        digest = self.store.dataset(batch_id, symbol, rows)
        dataset_hash.update(f"{symbol}:{digest}\n".encode())
        progress["stage"] = "processing"
        total = progress.get("total_symbols") or 0
        cadence = (bool(total) and index + 1 >= total) or (index + 1) % SUMMARY_EVERY == 0
        by_id = {item["id"]: item for item in results}
        for source in active:
            source_id = source["id"]
            if source_id in failures:
                continue
            summary = summaries[source_id]
            item = by_id.get(source_id)
            try:
                if item is None:
                    if cancelled or self.store.cancelled(batch_id):
                        self._stop_parallel(batch_id, progress)
                        raise Cancelled()
                    raise RuntimeError("missing scan result")
                if item.get("skip"):
                    summary["coverage"]["outside_source_universe"] += 1
                elif item.get("fail"):
                    log.error(f"Experiments | adapter failed: {source_id}\n{item.get('trace') or ''}")
                    failures.add(source_id)
                    self.store.update_run(batch_id, source_id, "failed", index + 1, _present(summary, request),
                                          item.get("error") or "Adapter failed; see server logs")
                    continue
                else:
                    result = item["result"]
                    self.store.save_result(batch_id, source_id, symbol, result)
                    _merge(summary, result)
                    if item.get("error"):
                        failures.add(source_id)
                        self.store.update_run(batch_id, source_id, "failed", index + 1,
                                              _present(summary, request), item["error"])
                        continue
                if cadence:
                    self.store.update_run(batch_id, source_id, "processing", index + 1, _present(summary, request))
            except Cancelled:
                raise
            except Exception:
                log.exception(f"Experiments | adapter failed: {source_id}")
                failures.add(source_id)
                self.store.update_run(batch_id, source_id, "failed", index + 1, _present(summary, request),
                                      "Adapter failed; see server logs")
        progress.update(completed_symbols=index + 1, dataset_sha256=dataset_hash.hexdigest())
        if cancelled or (cadence and not self.store.heartbeat(batch_id, "processing", dict(progress))):
            self._stop_parallel(batch_id, progress)
            raise Cancelled()


_BLAS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


def _blas_single_thread() -> dict[str, str | None]:
    """Spawned children read this before they import numpy. Restore it after the pool stops."""
    previous = {key: os.environ.get(key) for key in _BLAS}
    for key in _BLAS:
        os.environ[key] = "1"
    return previous


def _restore_blas(previous: dict[str, str | None]) -> None:
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _history_exception(name: str, text: str) -> Exception:
    from core.experiments.history import HistoryUnavailable

    if name == "HistoryUnavailable":
        return HistoryUnavailable(text)
    if name == "ValueError":
        return ValueError(text)
    if name == "KeyError":
        return KeyError(text)
    if name == "TypeError":
        return TypeError(text)
    return RuntimeError(text)


def _engine_hash() -> str:
    digest = hashlib.sha256()
    root = Path(__file__).resolve().parents[2]
    paths = [*Path(__file__).parent.glob("*.py"), *(root / "core/independent_experiments").glob("*.py"),
             root / "core/market.py", root / "core/pattern_edit_worker.py", root / "indicators/_math.py",
             root / "indicators/__init__.py",
             root / "data/db.py", root / "data/history.py"]
    for package in ("numpy", "pandas", "pydantic"):
        digest.update(f"{package}={version(package)}".encode())
    for path in sorted(paths):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _data_error(exc: Exception) -> str:
    from core.experiments.history import HistoryUnavailable

    if isinstance(exc, HistoryUnavailable):
        return "History unavailable; request failed (not an empty history)"
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return "History has invalid, missing or conflicting OHLCV fields"
    return "History loading failed; check server logs"


def _empty_summary(source: dict) -> dict:
    return {"kind": source["kind"], "tested_label": source.get("tested_label"),
            "family_id": source.get("family_id"), "coverage": {"evaluated_symbols": 0, "history_failed": 0,
            "insufficient_history": 0, "outside_source_universe": 0, "no_history":0,"no_in_range_bars":0},
            "variants": {}, "equity": {}, "exposure": {}, "signal_count": 0, "trade_count": 0, "open_count": 0}


def _merge(summary: dict, result: dict) -> None:
    if "holdout" in result:
        if "_holdout" not in summary:
            summary["_holdout"] = _empty_summary(summary)
        _merge(summary["_holdout"], result["holdout"])
    if result.get("control"):
        if "_control" not in summary:
            summary["_control"] = _empty_summary({"kind":"trades"})
        _merge(summary["_control"], result["control"])
    evaluated = any(v.get("status") == "completed" for v in result["variants"].values())
    reason = result["coverage"].get("reason")
    if result.get("code_version"):
        if result.get("custom_chart"):
            summary.setdefault("chart_symbols", []).append(result["symbol"])
        if reason:
            unavailable = summary.setdefault("unavailable_reasons", {})
            unavailable[reason] = unavailable.get(reason, 0) + 1
        for interval, coverage in result["coverage"]["intervals"].items():
            totals = summary.setdefault("native_intervals", {}).setdefault(
                interval, {"symbols_with_bars": 0, "symbols_without_bars": 0, "missing_bars": 0})
            totals["symbols_with_bars" if coverage["in_range_bars"] else "symbols_without_bars"] += 1
            totals["missing_bars"] += coverage["missing_bars"]
    if reason == "No history":
        bucket = "no_history"
    elif reason == "No bars inside the selected dates":
        bucket = "no_in_range_bars"
    elif evaluated:
        bucket = "evaluated_symbols"
    else:
        bucket = "insufficient_history"
    summary["coverage"][bucket] += 1
    summary["signal_count"] += sum(v.get("funnel", {}).get("raw", 0) for v in result["variants"].values())
    summary["trade_count"] += len(result["trades"])
    summary["open_count"] += len(result["positions"])
    open_counts = defaultdict(int)
    for position in result["positions"]:
        open_counts[position["variant"]] += 1
    for name, values in result["variants"].items():
        if values["status"] != "completed":
            continue
        total = summary["variants"].setdefault(name, {"status": "completed", "kind": values["kind"],
                                                     "account_model": values["account_model"], "funnel": {}})
        total["open_count"] = total.get("open_count", 0) + open_counts[name]
        for key, value in values.items():
            if key in {"status", "kind", "account_model", "funnel"}:
                continue
            total[key] = total.get(key, 0) + value if value is not None else None
        for key, count in values["funnel"].items():
            total["funnel"][key] = total["funnel"].get(key, 0) + count
    samples = summary.setdefault("_samples", {})
    for trade in result["trades"]:
        samples.setdefault(trade["variant"], []).append(trade["pnl"])
    contributors = summary.setdefault("_contributors", {})
    for name, stats in result["variants"].items():
        if stats.get("trade_count"):
            symbol = result["symbol"]
            contributors.setdefault(name, {})[symbol] = stats["realized_pnl"]
    for outcome in result["outcomes"]:
        total = summary["variants"][outcome["variant"]].setdefault("outcomes",{}).setdefault(
            str(outcome["horizon"]), {"complete":0,"censored":0,"positive":0,
                                      "excursion_count":0, "sum_return_pct":0.0,"sum_mae_pct":0.0,"sum_mfe_pct":0.0})
        if outcome["complete"]:
            total["complete"] += 1
            total["positive"] += int(outcome["return_pct"] > 0)
            total["sum_return_pct"] += outcome["return_pct"]
            if outcome["mae_pct"] is not None and outcome["mfe_pct"] is not None:
                total["excursion_count"] += 1
                total["sum_mae_pct"] += outcome["mae_pct"]
                total["sum_mfe_pct"] += outcome["mfe_pct"]
        else:
            total["censored"] += 1
    # Store per-date DELTAS, then take a cumulative sum when presenting. This
    # carries a symbol's last mark across dates when another symbol trades.
    for name, days in result.get("exposure", {}).items():
        curve = summary["exposure"].setdefault(name, {})
        previous = (0.0, 0.0, 0.0)
        for day, point in sorted(days.items()):
            delta = curve.setdefault(day, [0.0, 0.0, 0.0])
            for j, value in enumerate(point):
                delta[j] += value - previous[j]
            previous = point
    for name, days in result["equity"].items():
        curve = summary["equity"].setdefault(name, {})
        previous = 0.0
        for day, pnl in sorted(days.items()):
            curve[day] = curve.get(day, 0.0) + (pnl - previous)
            previous = pnl


def _block_interval(points: list[dict], market: str) -> dict:
    """Resample whole blocks of aggregate daily P&L. Preserve concurrent holdings."""
    by_date = {date.fromisoformat(p["date"]):p["pnl"] for p in points}
    changes = []
    prior = 0.0
    if by_date:
        day, end = min(by_date), max(by_date)
        while day <= end:
            if is_session(market, day):
                current = by_date.get(day, prior)
                changes.append(current - prior)
                prior = current
            day += timedelta(days=1)
    size = 20
    count = len(changes) // size
    result = {"block_sessions":size, "complete_blocks":count, "unused_tail":0}
    if count >= 4:
        # Circular blocks give every session equal weight, including the tail.
        n = len(changes)
        prefix = np.cumsum([0.0, *changes, *changes[:size-1]])
        rng = np.random.default_rng(414)
        starts = rng.integers(n, size=(1000, count))
        totals = (prefix[starts + size] - prefix[starts]).sum(axis=1)
        if tail := n % size:
            start = rng.integers(n, size=1000)
            totals += prefix[start + tail] - prefix[start]
        draws = totals / n
        result["mean_daily_pnl_95"] = np.quantile(draws,[.025,.975]).tolist()
    return result


def _present(summary: dict, request: BatchRequest, *, final: bool = False) -> dict:
    import copy

    view = copy.deepcopy({k: v for k, v in summary.items() if not k.startswith("_")})
    view["currency"] = get_market(request.market).currency
    exposure = view.pop("exposure", {})
    for name, values in view["variants"].items():
        if values.get("outcomes"):
            for outcomes in values.get("outcomes",{}).values():
                count = outcomes["complete"]
                outcomes["mean_return_pct"] = outcomes["sum_return_pct"]/count if count else None
                outcomes["positive_fraction"] = outcomes["positive"]/count if count else None
                measured = outcomes["excursion_count"]
                for key in ("mae_pct","mfe_pct"):
                    outcomes["mean_"+key] = outcomes["sum_"+key]/measured if measured else None
        if values["kind"] != "trades":
            continue
        if values["gross_loss"]:
            values["profit_factor_status"] = "finite"
        elif values["wins"]:
            values["profit_factor_status"] = "profits without losses"
        else:
            values["profit_factor_status"] = "all scratches" if values["trade_count"] else "no closed trades"
        if final and values["trade_count"]:
            series = np.asarray(summary["_samples"][name])
            quantiles = np.quantile(series, [.05, .5, .95]).tolist()
            by_symbol = summary["_contributors"][name]
            best = sorted(by_symbol, key=by_symbol.get, reverse=True)[:3]
            worst = min(by_symbol, key=by_symbol.get)
            values.update(p05_pnl=quantiles[0], median_pnl=quantiles[1], p95_pnl=quantiles[2],
                          best_symbols={s: by_symbol[s] for s in best}, worst_symbol={worst: by_symbol[worst]},
                          realized_without_best_three=values["realized_pnl"] - sum(by_symbol[s] for s in best))
        finite = values["account_model"] == "finite-cash"
        base = request.initial_capital if finite else 0.0
        pnl = peak_pnl = max_dd = max_dollars = 0.0
        gross = net = basis = peak_basis = 0.0
        points = []
        for day, delta in sorted(view["equity"].get(name, {}).items()):
            pnl += delta
            change = exposure.get(name, {}).get(day, (0, 0, 0))
            gross += change[0]
            net += change[1]
            basis += change[2]
            peak_basis = max(peak_basis, basis)
            equity = base + pnl
            peak_pnl = max(peak_pnl, pnl)
            drawdown = peak_pnl - pnl
            if finite:
                max_dd = max(max_dd, 100 * drawdown / (base + peak_pnl))
            max_dollars = max(max_dollars, drawdown)
            points.append({"date": day, "equity": equity if finite else None, "pnl": pnl,
                           "drawdown": drawdown, "gross_exposure": gross, "net_exposure": net})
        view["equity"][name] = points
        if final:
            values["uncertainty"] = _block_interval(points, request.market)
        values.update(gross_pnl=values["realized_pnl"]+values["unrealized_pnl"]+values["fees"]+values["borrow_fees"]+values["execution_shortfall"],
                      net_pnl=values["realized_pnl"] + values["unrealized_pnl"],
                      win_rate=values["wins"] / values["trade_count"] if values["trade_count"] else None,
                      profit_factor=values["gross_profit"] / values["gross_loss"] if values["gross_loss"] else None,
                      expectancy=values["realized_pnl"] / values["trade_count"] if values["trade_count"] else None,
                      average_r=values["r_total"] / values["r_count"] if values["r_count"] else None,
                      max_drawdown_pct=max_dd if finite else None, max_drawdown_cash=max_dollars,
                      peak_committed_basis=peak_basis, gross_exposure=gross, net_exposure=net)
    if "_control" in summary:
        controls = _present(summary["_control"], request, final=final)
        for name, control in controls["variants"].items():
            main = view["variants"][name]
            main["benchmark"] = {k:control.get(k) for k in ("trade_count","net_pnl","gross_pnl",
                "max_drawdown_cash","gross_exposure","peak_committed_basis","fees","borrow_fees","execution_shortfall")}
            main["benchmark"]["name"] = "Buy and hold SPY" if main["account_model"] == "finite-cash" else "Same triggers delayed five sessions"
            main["benchmark"]["filled"] = control["funnel"]["filled"]
            main["benchmark"]["net_difference"] = main["net_pnl"] - control["net_pnl"] if control["funnel"]["filled"] else None
    if "_holdout" in summary:
        view["holdout"] = _present(summary["_holdout"], request, final=final)
    return view


_service = None
_service_lock = threading.Lock()


def _execute_batch(root: str, batch_id: str, workers: int, total_threads: int) -> None:
    """Run one batch in its own process so replay never shares the API server's GIL."""
    ExperimentService(ExperimentStore(Path(root)), workers=workers,
                      total_threads=total_threads).execute(batch_id)


def get_service() -> ExperimentService:
    global _service
    with _service_lock:
        if _service is None:
            from config import settings

            directory = Path(settings.experiments_store_dir)
            if not directory.is_absolute():
                directory = Path(__file__).resolve().parents[2] / directory
            total_threads = _available_threads()
            _service = ExperimentService(ExperimentStore(directory), total_threads=total_threads,
                                         workers=_ordinary_worker_budget(total_threads, 0), writeups=WriteupStore())
        return _service
