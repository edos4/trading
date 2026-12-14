"""Typed, citation-checked source observations.

Analyzer prose is untrusted. These helpers keep only observations whose member,
artifact, hash and locator resolve against the committed evidence manifest, and
record the rest as explicit gaps. Writer-emitted citations are validated before
publication.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

MAX_OBSERVATIONS = 400
LINE_LOCATORS = {"lines"}


class ObservationError(ValueError):
    """A citation or locator could not be resolved against committed evidence."""


def _load(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def member_dir_for(directory: Path, member: dict) -> Path:
    return (directory / (member.get("artifact_dir") or ".")).resolve()


def load_manifest(member_dir: Path) -> dict:
    return _load(member_dir / "manifest.json", {})


def frame_index(member_dir: Path) -> dict[str, dict]:
    samples = _load(member_dir / "frames/index.json", [])
    output = {}
    for index, sample in enumerate(samples):
        if not isinstance(sample, dict):
            continue
        frame_id = sample.get("frame_id") or f"f{index:03d}"
        try:
            decoded = float(sample.get("decoded_seconds", sample.get("seconds")))
        except (TypeError, ValueError):
            continue
        if math.isfinite(decoded):
            output[str(frame_id)] = {**sample, "frame_id": str(frame_id), "decoded_seconds": decoded}
    return output


def duration_for(member_dir: Path) -> float | None:
    evidence = _load(member_dir / "evidence.json", {})
    try:
        duration = float(evidence.get("duration"))
    except (TypeError, ValueError):
        return None
    return duration if math.isfinite(duration) and duration > 0 else None


def line_count(path: Path) -> int:
    data = path.read_bytes()
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _citation(member: dict, artifact: str, sha: str, locator: dict) -> dict:
    return {"member_id": member["member_id"], "url": member.get("url"),
            "artifact": artifact, "artifact_sha256": sha, "locator": locator}


def _seconds(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _validate_time(value, duration: float | None, label: str) -> tuple[float | None, str | None]:
    number = _seconds(value)
    if number is None or number < 0:
        return None, f"{label} is not a finite nonnegative time"
    if duration is not None and number >= duration:
        return None, f"{label} lies outside the verified video duration"
    return number, None


def _artifact(member_dir: Path, *names: str) -> tuple[str, str] | None:
    for name in names:
        path = member_dir / name
        if path.is_file():
            return name, hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def normalize_analyzer(member: dict, member_dir: Path) -> tuple[list[dict], list[str]]:
    """Turn free analyzer chunks into typed observations with verified locators."""
    findings = _load(member_dir / "findings.json", {})
    raw = findings.get("analyzer_observations") or []
    frames = frame_index(member_dir)
    duration = duration_for(member_dir)
    typed: list[dict] = []
    gaps: list[str] = []
    for index, item in enumerate(raw[:MAX_OBSERVATIONS], start=1):
        if not isinstance(item, dict):
            gaps.append(f"Analyzer observation {index} is not an object")
            continue
        refs = []
        invalid = False
        for ref in item.get("frames") or ():
            frame_id = str(ref.get("frame_id") or "")
            seconds, problem = _validate_time(ref.get("seconds"), duration, "Analyzer frame time")
            if problem:
                gaps.append(problem)
                invalid = True
                continue
            if frame_id and frames and frame_id not in frames:
                gaps.append(f"Analyzer frame {frame_id} is not in the committed frame index")
                invalid = True
                continue
            if frame_id in frames:
                decoded = frames[frame_id]["decoded_seconds"]
                if abs(decoded - seconds) > 0.11:
                    gaps.append(f"Analyzer frame {frame_id} time does not match its decoded time")
                    invalid = True
                    continue
            refs.append({"frame_id": frame_id or None, "seconds": seconds,
                         "requested_seconds": _seconds(ref.get("requested_seconds"))})
        segments = []
        for segment in item.get("segments") or ():
            start, problem = _validate_time(segment.get("start"), duration, "Analyzer speech start")
            end, end_problem = _validate_time(segment.get("end"), duration, "Analyzer speech end")
            text = str(segment.get("text") or "").strip()
            if problem or end_problem or end < start or not text:
                gaps.append(problem or end_problem or "Analyzer speech segment is empty or reversed")
                invalid = True
                continue
            segments.append({"start": start, "end": end, "text": text})
        if invalid:
            continue
        artifact = _artifact(member_dir, "video-analysis.md", "frames/index.json")
        if artifact is None:
            gaps.append("Analyzer observations have no committed artifact to cite")
            continue
        name, sha = artifact
        if refs:
            locator = {"seconds": refs[0]["seconds"], "frame_id": refs[0]["frame_id"]}
        elif item.get("start_time") is not None or item.get("end_time") is not None:
            locator = {"start": item.get("start_time"), "end": item.get("end_time")}
        else:
            locator = {"lines": [1, max(1, line_count(member_dir / name))]}
        typed.append({"id": f"a{index:03d}", "kind": "analyzer-extract",
                      "chapter": item.get("chapter"), "text": str(item.get("text") or ""),
                      "start_time": item.get("start_time"), "end_time": item.get("end_time"),
                      "frames": refs, "segments": segments,
                      "citation": _citation(member, name, sha, locator)})
    return typed, list(dict.fromkeys(gaps))


def normalize_pine(member: dict, member_dir: Path) -> tuple[list[dict], list[str]]:
    """Check Pine observations and their one-based line ranges."""
    findings = _load(member_dir / "findings.json", {})
    source = _artifact(member_dir, "source.pine")
    typed: list[dict] = []
    gaps: list[str] = []
    if source is None:
        return [], ["Pine observations have no committed source.pine artifact"]
    _, source_sha = source
    lines = line_count(member_dir / "source.pine")
    for index, item in enumerate((findings.get("observations") or [])[:MAX_OBSERVATIONS], start=1):
        concept = str(item.get("concept") or "").strip()
        value = item.get("value")
        locator = (item.get("citation") or {}).get("locator") or {}
        bounds = locator.get("lines") or []
        if not concept or value is None:
            gaps.append(f"Pine observation {index} is missing a concept or value")
            continue
        if (not isinstance(bounds, list) or len(bounds) != 2
                or not all(isinstance(bound, int) for bound in bounds)
                or not 1 <= bounds[0] <= bounds[1] <= lines):
            gaps.append(f"Pine observation {index} line range does not resolve in source.pine")
            continue
        typed.append({"id": item.get("id") or f"p{index:03d}", "kind": "pine",
                      "concept": concept, "scope": item.get("scope") or {},
                      "value": value, "status": item.get("status") or "default",
                      "material": item.get("material", True), "note": item.get("note"),
                      "citation": _citation(member, "source.pine", source_sha,
                                            {"lines": bounds})})
    return typed, list(dict.fromkeys(gaps))


def _check_locator(locator: dict, member_dir: Path, artifact: str, duration: float | None) -> str | None:
    if not isinstance(locator, dict) or not locator:
        return "observation has no locator"
    if "lines" in locator:
        bounds = locator["lines"]
        if (not isinstance(bounds, list) or len(bounds) != 2
                or not all(isinstance(bound, int) for bound in bounds)):
            return "line locator is malformed"
        if not 1 <= bounds[0] <= bounds[1] <= line_count(member_dir / artifact):
            return "line locator is outside the committed artifact"
        return None
    if "seconds" in locator:
        _, problem = _validate_time(locator["seconds"], duration, "observation time")
        if problem:
            return problem
        frame_id = locator.get("frame_id")
        frames = frame_index(member_dir)
        if frame_id and frames and frame_id not in frames:
            return "frame locator is not in the committed frame index"
        return None
    if "start" in locator or "end" in locator:
        for key in ("start", "end"):
            if key in locator:
                _, problem = _validate_time(locator[key], duration, f"observation {key}")
                if problem:
                    return problem
        return None
    return "locator has no supported range"


def validate_generated_observations(observations: list[dict], members: list[dict],
                                    directory: Path) -> list[dict]:
    """Writer citations must resolve to committed member artifacts and ranges."""
    by_id = {member["member_id"]: member for member in members}
    cache: dict[str, tuple[Path, dict]] = {}
    typed = []
    for index, item in enumerate(observations[:MAX_OBSERVATIONS], start=1):
        citation = item.get("citation") or {}
        member = by_id.get(citation.get("member_id"))
        if member is None:
            raise ObservationError("Generated observation cites an unknown source member")
        if member["member_id"] not in cache:
            base = member_dir_for(directory, member)
            cache[member["member_id"]] = (base, {entry["path"]: entry
                                                 for entry in load_manifest(base).get("artifacts", ())})
        base, artifacts = cache[member["member_id"]]
        artifact = citation.get("artifact")
        entry = artifacts.get(artifact)
        if entry is None:
            raise ObservationError("Generated observation cites an artifact that was not committed")
        problem = _check_locator(citation.get("locator") or {}, base, artifact, duration_for(base))
        if problem:
            raise ObservationError(f"Generated observation citation could not be resolved: {problem}")
        typed.append({**item, "id": f"g{index:03d}",
                      "citation": _citation(member, artifact, entry["sha256"],
                                            citation.get("locator") or {})})
    return typed
