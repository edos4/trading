"""Resolve an authorized TradingView publication into inert Pine evidence.

Live provider access is deliberately outside the default path. A caller may
inject a provider (authenticated connector) or attach an authorized snapshot.
Without either, the member stays a metadata-only gap with a safe reason.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

VISIBILITIES = {"open", "protected", "invite_only", "unknown"}
PUBLICATION_ID = re.compile(r"^PUB;[0-9a-f]{32}$")
DECLARATION = re.compile(r"\b(indicator|strategy|library)\s*\(", re.IGNORECASE)
INPUT_DEFAULT = re.compile(r"input(?:\.\w+)?\s*\((?P<body>[^)]*)\)")
DEFVAL = re.compile(r"defval\s*=\s*(?P<value>[^,\n)]+)")
TITLE = re.compile(r"title\s*=\s*\"(?P<title>[^\"]*)\"")
VERSION = re.compile(r"//\s*@version\s*=\s*(?P<version>\d+)")
SECURITY = re.compile(r"request\.security\s*\((?P<body>[^)]*)\)")
GAP_FORMULAS = (
    ("bullish gap", re.compile(r"low\s*\[\s*0?\s*\]\s*-\s*high\s*\[\s*2\s*\]")),
    ("bearish gap", re.compile(r"low\s*\[\s*2\s*\]\s*-\s*high\s*\[\s*0?\s*\]")),
)


class PineProvider(Protocol):
    def fetch(self, item: dict) -> dict:
        """Return authorized publication metadata and optional exact Pine bytes."""


class SnapshotProvider:
    """An operator-supplied authorized snapshot bound to a validated publication."""

    def __init__(self, snapshot: dict):
        self.snapshot = snapshot

    def fetch(self, item: dict) -> dict:
        return dict(self.snapshot)


def _write(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def _json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n"


def _lines(text: str) -> list[tuple[int, str]]:
    return list(enumerate(text.splitlines(), start=1))


def _observation(concept: str, value, status: str, lines: list[int], *, note: str | None = None) -> dict:
    return {"concept": concept, "scope": {"kind": "pine"}, "value": value, "status": status,
            "material": True, "note": note,
            "citation": {"artifact": "source.pine",
                         "locator": {"lines": [min(lines), max(lines)]}, "artifact_sha256": None}}


def derive_pine_findings(text: str) -> tuple[list[dict], dict]:
    """Recover only directly evidenced defaults, formulas and timing from Pine."""
    observations: list[dict] = []
    facts: dict = {}
    version = next((match.group("version") for _, line in _lines(text)
                    if (match := VERSION.search(line))), None)
    if version:
        facts["pine_language_version"] = int(version)
        observations.append(_observation("Pine language version", int(version), "default", [1]))
    declaration = next(((number, match.group(1).lower()) for number, line in _lines(text)
                        if (match := DECLARATION.search(line))), None)
    if declaration:
        number, kind = declaration
        facts["declaration"] = kind
        observations.append(_observation("Publication declaration", kind, "default", [number]))
    for number, line in _lines(text):
        match = INPUT_DEFAULT.search(line)
        if not match:
            continue
        title = TITLE.search(match.group("body"))
        default = DEFVAL.search(match.group("body"))
        if not default:
            continue
        concept = f"Default {title.group('title') if title else 'input'}"
        value = default.group("value").strip()
        observations.append(_observation(concept, value, "default", [number]))
        facts.setdefault("defaults", {})[concept] = value
    for number, line in _lines(text):
        if match := SECURITY.search(line):
            body = match.group("body")
            timeframe = body.split(",", 1)[0].strip()
            lookahead = "lookahead" in body and "barmerge.lookahead_on" in body
            observations.append(_observation("Selected timeframe request", timeframe, "default", [number]))
            observations.append(_observation("Lookahead", "on" if lookahead else "off", "default", [number]))
            facts.update(request_timeframe=timeframe, lookahead=lookahead)
        for concept, pattern in GAP_FORMULAS:
            if pattern.search(line):
                observations.append(_observation(f"{concept.title()} Formula", pattern.pattern, "default", [number]))
                facts.setdefault("formulas", {})[concept] = pattern.pattern
        if "syminfo.mintick" in line:
            observations.append(_observation("Minimum gap uses symbol mintick", True, "default", [number]))
    if "ta.atr(" in text:
        match = re.search(r"ta\.atr\s*\(\s*(\d+)\s*\)", text)
        if match:
            observations.append(_observation("ATR lookback", int(match.group(1)), "default", [1]))
            facts["atr_period"] = int(match.group(1))
    return observations, facts


def prepare_script(directory: Path, item: dict, *, provider: PineProvider | None = None,
                   snapshot: dict | None = None, retrieved_at: str | None = None) -> dict:
    """Write metadata.json, optional exact source.pine and findings.json."""
    directory.mkdir(parents=True, exist_ok=True)
    url = item.get("canonical_url") or item.get("canonical") or item.get("submitted") or ""
    identity = item.get("identity") or ""
    publication = identity.split(":", 1)[1] if identity.startswith("pine:") else None
    connector = SnapshotProvider(snapshot) if snapshot is not None else provider
    if connector is None and (directory / "snapshot.json").is_file():
        try:
            stored = json.loads((directory / "snapshot.json").read_text())
        except ValueError:
            stored = None
        if isinstance(stored, dict):
            connector = SnapshotProvider(stored)
    if connector is None:
        return {"state": "limited", "stage": "pine-unavailable",
                "message": "Pine source unavailable: no authorized TradingView provider or snapshot is configured",
                "retry_reason": "Attach an authorized snapshot or configure a provider, then Retry",
                "gaps": ["Pine source unavailable (no authorized acquisition path)"],
                "observations": [], "metadata": {"url": url, "publication_id": publication,
                                                 "visibility": "unknown", "acquisition": "none"}}
    try:
        result = connector.fetch(item) or {}
    except Exception as exc:  # provider failures stay source-local
        return {"state": "failed", "stage": "pine-fetch-failed",
                "message": f"TradingView source could not be retrieved ({type(exc).__name__})",
                "error": f"TradingView source could not be retrieved ({type(exc).__name__})",
                "retry_reason": "Retry when the authorized provider is reachable",
                "gaps": ["Pine source could not be retrieved"], "observations": [],
                "metadata": {"url": url, "publication_id": publication, "visibility": "unknown",
                             "acquisition": getattr(connector, "__class__", type(connector)).__name__}}
    visibility = str(result.get("visibility") or "unknown").lower()
    if visibility not in VISIBILITIES:
        visibility = "unknown"
    returned_url_id = result.get("url_id")
    returned_publication = result.get("publication_id")
    if returned_url_id and publication and returned_url_id != publication:
        return {"state": "blocked", "stage": "pine-identity-mismatch",
                "message": "TradingView returned a different publication than the submitted link",
                "error": "Publication identity did not match the submitted URL",
                "retry_reason": None, "gaps": ["Pine identity could not be verified"],
                "observations": [], "metadata": {"url": url, "publication_id": publication,
                                                 "visibility": visibility,
                                                 "acquisition": result.get("acquisition") or "provider"}}
    if returned_publication and PUBLICATION_ID.match(returned_publication) is None:
        return {"state": "failed", "stage": "pine-identity-invalid",
                "message": "TradingView returned an invalid publication identifier",
                "error": "Invalid publication identifier", "retry_reason": None,
                "gaps": ["Pine identity could not be verified"], "observations": [],
                "metadata": {"url": url, "publication_id": publication, "visibility": visibility,
                             "acquisition": result.get("acquisition") or "provider"}}
    revision = result.get("revision")
    code = result.get("pine")
    metadata = {
        "url": url, "url_id": publication, "publication_id": returned_publication or publication,
        "revision": revision, "title": result.get("title"), "author": result.get("author"),
        "description": result.get("description"), "visibility": visibility,
        "access": result.get("access"), "acquisition": result.get("acquisition") or (
            "snapshot" if snapshot is not None else "provider"),
        "verification": result.get("verification") or "unverified",
        "retrieved_at": retrieved_at or datetime.now(timezone.utc).isoformat(),
        "language_version": None,
    }
    if isinstance(code, str):
        code_bytes = code.encode("utf-8")
    elif isinstance(code, (bytes, bytearray)):
        code_bytes = bytes(code)
    else:
        code_bytes = b""
    if not code_bytes.strip():
        metadata["source_available"] = False
        _write(directory / "metadata.json", _json(metadata))
        _write(directory / "findings.json", _json({"schema": 1, "observations": [], "facts": {}}))
        return {"state": "limited", "stage": "pine-unavailable",
                "message": "Pine source unavailable for this publication; verified metadata was retained",
                "retry_reason": None,
                "gaps": [f"Pine source unavailable (visibility: {visibility})"],
                "observations": [], "metadata": metadata}
    observations, facts = derive_pine_findings(code_bytes.decode("utf-8", errors="replace"))
    metadata["language_version"] = facts.get("pine_language_version")
    metadata["source_available"] = True
    metadata["source_sha256"] = hashlib.sha256(code_bytes).hexdigest()
    metadata["source_lines"] = code_bytes.count(b"\n") + (0 if code_bytes.endswith(b"\n") else 1)
    _write(directory / "source.pine", code_bytes)
    _write(directory / "metadata.json", _json(metadata))
    for observation in observations:
        observation["citation"]["artifact_sha256"] = metadata["source_sha256"]
    _write(directory / "findings.json", _json({"schema": 1, "observations": observations, "facts": facts}))
    return {"state": "ready", "stage": "pine-ready",
            "message": f"TradingView source verified ({metadata['source_lines']} lines)",
            "retry_reason": None, "gaps": [], "observations": observations, "metadata": metadata}
