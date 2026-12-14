"""Submit, prepare and publish one experiment from ordered video and Pine sources."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
import re
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time
from typing import Mapping

from pydantic import ValidationError

from ai.providers.experiment_generation import ExperimentGenerator, GeneratedExperiment
from core.experiments import rules
from core.experiments.evidence import (EvidenceError, build_manifest, experiment_evidence_digest,
                                       media_entry, member_summary, verify_manifest, write_manifest)
from core.experiments.findings import findings_hash, material_finding_ids, merge_findings
from core.experiments.observations import (ObservationError, normalize_analyzer, normalize_pine,
                                           validate_generated_observations)
from core.experiments.source_store import SourceStore
from core.experiments.source_urls import (MAX_BATCHES, SourceSubmissionError, parse_source_submission,
                                          split_batch_text)
from core.experiments.store import Conflict, ExperimentStore
from utils.logger import log

ROOT = Path(__file__).resolve().parents[2]
FILES = {".mp4", ".mkv", ".webm", ".jpg", ".png", ".json", ".txt", ".md", ".log", ".description", ".pine"}
ANALYZER_SETUP = "Install Command Code and video-analyzer with its .venv (EXPERIMENTS_VIDEO_ANALYZER_DIR)"
STAGES = {"downloading", "verifying", "sampling-frames", "transcribing", "evidence-ready"}
PINE_STAGES = {"resolving-publication", "verifying-source", "pine-ready"}
# An identity is only reused when its evidence exists or its folder is still working.
REUSABLE_ITEM_STATES = {"ready", "published"}
ACTIVE_IMPORT_STATES = {"queued", "preparing", "generating"}
REUSABLE_IMPORT_STATES = ACTIVE_IMPORT_STATES | {"awaiting_partial_decision", "completed"}
PRIVATE_PARTS = {".video-analysis-cache", ".attempts", ".tmp"}


class ImportCancelled(RuntimeError):
    pass


def save(path: Path, value: object) -> None:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text)
    temporary.replace(path)


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def materialize(directory: Path, entry: dict, ledger: dict | None = None) -> None:
    """Write the selected document pair and manifests from committed bytes only."""
    save(directory / "writeup.md", entry["writeup"])
    save(directory / "33ai-integration.md", entry["plan"])
    save(directory / "source.json", entry)
    if ledger is not None:
        save(directory / "findings.json", ledger)
    if entry.get("rule_spec"):
        save(directory / "rules.json", entry["rule_spec"])


def evidence_digest(directory: Path, evidence: dict) -> str:
    for sample in evidence["frames"]:
        for key in ("file", "review_file"):
            path = (directory / sample[key]).resolve()
            if not path.is_relative_to(directory.resolve()) or not path.is_file():
                raise ValueError("Invalid source frame path")
        if not 0 <= sample["seconds"] < evidence["duration"]:
            raise ValueError("Invalid source frame timestamp")
    video = (directory / evidence["media"]["file"]).resolve()
    if not video.is_relative_to(directory.resolve()) or not video.is_file():
        raise ValueError("Invalid source video path")
    if video.stat().st_size != evidence["media"]["bytes"] or digest(video) != evidence["media"]["sha256"]:
        raise ValueError("Prepared video integrity check failed")
    hashes = {sample["review_file"]:digest(directory / sample["review_file"]) for sample in evidence["frames"]}
    return hashlib.sha256(json.dumps({"evidence":evidence, "review_images":hashes},
                                     sort_keys=True, allow_nan=False).encode()).hexdigest()


def member_dir(root: Path, layout: str, member_id: str) -> Path:
    return root if layout == "flat" else root / "evidence" / member_id


def unsampled_moments(requests: object, evidence: dict, *, tolerance: float = 0.5) -> list[float]:
    """Moments the analyzer asked for that no sampled frame already covers."""
    sampled = []
    for sample in evidence.get("frames") or ():
        try:
            sampled.append(float(sample.get("seconds")))
        except (TypeError, ValueError):
            continue
    fresh: list[float] = []
    for value in requests or ():
        try:
            moment = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(moment) or moment < 0:
            continue
        if any(abs(moment - taken) <= tolerance for taken in sampled):
            continue
        fresh.append(round(moment, 2))
    return list(dict.fromkeys(fresh))[:12]


def _video_files(directory: Path, evidence: dict) -> list[Path]:
    files = [directory / evidence["media"]["file"], directory / "video.description",
             directory / "transcript.json", directory / "transcript.txt",
             directory / "frames/index.json", directory / "frames/contact-sheet.jpg",
             directory / "video-analysis.md", directory / "findings.json",
             directory / "evidence.json"]
    for sample in evidence.get("frames", ()):
        for key in ("file", "review_file"):
            if sample.get(key):
                files.append(directory / sample[key])
    unique: list[Path] = []
    seen: set[str] = set()
    for path in files:
        if path.is_file() and path.resolve().as_posix() not in seen:
            seen.add(path.resolve().as_posix())
            unique.append(path)
    return unique


def _pine_files(directory: Path) -> list[Path]:
    return [path for path in (directory / "metadata.json", directory / "source.pine",
                              directory / "findings.json") if path.is_file()]


def _observation_list(generated: GeneratedExperiment, kind: str, member_id: str) -> list[dict]:
    observations = []
    for raw in getattr(generated, "observations", ()) or ():
        observation = dict(raw)
        citation = dict(observation.get("citation") or {})
        citation.setdefault("artifact", "video-analysis.md" if kind == "video" else "source.pine")
        citation.setdefault("member_id", member_id)
        observation["citation"] = citation
        observations.append(observation)
    return observations


def _gaps(generated: GeneratedExperiment, extra: list[str] | None = None) -> list[str]:
    gaps = [*generated.missing_rules, *generated.unsupported_requirements, *generated.contradictions]
    gaps.extend(extra or ())
    return list(dict.fromkeys(gap for gap in gaps if gap))


def _member_ledger(member_dir_path: Path, observations: list[dict], *,
                   analyzer: dict | None = None, member: dict | None = None) -> list[str]:
    body = {"schema": 1, "observations": observations}
    if analyzer:
        body["analyzer_observations"] = analyzer.get("observations") or []
        body["chapters"] = analyzer.get("chapters") or []
        body["warnings"] = analyzer.get("warnings") or []
    (member_dir_path / "findings.json").write_bytes(
        json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n")
    if not analyzer or member is None:
        return []
    typed, gaps = normalize_analyzer(member, member_dir_path)
    body["analyzer_observations"] = typed
    body["gaps"] = gaps
    (member_dir_path / "findings.json").write_bytes(
        json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n")
    return gaps


def build_source(identity: str, directory: Path, evidence: dict,
                 generated: GeneratedExperiment, provenance: dict, *, draft: str,
                 write: bool = True) -> dict:
    """A complete document is distinct from a runnable, compiler-valid strategy."""
    blockers = [*generated.missing_rules, *generated.unsupported_requirements, *generated.contradictions]
    if not generated.is_trading:
        blockers.append("This source does not supply a trading experiment")
    if generated.source_timeframe != "daily":
        blockers.append("The source does not establish a supported daily-equity timeframe")
    if not generated.source_complete:
        blockers.append("The generated interpretation identifies an incomplete source specification")
    if generated.frame_requests:
        blockers.append("Further visual evidence is needed to resolve the requested source moments")
    spec = None
    if generated.rule_spec is not None:
        try:
            spec = rules.RuleSpecification.model_validate(generated.rule_spec).model_dump()
        except ValidationError:
            blockers.append("Generated rules failed the supported daily-rule contract; inspect generation-response.json")
    else:
        blockers.append("No complete supported entry/exit rule specification was generated")
    if blockers:
        spec = None
    blockers = list(dict.fromkeys(blockers))
    source_evidence_hash = evidence_digest(directory, evidence)
    footer = (f"\n\n## Saved evidence and generation\n\n"
              f"Source: [{evidence['url']}]({evidence['url']}). "
              f"Verified duration: {evidence['duration']:.2f} seconds.\n\n"
              f"[Video]({evidence['media']['file']}) · [Caption](video.description) · "
              "[Transcript](transcript.txt) · [Frame samples](frames/contact-sheet.jpg) · "
              "[Video Analyzer draft](video-analysis.md) · [Evidence](evidence.json) · [Generation record](source.json)\n\n"
              "Drafted by Video Analyzer and checked against the complete saved caption, transcript and sampled original frames. "
              "Sampling does not establish inspection of every video frame. This is not an independent "
              "performance verification or a human-reviewed adapter.\n\n"
              f"Video SHA-256: `{evidence['media']['sha256']}`. "
              f"Evidence SHA-256: `{source_evidence_hash}`.\n")
    fence_length = max((len(run) for run in re.findall(r"`+", draft)), default=2) + 1
    fence = "`" * max(3, fence_length)
    newline = "" if draft.endswith("\n") else "\n"
    writeup = (f"# {generated.title.strip()}\n\n{generated.writeup.strip()}{footer}"
               f"\n## Raw Video Analyzer output\n\n{fence}markdown\n{draft}{newline}{fence}\n")
    plan = f"# Integration plan: {generated.title.strip()}\n\n{generated.plan.strip()}\n\n"
    plan += f"## Generated runtime scope\n\nSource writeup SHA-256: `{hashlib.sha256(writeup.encode()).hexdigest()}`.\n\n"
    if spec:
        plan += ("The following data-only daily rules are supported by the experiment replay engine. "
                 "Their independent fixed-notional execution is a declared research account, "
                 "not a verified implementation of every source/account claim.\n\n```json\n" +
                 json.dumps(spec, indent=2) + "\n```\n")
    else:
        plan += "Runnable replay is blocked for these recorded reasons:\n\n" + "\n".join(f"- {b}" for b in blockers) + "\n"
    entry = {"id":identity, "number":0, "origin":"url", "source_url":evidence["url"],
             "title":generated.title.strip(), "overview":generated.overview, "gaps":"\n\n".join(blockers),
             "source_path":f"sources/{identity}/writeup.md", "plan_path":f"sources/{identity}/33ai-integration.md",
             "writeup":writeup, "plan":plan, "writeup_sha256":hashlib.sha256(writeup.encode()).hexdigest(),
             "plan_sha256":hashlib.sha256(plan.encode()).hexdigest(), "rule_spec":spec,
             "evidence_sha256":source_evidence_hash, "generation":provenance,
             "generated_at":datetime.now(timezone.utc).isoformat()}
    implementation = rules.definition(spec) if spec else {
        "availability":"blocked", "kind":"blocked", "scope":"Generated source and integration plan",
        "blocker":"; ".join(blockers), "parameters":{}, "assumptions":[], "limitations":[],
        "adapter_version":rules.VERSION, "source_strategy_implemented":False}
    entry.update(implementation)
    if write:
        save(directory / "writeup.md", writeup)
        save(directory / "33ai-integration.md", plan)
        save(directory / "source.json", entry)
        if spec:
            save(directory / "rules.json", spec)
    return entry


def _render_findings(ledger: dict, members: list[dict]) -> str:
    by_id = {member["member_id"]: member for member in members}
    blocks = ["## Findings by rule or concept"]
    for finding in ledger["findings"]:
        blocks.append(f"\n### {finding['id']} — {finding['concept']}\n")
        blocks.append(f"- Value: `{json.dumps(finding['value'], ensure_ascii=False)}`")
        if finding.get("scope"):
            blocks.append(f"- Scope: `{json.dumps(finding['scope'], ensure_ascii=False, sort_keys=True)}`")
        blocks.append(f"- Status: {finding['status']}")
        for citation in finding["citations"]:
            member = by_id.get(citation["member_id"], {})
            where = citation.get("locator") or {}
            blocks.append(f"- Evidence: [{citation['member_id']}]({member.get('url') or citation.get('url')})"
                          f" · `{citation.get('artifact')}` · `{json.dumps(where, ensure_ascii=False)}`")
    if ledger["conflicts"]:
        blocks.append("\n## Conflicts\n")
        for conflict in ledger["conflicts"]:
            blocks.append(f"\n### {conflict['id']} — {conflict['concept']}\n")
            blocks.append(f"- {conflict['reason']}")
            for alternative in conflict["alternatives"]:
                cites = ", ".join(f"{c['member_id']} ({c['locator']})" for c in alternative["citations"])
                blocks.append(f"- Value `{json.dumps(alternative['value'], ensure_ascii=False)}` — {cites}")
    if ledger["gaps"]:
        blocks.append("\n## Gaps and open questions\n")
        for gap in ledger["gaps"]:
            blocks.append(f"- {gap['member_id']}: {gap['reason']}")
    blocks.append("\n## Evidence index\n")
    for member in sorted(members, key=lambda item: item.get("ordinal", 0)):
        blocks.append(f"- `{member['member_id']}` ({member['kind']}, {member.get('outcome')}): "
                      f"[{member.get('url')}]({member.get('url')}) · "
                      f"artifacts under `{member.get('artifact_dir')}`")
    return "\n".join(blocks) + "\n"


def build_source_multi(identity: str, directory: Path, members: list[dict], ledger: dict,
                       generated: GeneratedExperiment, provenance: dict, *, coverage: str,
                       write: bool = True) -> dict:
    blockers = [*generated.missing_rules, *generated.unsupported_requirements, *generated.contradictions]
    if not generated.is_trading:
        blockers.append("This source does not supply a trading experiment")
    if generated.source_timeframe != "daily":
        blockers.append("The source does not establish a supported daily-equity timeframe")
    if not generated.source_complete:
        blockers.append("The generated interpretation identifies an incomplete source specification")
    if ledger["conflicts"]:
        blockers.append("Sources report contradictory values; replay stays blocked until they are resolved")
    attempted = [member["member_id"] for member in members]
    contributing = [member["member_id"] for member in members if member.get("outcome") == "usable"]
    omitted = [member["member_id"] for member in members if member.get("outcome") != "usable"]
    if coverage != "full":
        blockers.append("Partial publication omitted unusable sources: " + ", ".join(omitted))
    spec = None
    if coverage == "full" and generated.rule_spec is not None and not blockers:
        try:
            spec = rules.RuleSpecification.model_validate(generated.rule_spec).model_dump()
        except ValidationError:
            blockers.append("Generated rules failed the supported daily-rule contract; inspect generation-response.json")
    elif generated.rule_spec is None:
        blockers.append("No complete supported entry/exit rule specification was generated")
    blockers = list(dict.fromkeys(blockers))
    evidence_sha = experiment_evidence_digest(members)
    finding_sha = findings_hash(ledger)
    title = generated.title.strip()
    foot = (f"\n\n## Sources attempted and contributing\n\n"
            f"Attempted: {', '.join(attempted)}. Contributing: {', '.join(contributing) or 'none'}.\n\n"
            f"Evidence SHA-256: `{evidence_sha}`. Findings SHA-256: `{finding_sha}`. "
            f"Coverage: **{coverage}**.\n")
    writeup = (f"# {title}\n\n{generated.writeup.strip()}\n\n"
               f"{_render_findings(ledger, members)}{foot}")
    plan = f"# Integration plan: {title}\n\n{generated.plan.strip()}\n\n"
    plan += (f"## Finding references\n\n"
             + "\n".join(f"- {fid}" for fid in material_finding_ids(ledger)) + "\n\n")
    plan += f"## Published runtime scope\n\nSource writeup SHA-256: `{hashlib.sha256(writeup.encode()).hexdigest()}`.\n\n"
    if spec:
        plan += ("The following data-only daily rules are supported by the experiment replay engine. "
                 "Their independent fixed-notional execution is a declared research account.\n\n```json\n"
                 + json.dumps(spec, indent=2) + "\n```\n")
    else:
        plan += ("Runnable replay is blocked for these recorded reasons:\n\n"
                 + "\n".join(f"- {b}" for b in blockers) + "\n")
    entry = {"id": identity, "number": 0, "origin": "url", "source_url": members[0]["url"],
             "title": title, "overview": generated.overview, "gaps": "\n\n".join(blockers),
             "source_path": f"sources/{identity}/writeup.md",
             "plan_path": f"sources/{identity}/33ai-integration.md",
             "writeup": writeup, "plan": plan,
             "writeup_sha256": hashlib.sha256(writeup.encode()).hexdigest(),
             "plan_sha256": hashlib.sha256(plan.encode()).hexdigest(),
             "rule_spec": spec, "coverage": coverage,
             "evidence_sha256": evidence_sha, "findings_sha256": finding_sha,
             "sources": [_published_member(member) for member in members],
             "generation": provenance, "generated_at": datetime.now(timezone.utc).isoformat()}
    implementation = rules.definition(spec) if spec else {
        "availability": "blocked", "kind": "blocked", "scope": "Generated source and integration plan",
        "blocker": "; ".join(blockers), "parameters": {}, "assumptions": [], "limitations": [],
        "adapter_version": rules.VERSION, "source_strategy_implemented": False}
    entry.update(implementation)
    if write:
        save(directory / "writeup.md", writeup)
        save(directory / "33ai-integration.md", plan)
        save(directory / "findings.json", ledger)
        save(directory / "source.json", entry)
        if spec:
            save(directory / "rules.json", spec)
    return entry


def _item_video_dir(root: Path, layout: str, item: dict) -> Path:
    return member_dir(root, layout, item["member_id"])


PUBLIC_MEMBER_METADATA = ("revision", "visibility", "language_version", "acquisition", "title", "author")


def _published_member(member: dict) -> dict:
    data = {key: member.get(key) for key in
            ("member_id", "ordinal", "kind", "url", "outcome", "identity", "manifest_sha256",
             "artifact_dir", "media", "locators")}
    metadata = member.get("metadata") or {}
    safe = {key: metadata[key] for key in PUBLIC_MEMBER_METADATA if metadata.get(key) is not None}
    if safe:
        data["metadata"] = safe
    return data


def _invalidate_manifest(member_dir_path: Path, manifest: dict | None) -> None:
    """Delete only corrupt or missing artifacts, keeping intact media for reuse."""
    root = member_dir_path.resolve()
    if manifest:
        for entry in manifest.get("artifacts", ()):
            path = (root / entry.get("path", "")).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest() == entry.get("sha256"):
                continue
            path.unlink()
    for name in ("manifest.json", "additional-frames.json"):
        (root / name).unlink(missing_ok=True)


MAX_SNAPSHOT_BYTES = 512 * 1024


class SourceImportService:
    def __init__(self, store: ExperimentStore, *, generator=None, preparer=None, script_preparer=None):
        self.jobs = SourceStore(store)
        self._generator = generator
        self._preparer = preparer
        self._script_preparer = script_preparer
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()
        self._media_probe = None

    def generator(self):
        return self._generator or ExperimentGenerator()

    @staticmethod
    def media_python() -> Path:
        from config import settings
        path = Path(settings.experiments_media_python)
        return path if path.is_absolute() else ROOT / path

    def capabilities(self) -> dict:
        python = self.media_python()
        if self._preparer is not None:
            media = True
        elif self._media_probe and self._media_probe[0] == str(python) and time.monotonic() - self._media_probe[1] < 30:
            media = self._media_probe[2]
        else:
            media = False
            if python.is_file():
                try:
                    result = subprocess.run([str(python), "-c", "import importlib.util; "
                         "assert all(importlib.util.find_spec(n) for n in ('yt_dlp','faster_whisper','imageio_ffmpeg','PIL','numpy','av'))"],
                         capture_output=True, timeout=5)
                    media = result.returncode == 0
                except (OSError, subprocess.TimeoutExpired):
                    pass
            self._media_probe = (str(python), time.monotonic(), media)
        generator = self.generator()
        ai = generator.available()
        analyzer = generator.analyzer_ready()
        reasons = []
        if not media:
            reasons.append("Install requirements-experiments.txt into .venv-experiments or configure EXPERIMENTS_MEDIA_PYTHON")
        if not ai:
            reasons.append(generator.unavailable_reason() + " for transcript and frame analysis")
        if not analyzer:
            reasons.append(ANALYZER_SETUP)
        return {"media_ready": media, "generation_ready": ai and analyzer,
                "writer_ready": ai, "pine_ready": ai,
                "video_ready": media and ai and analyzer,
                "ready": media and ai and analyzer,
                "message": "Ready to generate from public URLs" if not reasons else "; ".join(reasons),
                "supported_sites": ["Facebook", "YouTube", "Vimeo", "Instagram", "TikTok", "X",
                                    "TradingView scripts"]}

    def submit(self, payload, *, background: bool = True, reuse: bool = False) -> dict:
        body = dict(payload) if isinstance(payload, Mapping) else {"url": payload}
        reuse = bool(body.pop("reuse", reuse))
        return self._submit_specs(parse_source_submission(body), background=background, reuse=reuse)

    def submit_batches(self, payload, *, background: bool = True, reuse: bool = False) -> dict:
        """Create one folder per blank-line-separated group in a single paste."""
        body = dict(payload) if isinstance(payload, Mapping) else {"batches": payload}
        reuse = bool(body.pop("reuse", reuse))
        text = body.get("batches")
        groups = split_batch_text(str(text)) if isinstance(text, str) else []
        if not groups:
            raise ValueError("Enter at least one source link")
        if len(groups) > MAX_BATCHES:
            raise ValueError(f"A submission may contain at most {MAX_BATCHES} folders")
        # Validate every group before writing any row.
        parsed = [parse_source_submission({"urls": group}) for group in groups]
        jobs = [self._submit_specs(specs, background=background, reuse=reuse) for specs in parsed]
        return {"jobs": jobs, "reused": [item for job in jobs for item in job.get("reused", ())]}

    def _submit_specs(self, specs: list, *, background: bool = True, reuse: bool = False) -> dict:
        """Create one folder for the sources this store has not imported yet."""
        reused = self._reused(specs, reuse=reuse)
        fresh = [spec for spec in specs if spec.identity not in reused]
        if not fresh:
            detail = self.detail(max(reused.values(), key=lambda row: row["created"])["import_id"])
            detail["reused"] = self._reuse_report(reused)
            detail["reused_only"] = True
            return detail
        ordered = len(fresh) > 1 or any(spec.kind == "pine" for spec in fresh)
        if ordered:
            from config import settings
            if not settings.experiments_multi_source_enabled:
                raise ValueError("Ordered multi-source and TradingView imports are disabled by this deployment")
        layout = "flat" if len(fresh) == 1 and fresh[0].kind == "video" else "ordered"
        job = self.jobs.create_many(fresh, layout=layout)
        self._start(job["id"], background)
        detail = self.detail(job["id"])
        if reused:
            detail["reused"] = self._reuse_report(reused)
        return detail

    def _reused(self, specs: list, *, reuse: bool) -> dict[str, dict]:
        """Identities already holding evidence (opt-in) or already working on it (always)."""
        found = self.jobs.existing([spec.identity for spec in specs])
        kept = {}
        for identity, row in found.items():
            busy = (row["import_state"] in ACTIVE_IMPORT_STATES
                    and row["member_state"] in {"queued", "preparing", "generating"})
            if busy or (reuse and (row["member_state"] in REUSABLE_ITEM_STATES
                                   or row["import_state"] in REUSABLE_IMPORT_STATES)):
                kept[identity] = row
        return kept

    @staticmethod
    def _reuse_report(reused: dict[str, dict]) -> list[dict]:
        return [{"identity": identity, "import_id": row["import_id"], "member_id": row["member_id"],
                 "state": row["member_state"] or row["import_state"]}
                for identity, row in sorted(reused.items())]

    def retry(self, identity: str, *, background: bool = True) -> dict:
        self.jobs.retry(identity)
        self._start(identity, background)
        return self.detail(identity)

    def attach_snapshot(self, identity: str, member_id: str, snapshot: dict) -> dict:
        """Bind an operator-supplied authorized snapshot to one Pine member."""
        job = self.jobs.get(identity)
        item = next((entry for entry in job["sources"] if entry["member_id"] == member_id), None)
        if item is None:
            raise KeyError("Unknown source member")
        if item["kind"] != "pine":
            raise ValueError("Only a TradingView member accepts a Pine snapshot")
        pine = snapshot.get("pine")
        if isinstance(pine, (bytes, bytearray)):
            pine = bytes(pine).decode("utf-8", errors="strict")
        if pine is not None and not isinstance(pine, str):
            raise ValueError("Snapshot pine must be text")
        if pine is not None and len(pine.encode()) > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot Pine exceeds the 512 KiB attachment limit")
        publication = snapshot.get("publication_id")
        if publication is not None and not isinstance(publication, str):
            raise ValueError("Snapshot publication_id must be text")
        clean = {key: snapshot.get(key) for key in ("publication_id", "url_id", "revision", "title",
                                                   "author", "description", "visibility", "access",
                                                   "verification") if snapshot.get(key) is not None}
        clean["pine"] = pine or ""
        clean["acquisition"] = "snapshot"
        target = member_dir(self.jobs.root / identity, job["layout"], member_id)
        target.mkdir(parents=True, exist_ok=True)
        save(target / "snapshot.json", clean)
        return {"attached": True, "member_id": member_id, "publication_id": publication,
                "state": job["state"], "byte_length": len(clean["pine"].encode())}

    def publish_partial(self, identity: str, *, attempt: int, progress_revision: int,
                        background: bool = True) -> dict:
        job = self.jobs.get(identity)
        if job["state"] != "awaiting_partial_decision":
            raise Conflict("Only a parked experiment can publish available evidence")
        manifests = [member_summary(item) for item in job["sources"] if item["state"] == "ready"]
        omissions = [{key: item.get(key) for key in ("member_id", "kind", "state", "message", "error")}
                     for item in job["sources"] if item["state"] != "ready"]
        if not manifests:
            raise ValueError("No usable source evidence is available to publish")
        queued = self.jobs.accept_partial(identity, attempt=attempt, progress_revision=progress_revision,
                                          manifests=manifests, omissions=omissions)
        if queued is None:
            raise Conflict("This experiment changed while publishing; reload and try again")
        self._start(identity, background)
        return self.detail(identity)

    def _start(self, identity: str, background: bool) -> None:
        if background:
            thread = threading.Thread(target=self.execute, args=(identity,), daemon=True,
                                      name=f"experiment-source-{identity[-8:]}")
            with self._lock:
                self._threads[identity] = thread
            thread.start()
        else:
            self.execute(identity)

    def detail(self, identity: str) -> dict:
        job = self.jobs.get(identity)
        if job["state"] == "completed":
            try:
                self.ensure_exports(identity, job)
            except OSError:
                log.warning("Experiments | could not repair exports for {}", identity)
        directory = self.jobs.directory(identity)
        job["files"] = sorted(str(p.relative_to(directory)) for p in directory.rglob("*")
                              if p.is_file() and p.suffix in FILES and p.resolve().is_relative_to(directory.resolve())
                              and not (PRIVATE_PARTS & set(p.relative_to(directory).parts)))
        job["sources"] = [member_summary(item) for item in job["sources"]]
        job["source_count"] = len(job["sources"])
        job["ready_count"] = sum(item["state"] in {"ready", "published"} for item in job["sources"])
        progress_file = directory / "progress.json"
        if job["state"] == "preparing" and job["stage"] != "additional-frames" and progress_file.is_file():
            try:
                stage = json.loads(progress_file.read_text()).get("stage")
                if stage in STAGES | PINE_STAGES:
                    job["stage"] = stage
            except (OSError, ValueError):
                pass
        return job

    def artifact(self, identity: str, name: str) -> Path:
        directory = self.jobs.directory(identity).resolve()
        path = (directory / name).resolve()
        if (not path.is_relative_to(directory) or not path.is_file() or path.suffix not in FILES
                or PRIVATE_PARTS & set(path.relative_to(directory).parts) or path.is_symlink()):
            raise KeyError("Unknown experiment artifact")
        return path

    @contextmanager
    def _worker_slot(self, cancelled: threading.Event):
        """Hold one import slot so several folders can run without stampeding."""
        from config import settings
        slots = max(1, min(8, int(settings.experiments_import_slots)))
        self.jobs.root.mkdir(parents=True, exist_ok=True)
        handle = None
        while handle is None:
            for index in range(slots):
                candidate = (self.jobs.root / f"worker-{index}.lock").open("a")
                try:
                    fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    candidate.close()
                    continue
                handle = candidate
                break
            if handle is None and cancelled.wait(0.5):
                raise ImportCancelled()
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    def _prepare(self, directory: Path, url: str, cancelled: threading.Event, extra: list[float] | None = None) -> None:
        if self._preparer:
            self._preparer(directory, url, cancelled, extra)
            return
        python = self.media_python()
        if not python.is_file():
            raise ValueError("Media worker is unavailable. Install requirements-experiments.txt in .venv-experiments")
        command = [str(python), str(ROOT / "scripts/experiment_media.py"), "--directory", str(directory.resolve()),
                   "--url", url, "--model-root", str((self.jobs.root / "models").resolve())]
        if extra:
            command += ["--frames-at", *map(str, extra)]
        env = {"PATH":os.defpath, "LANG":"C.UTF-8", "PYTHONNOUSERSITE":"1",
               "HF_HOME":str((self.jobs.root / "models").resolve())}
        with (directory / "preparation.log").open("a") as output:
            process = subprocess.Popen(command, stdout=output, stderr=output, env=env, start_new_session=True)
            deadline = time.monotonic() + 3600
            try:
                while process.poll() is None:
                    if cancelled.wait(0.3):
                        raise ImportCancelled()
                    if time.monotonic() > deadline:
                        raise ValueError("Video preparation reached its one-hour time limit")
                if process.returncode:
                    raise ValueError("Video preparation failed. Inspect preparation.log; a public accessible copy may be needed")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()

    @staticmethod
    def _redraft_after_extra_frames() -> bool:
        from config import settings
        return bool(settings.experiments_extra_frame_redraft)

    def _extra_pass(self, directory: Path, url: str, cancelled: threading.Event,
                    requests: list[float]) -> bool:
        """Spend the one bounded follow-up allowance once per member directory."""
        marker = directory / "additional-frames.json"
        if marker.is_file():
            try:
                spent = json.loads(marker.read_text())
            except ValueError:
                spent = {}
            if spent.get("passes", 0) >= 1:
                return False
        requested = [float(value) for value in dict.fromkeys(requests)][:12]
        if not requested:
            return False
        marker.write_text(json.dumps({"requested": requested, "passes": 1}, indent=2) + "\n")
        self._prepare(directory, url, cancelled, requested)
        return True

    def _draft_writeup(self, identity: str, attempt: int, generator: ExperimentGenerator,
                       directory: Path, evidence: dict, evidence_hash: str,
                       cancelled: threading.Event, *, stage: str = "video-analyzer",
                       member_id: str | None = None) -> tuple[str, dict]:
        message = "Video Analyzer is drafting the writeup from narration, caption and frames"
        if member_id:
            self.jobs.item_update(identity, member_id, attempt=attempt, state="generating",
                                  stage=stage, message=message)
        if cancelled.is_set() or not self.jobs.update(
            identity, attempt=attempt, state="generating", stage=stage,
            message=message,
        ):
            raise ImportCancelled()
        analysis = generator.draft_writeup(directory, evidence, cancelled)
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        draft = analysis.pop("draft")
        save(directory / "video-analysis.md", draft)
        analysis.update(evidence_sha256=evidence_hash, draft_sha256=hashlib.sha256(draft.encode()).hexdigest())
        return draft, analysis

    def execute(self, identity: str) -> None:
        attempt = self.jobs.claim(identity)
        if attempt is None:
            return
        done, cancelled = threading.Event(), threading.Event()

        def beat():
            while not done.wait(10):
                try:
                    if not self.jobs.heartbeat(identity, attempt):
                        cancelled.set()
                        return
                except Exception:
                    cancelled.set()
                    log.exception("Experiments | source-generation heartbeat failed")
                    return

        heartbeat = threading.Thread(target=beat, daemon=True)
        heartbeat.start()
        directory = self.jobs.root / identity
        job: dict = {}
        try:
            directory.mkdir(parents=True, exist_ok=True)
            job = self.jobs.get(identity)
            with self._worker_slot(cancelled):
                if not self.jobs.heartbeat(identity, attempt):
                    raise ImportCancelled()
                if job.get("accepted_manifests"):
                    self._synthesize_accepted(identity, attempt, job, cancelled)
                elif job["layout"] == "flat" and len(job["sources"]) == 1 and job["sources"][0]["kind"] == "video":
                    self._execute_single(identity, attempt, job, job["sources"][0], cancelled)
                else:
                    self._execute_ordered(identity, attempt, job, cancelled)
        except ImportCancelled:
            pass
        except Exception as exc:
            # Only the flat single-video job owns s01 as its unit of work. An ordered
            # folder that fails here failed in synthesis, which belongs to no member,
            # so its members keep their ready state: a retry then re-synthesizes from
            # the committed evidence instead of re-downloading and re-analyzing it.
            sources = job.get("sources") or ()
            owns_s01 = (not job.get("accepted_manifests") and job.get("layout") == "flat"
                        and len(sources) == 1 and sources[0].get("kind") == "video")
            if owns_s01:
                self.jobs.item_update(identity, "s01", attempt=attempt, state="failed", stage="failed",
                                      message="Generation failed; saved evidence is retained",
                                      error=type(exc).__name__)
            message = str(exc) if type(exc) in (ValueError, ObservationError) else f"Source generation failed ({type(exc).__name__}); saved evidence can be retried"
            if getattr(exc, "status_code", None) in {401, 403}:
                message = "AI provider authentication failed. Update the selected provider's key in Settings, then Retry"
            elif getattr(exc, "status_code", None) in {402, 429}:
                message = "AI provider billing or rate limit prevented generation. Check the selected provider account, then Retry"
            self.jobs.update(identity, attempt=attempt, state="blocked" if type(exc) in (ValueError, ObservationError) else "failed",
                             stage="failed", message=message, error=message)
            log.warning("Experiments | URL generation stopped: {}", type(exc).__name__)
        finally:
            done.set()
            heartbeat.join(timeout=1)
            with self._lock:
                if self._threads.get(identity) is threading.current_thread():
                    self._threads.pop(identity, None)

    def _execute_single(self, identity: str, attempt: int, job: dict, item: dict,
                        cancelled: threading.Event) -> None:
        """Legacy-compatible one-video path; ordered manifests are recorded beside it."""
        generator = self.generator()
        if not generator.available():
            raise ValueError(generator.unavailable_reason())
        if not generator.analyzer_ready():
            raise ValueError(ANALYZER_SETUP)
        directory = self.jobs.root / identity
        self.jobs.update(identity, attempt=attempt, state="preparing", stage="downloading",
                         message="Preparing video, transcript and original frames")
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="preparing",
                              stage="downloading", message="Preparing video, transcript and original frames")
        self._prepare(directory, item["fetch_url"] or item["submitted_url"], cancelled)
        evidence = json.loads((directory / "evidence.json").read_text())
        evidence_hash = evidence_digest(directory, evidence)
        draft, analysis = self._draft_writeup(identity, attempt, generator, directory, evidence,
                                              evidence_hash, cancelled, member_id=item["member_id"])
        self.jobs.update(identity, attempt=attempt, state="generating", stage="analyzing",
                         message="Checking the draft against the video and writing the integration plan")
        generated, provenance = generator.generate(directory, evidence, draft=draft, cancelled=cancelled)
        if not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        passes = [provenance]
        save(directory / "generation-first-pass.json", {"content": generated.model_dump(), "provenance": provenance})
        if generated.frame_requests:
            requested = unsampled_moments(generated.frame_requests, evidence)
        else:
            requested = []
        if requested:
            self.jobs.update(identity, attempt=attempt, state="preparing", stage="additional-frames",
                             message="Inspecting additional source moments to resolve settings")
            if not self._extra_pass(directory, item["fetch_url"] or item["submitted_url"], cancelled,
                                    requested):
                if cancelled.wait(0) or not self.jobs.heartbeat(identity, attempt):
                    raise ImportCancelled()
            evidence = json.loads((directory / "evidence.json").read_text())
            updated_hash = evidence_digest(directory, evidence)
            # The writer receives every frame; only redo the analyzer when explicitly enabled.
            if updated_hash != evidence_hash and self._redraft_after_extra_frames():
                draft, analysis = self._draft_writeup(identity, attempt, generator, directory, evidence,
                                                      updated_hash, cancelled, stage="analyzing",
                                                      member_id=item["member_id"])
            if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
                raise ImportCancelled()
            self.jobs.update(identity, attempt=attempt, state="generating", stage="analyzing",
                             message="Checking additional frames and finalizing rules")
            generated, provenance = generator.generate(directory, evidence, draft=draft, cancelled=cancelled)
            passes.append(provenance)
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        observations = _observation_list(generated, "video", item["member_id"])
        analyzer_gaps = _member_ledger(directory, observations, analyzer=analysis,
                                       member={"member_id": item["member_id"],
                                               "url": item["canonical_url"]})
        manifest = build_manifest(member_id=item["member_id"], kind="video", identity=item["identity"],
                                  canonical_url=item["canonical_url"], member_dir=directory,
                                  files=_video_files(directory, evidence), outcome="ready",
                                  provenance={"analyzer": analysis, "passes": passes})
        name, sha = write_manifest(directory, manifest)
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="ready", stage="evidence-ready",
                              message="Source evidence written", manifest_name=name, manifest_sha256=sha)
        source = build_source(identity, directory, evidence, generated,
                              {**provenance, "passes": passes, "video_analyzer": analysis}, draft=draft,
                              write=False)
        source["sources"] = [member_summary({**item, "state": "published", "manifest_sha256": sha,
                                             "manifest_name": name, "media": media_entry(manifest)})]
        source["coverage"] = "full"
        if self.jobs.finish(identity, source, attempt=attempt, coverage="full"):
            materialize(directory, source)

    def _process_video_member(self, identity: str, attempt: int, job: dict, item: dict,
                              generator, cancelled: threading.Event) -> dict:
        directory = self.jobs.root / identity
        target = _item_video_dir(directory, job["layout"], item)
        target.mkdir(parents=True, exist_ok=True)
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="preparing",
                              stage="downloading", message="Preparing video, transcript and original frames")
        self._prepare(target, item["fetch_url"] or item["submitted_url"], cancelled)
        evidence = json.loads((target / "evidence.json").read_text())
        evidence_hash = evidence_digest(target, evidence)
        draft, analysis = self._draft_writeup(identity, attempt, generator, target, evidence,
                                              evidence_hash, cancelled, member_id=item["member_id"])
        generated, provenance = generator.generate(target, evidence, draft=draft, cancelled=cancelled)
        if generated.frame_requests:
            requested = unsampled_moments(generated.frame_requests, evidence)
            if requested:
                self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="preparing",
                                      stage="additional-frames", message="Inspecting additional source moments")
                if self._extra_pass(target, item["fetch_url"] or item["submitted_url"], cancelled, requested):
                    evidence = json.loads((target / "evidence.json").read_text())
                    evidence_hash = evidence_digest(target, evidence)
                    # Re-running the analyzer over the whole video costs ~20 minutes; the
                    # writer already receives every frame, so only redo the draft when asked.
                    if self._redraft_after_extra_frames():
                        draft, analysis = self._draft_writeup(identity, attempt, generator, target, evidence,
                                                              evidence_hash, cancelled, stage="analyzing",
                                                              member_id=item["member_id"])
                    generated, provenance = generator.generate(target, evidence, draft=draft,
                                                                cancelled=cancelled)
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        observations = _observation_list(generated, "video", item["member_id"])
        for observation in observations:
            observation.setdefault("citation", {})["artifact"] = "video-analysis.md"
        analyzer_gaps = _member_ledger(target, observations, analyzer=analysis,
                                       member={"member_id": item["member_id"],
                                               "url": item["canonical_url"]})
        manifest = build_manifest(member_id=item["member_id"], kind="video", identity=item["identity"],
                                  canonical_url=item["canonical_url"], member_dir=target,
                                  files=_video_files(target, evidence), outcome="ready",
                                  provenance={"analyzer": analysis, "generation": provenance})
        name, sha = write_manifest(target, manifest)
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="ready",
                              stage="evidence-ready", message="Source evidence written",
                              manifest_name=name, manifest_sha256=sha,
                              metadata={"analysis": analysis, "generation": provenance})
        return {"member_id": item["member_id"], "ordinal": item["ordinal"], "kind": "video",
                "identity": item["identity"], "url": item["canonical_url"],
                "outcome": "usable", "manifest_name": name, "manifest_sha256": sha,
                "artifact_dir": str(target.relative_to(directory)) if target != directory else ".",
                "media": media_entry(manifest), "locators": item.get("locators") or {},
                "observations": observations, "gaps": _gaps(generated, [*analysis.get("warnings", ()), *analyzer_gaps]),
                "generated": generated, "provenance": provenance}

    def _process_pine_member(self, identity: str, attempt: int, job: dict, item: dict,
                             cancelled: threading.Event) -> dict:
        directory = self.jobs.root / identity
        target = member_dir(directory, job["layout"], item["member_id"])
        target.mkdir(parents=True, exist_ok=True)
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="preparing",
                              stage="resolving-publication", message="Resolving the TradingView publication")
        if self._script_preparer is not None:
            result = self._script_preparer(target, item)
        else:
            from scripts.experiment_tradingview import prepare_script
            result = prepare_script(target, item)
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        if result["state"] == "failed":
            raise ValueError(result.get("error") or result.get("message") or "TradingView source failed")
        outcome = "usable" if result["state"] == "ready" else "limited"
        observations = result.get("observations") or []
        gaps = list(result.get("gaps") or ())
        if result["state"] == "ready":
            typed, pine_gaps = normalize_pine({"member_id": item["member_id"],
                                               "url": item["canonical_url"]}, target)
            if typed:
                findings = json.loads((target / "findings.json").read_text())
                findings["observations"] = typed
                findings["gaps"] = pine_gaps
                (target / "findings.json").write_bytes(
                    json.dumps(findings, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n")
                observations = typed
            gaps.extend(pine_gaps)
        files = _pine_files(target)
        manifest = build_manifest(member_id=item["member_id"], kind="pine", identity=item["identity"],
                                  canonical_url=item["canonical_url"], member_dir=target, files=files,
                                  outcome=outcome, provenance={"metadata": result.get("metadata")})
        name, sha = write_manifest(target, manifest)
        self.jobs.item_update(identity, item["member_id"], attempt=attempt, state=result["state"],
                              stage=result["stage"], message=result["message"], error=result.get("error"),
                              retry_reason=result.get("retry_reason"), manifest_name=name,
                              manifest_sha256=sha, metadata=result.get("metadata"))
        return {"member_id": item["member_id"], "ordinal": item["ordinal"], "kind": "pine",
                "identity": item["identity"], "url": item["canonical_url"], "outcome": outcome,
                "manifest_name": name, "manifest_sha256": sha,
                "artifact_dir": str(target.relative_to(directory)),
                "media": None, "locators": item.get("locators") or {},
                "observations": observations, "gaps": list(dict.fromkeys(gaps)),
                "metadata": result.get("metadata")}

    def _member_concurrency(self, count: int) -> int:
        from config import settings
        return max(1, min(count, int(settings.experiments_import_concurrency)))

    def _execute_ordered(self, identity: str, attempt: int, job: dict, cancelled: threading.Event) -> None:
        generator = self.generator()
        if not generator.available():
            raise ValueError(generator.unavailable_reason())
        directory = self.jobs.root / identity
        has_video = any(item["kind"] == "video" for item in job["sources"])
        if has_video and not generator.analyzer_ready():
            raise ValueError(ANALYZER_SETUP)
        self.jobs.update(identity, attempt=attempt, state="preparing", stage="preparing",
                         message=f"Preparing {len(job['sources'])} source{'s' if len(job['sources']) != 1 else ''}")
        sources = job["sources"]
        members: list[dict] = []
        workers = self._member_concurrency(len(sources))
        if workers == 1:
            for item in sources:
                members.append(self._member(identity, attempt, job, item, generator, cancelled))
        else:
            # Each source is mostly waiting on the analyzer and writer subprocesses.
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="exp-source") as pool:
                futures = [pool.submit(self._member, identity, attempt, job, item, generator, cancelled)
                           for item in sources]
                for future in futures:
                    members.append(future.result())
        members.sort(key=lambda member: member["ordinal"])
        usable = [member for member in members if member["outcome"] == "usable"]
        if len(usable) == len(members):
            self._synthesize(identity, attempt, job, members, cancelled, coverage="full")
            return
        omissions = [member["member_id"] for member in members if member["outcome"] != "usable"]
        if usable:
            summary = (f"{len(usable)} of {len(members)} sources ready · "
                       f"omitted: {', '.join(omissions)}. Retry incomplete sources or publish available evidence.")
            self.jobs.park(identity, attempt=attempt, message=summary)
            return
        message = "No source produced usable primary evidence. Retry to recover a failed source."
        self.jobs.update(identity, attempt=attempt, state="blocked", stage="blocked", message=message, error=message)

    def _member(self, identity: str, attempt: int, job: dict, item: dict, generator,
                cancelled: threading.Event) -> dict:
        """Prepare or rebuild one source member; failures are recorded, not raised."""
        directory = self.jobs.root / identity
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        try:
            if item["state"] == "ready" and item.get("manifest_name"):
                directory_for_member = member_dir(directory, job["layout"], item["member_id"])
                manifest = None
                try:
                    manifest = json.loads((directory_for_member / item["manifest_name"]).read_text())
                    verify_manifest(directory_for_member, manifest)
                    findings = json.loads((directory_for_member / "findings.json").read_text())
                    return {"member_id": item["member_id"], "ordinal": item["ordinal"],
                            "kind": item["kind"], "identity": item["identity"],
                            "url": item["canonical_url"], "outcome": "usable",
                            "manifest_name": item["manifest_name"],
                            "manifest_sha256": item["manifest_sha256"],
                            "artifact_dir": str(directory_for_member.relative_to(directory)),
                            "media": media_entry(manifest), "locators": item.get("locators") or {},
                            "metadata": item.get("metadata"),
                            "observations": findings.get("observations") or [],
                            "gaps": manifest.get("provenance", {}).get("gaps") or []}
                except (EvidenceError, OSError, ValueError):
                    log.warning("Experiments | rebuilding corrupt derived evidence for {}::{}",
                                identity, item["member_id"])
                    _invalidate_manifest(directory_for_member, manifest)
                    self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="queued",
                                          stage="queued",
                                          message="Rebuilding corrupt or missing derived evidence")
            if item["kind"] == "video":
                return self._process_video_member(identity, attempt, job, item, generator, cancelled)
            return self._process_pine_member(identity, attempt, job, item, cancelled)
        except ImportCancelled:
            raise
        except Exception as exc:
            reason = str(exc) if type(exc) is ValueError else f"Source preparation failed ({type(exc).__name__})"
            log.warning("Experiments | source {} failed: {}", item["member_id"], type(exc).__name__)
            self.jobs.item_update(identity, item["member_id"], attempt=attempt, state="failed",
                                  stage="failed", message=reason, error=reason,
                                  retry_reason="Retry to redo this source")
            return {"member_id": item["member_id"], "ordinal": item["ordinal"],
                    "kind": item["kind"], "identity": item["identity"],
                    "url": item["canonical_url"], "outcome": "failed",
                    "artifact_dir": str(member_dir(directory, job["layout"],
                                                   item["member_id"]).relative_to(directory)),
                    "observations": [], "gaps": [reason], "manifest_sha256": None}

    def _synthesize(self, identity: str, attempt: int, job: dict, members: list[dict],
                    cancelled: threading.Event, *, coverage: str) -> None:
        directory = self.jobs.root / identity
        generator = self.generator()
        self.jobs.update(identity, attempt=attempt, state="generating", stage="synthesizing",
                         message="Merging findings and writing the experiment documents")
        usable_members = [member for member in members if member["outcome"] == "usable"]
        ledger = merge_findings([{**member, "outcome": member["outcome"]} for member in members])
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        if hasattr(generator, "generate_multi"):
            generated, provenance = generator.generate_multi(directory, usable_members, ledger=ledger,
                                                             cancelled=cancelled)
        else:
            evidence = {"url": usable_members[0]["url"] if usable_members else "",
                        "title": "Multi-source experiment", "duration": 0.0,
                        "media": {"file": "", "bytes": 0, "sha256": ""},
                        "description": "", "transcript": {"segments": []}, "frames": []}
            draft = "\n\n".join(f"## {member['member_id']}\n" for member in usable_members)
            generated, provenance = generator.generate(directory, evidence, draft=draft, cancelled=cancelled)
        if cancelled.is_set() or not self.jobs.heartbeat(identity, attempt):
            raise ImportCancelled()
        writer_observations = validate_generated_observations(
            getattr(generated, "observations", ()) or [], usable_members, directory)
        if writer_observations:
            ledger["writer_observations"] = writer_observations
        source = build_source_multi(identity, directory, members, ledger, generated, provenance,
                                    coverage=coverage, write=False)
        # The database insert is the publication boundary; only a winning attempt
        # materializes the root exports from the committed bytes.
        if self.jobs.finish(identity, source, attempt=attempt, coverage=coverage):
            materialize(directory, source, ledger)

    def ensure_exports(self, identity: str, job: dict | None = None) -> None:
        """Repair missing or drifted root exports from the committed payload."""
        job = job or self.jobs.get(identity)
        if job["state"] != "completed":
            return
        entry = self.jobs.generated(identity)
        if entry is None:
            return
        directory = self.jobs.root / identity
        current = {}
        for name in ("writeup.md", "33ai-integration.md"):
            path = directory / name
            current[name] = path.read_bytes() if path.is_file() else None
        if (current["writeup.md"] != entry["writeup"].encode()
                or current["33ai-integration.md"] != entry["plan"].encode()):
            ledger = None
            findings = directory / "findings.json"
            if not findings.is_file():
                members = []
                for item in job["sources"]:
                    target = member_dir(directory, job["layout"], item["member_id"])
                    path = target / "findings.json"
                    if not path.is_file():
                        continue
                    try:
                        observations = json.loads(path.read_text()).get("observations") or []
                    except ValueError:
                        observations = []
                    members.append({"member_id": item["member_id"], "ordinal": item["ordinal"],
                                    "kind": item["kind"], "identity": item["identity"],
                                    "url": item["canonical_url"],
                                    "outcome": "usable" if item["state"] in {"ready", "published"} else "omitted",
                                    "observations": observations, "gaps": []})
                ledger = merge_findings(members)
            materialize(directory, entry, ledger)

    def _synthesize_accepted(self, identity: str, attempt: int, job: dict,
                             cancelled: threading.Event) -> None:
        """Synthesis-only attempt pinned to the accepted manifests and omissions."""
        directory = self.jobs.root / identity
        accepted = json.loads(job["accepted_manifests"])
        accepted_ids = {entry["member_id"] for entry in accepted["manifests"]}
        members: list[dict] = []
        for item in job["sources"]:
            target = member_dir(directory, job["layout"], item["member_id"])
            if item["member_id"] in accepted_ids and item.get("manifest_name") and item.get("manifest_sha256"):
                manifest = json.loads((target / item["manifest_name"]).read_text())
                verify_manifest(target, manifest)
                findings = json.loads((target / "findings.json").read_text())
                members.append({"member_id": item["member_id"], "ordinal": item["ordinal"],
                                "kind": item["kind"], "identity": item["identity"],
                                "url": item["canonical_url"], "outcome": "usable",
                                "manifest_name": item["manifest_name"],
                                "manifest_sha256": item["manifest_sha256"],
                                "artifact_dir": str(target.relative_to(directory)),
                                "media": media_entry(manifest), "locators": item.get("locators") or {},
                                "metadata": item.get("metadata"),
                                "observations": findings.get("observations") or [], "gaps": []})
            else:
                members.append({"member_id": item["member_id"], "ordinal": item["ordinal"],
                                "kind": item["kind"], "identity": item["identity"],
                                "url": item["canonical_url"], "outcome": "omitted",
                                "manifest_sha256": item.get("manifest_sha256"),
                                "artifact_dir": str(target.relative_to(directory)),
                                "observations": [], "gaps": ["Omitted from this partial publication"]})
        self._synthesize(identity, attempt, job, members, cancelled, coverage="partial")
