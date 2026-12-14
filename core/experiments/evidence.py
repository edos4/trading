"""Deterministic evidence manifests and bounded artifact lookups.

An experiment's evidence digest is derived from member identities, outcomes and
per-member manifest hashes. It deliberately excludes generated document hashes.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
MEDIA_TYPES = {
    ".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska",
    ".jpg": "image/jpeg", ".png": "image/png", ".json": "application/json",
    ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".pine": "text/plain; charset=utf-8", ".description": "text/plain; charset=utf-8",
}
ROLES = {
    "video.mp4": "media", "video.webm": "media", "video.mkv": "media",
    "video.description": "caption", "transcript.json": "transcript",
    "transcript.txt": "transcript", "frames/index.json": "frame-index",
    "frames/contact-sheet.jpg": "contact-sheet", "video-analysis.md": "analyzer-draft",
    "findings.json": "findings", "metadata.json": "metadata", "source.pine": "pine",
}
REQUIRED_VIDEO = ("media", "caption", "transcript", "analyzer-draft", "findings")
REQUIRED_PINE = ("metadata", "pine", "findings")


class EvidenceError(ValueError):
    """A manifest or artifact failed its integrity contract."""


def _manifest_bytes(manifest: dict) -> bytes:
    return json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest_manifest(manifest: dict) -> str:
    return hashlib.sha256(_manifest_bytes(manifest)).hexdigest()


def media_type(path: Path) -> str:
    return MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")


def role(path: Path, member_dir: Path) -> str:
    try:
        relative = path.relative_to(member_dir).as_posix()
    except ValueError:
        relative = path.name
    if relative in ROLES:
        return ROLES[relative]
    if relative.startswith("frames/") and path.suffix.lower() in {".jpg", ".png"}:
        return "frame"
    if relative.startswith("frames/"):
        return "frame-index"
    return "artifact"


def artifact_entries(member_dir: Path, files: Iterable[Path]) -> list[dict]:
    """Hash the actual bytes under the managed member directory."""
    root = member_dir.resolve()
    entries = []
    seen: set[str] = set()
    for path in files:
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise EvidenceError("Evidence artifact escapes its member directory")
        if resolved.is_symlink():
            raise EvidenceError("Evidence artifacts may not be symlinks")
        rel = resolved.relative_to(root).as_posix()
        if rel in seen:
            raise EvidenceError("Duplicate evidence artifact")
        seen.add(rel)
        data = resolved.read_bytes()
        entries.append({"path": rel, "media_type": media_type(resolved),
                        "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                        "role": role(resolved, root)})
    return sorted(entries, key=lambda entry: entry["path"])


def build_manifest(*, member_id: str, kind: str, identity: str, canonical_url: str,
                   member_dir: Path, files: Iterable[Path], provenance: dict | None = None,
                   outcome: str = "ready") -> dict:
    entries = artifact_entries(member_dir, files)
    roles = {entry["role"] for entry in entries}
    required = REQUIRED_PINE if kind == "pine" else REQUIRED_VIDEO
    missing = [name for name in required if name not in roles]
    return {"schema": MANIFEST_VERSION, "member_id": member_id, "kind": kind,
            "identity": identity, "canonical_url": canonical_url, "outcome": outcome,
            "artifacts": entries, "missing_roles": missing,
            "provenance": provenance or {}}


def verify_manifest(member_dir: Path, manifest: dict) -> None:
    """Reject traversal, duplicates, missing bytes and hash drift."""
    if manifest.get("schema") != MANIFEST_VERSION:
        raise EvidenceError("Unsupported evidence manifest version")
    root = member_dir.resolve()
    seen: set[str] = set()
    for entry in manifest.get("artifacts", ()):
        relative = entry.get("path", "")
        if not relative or relative in seen:
            raise EvidenceError("Duplicate or empty evidence path")
        seen.add(relative)
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.is_symlink():
            raise EvidenceError("Evidence artifact is missing or outside its directory")
        if path.stat().st_size != entry.get("bytes") or hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("sha256"):
            raise EvidenceError("Evidence artifact failed its byte/hash check")
    if manifest.get("missing_roles"):
        raise EvidenceError("Evidence manifest is incomplete")


def write_manifest(member_dir: Path, manifest: dict) -> tuple[str, str]:
    member_dir.mkdir(parents=True, exist_ok=True)
    verify_manifest(member_dir, manifest)
    raw = _manifest_bytes(manifest)
    path = member_dir / MANIFEST_NAME
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(raw)
    temporary.replace(path)
    return MANIFEST_NAME, hashlib.sha256(raw).hexdigest()


def experiment_evidence_digest(members: Iterable[dict]) -> str:
    """Ordered members, outcomes and manifest hashes; independent of documents."""
    records = [{"member_id": member.get("member_id"), "identity": member.get("identity"),
                "kind": member.get("kind"), "outcome": member.get("outcome"),
                "manifest_sha256": member.get("manifest_sha256")} for member in members]
    return hashlib.sha256(json.dumps(records, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def member_summary(item: dict) -> dict:
    """The ordered, list-safe projection of one member (no manifests or raw URLs)."""
    summary = {"member_id": item["member_id"], "ordinal": item["ordinal"], "kind": item["kind"],
               "url": item.get("canonical_url") or item.get("submitted_url"),
               "state": item["state"], "stage": item["stage"],
               "message": item.get("message"), "error": item.get("error"),
               "retry_reason": item.get("retry_reason"), "locators": item.get("locators") or {},
               "manifest_name": item.get("manifest_name"),
               "manifest_sha256": item.get("manifest_sha256")}
    if item.get("media"):
        summary["media"] = item["media"]
    if metadata := item.get("metadata"):
        summary["metadata"] = {key: metadata[key] for key in
                               ("revision", "visibility", "language_version", "acquisition", "title", "author")
                               if metadata.get(key) is not None}
    return summary


def media_entry(manifest: dict) -> dict | None:
    """The one committed media artifact for a video member, if any."""
    for entry in manifest.get("artifacts", ()):
        if entry.get("role") == "media":
            return {"path": entry["path"], "sha256": entry["sha256"], "bytes": entry["bytes"]}
    return None
