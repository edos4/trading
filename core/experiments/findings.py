"""Merge source-local observations into one finding ledger before prose."""
from __future__ import annotations

import hashlib
import json
from typing import Iterable


def _scope_key(scope: dict) -> tuple:
    return tuple((key, json.dumps(scope[key], sort_keys=True)) for key in sorted(scope))


def _value_key(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _citation(observation: dict, member: dict) -> dict:
    citation = observation.get("citation") or {}
    return {"member_id": member["member_id"], "kind": member.get("kind"),
            "url": member.get("canonical_url") or member.get("url"),
            "artifact": citation.get("artifact"), "artifact_sha256": citation.get("artifact_sha256"),
            "locator": citation.get("locator"), "manifest_sha256": member.get("manifest_sha256")}


def observations(members: Iterable[dict]) -> list[dict]:
    """Collect validated source-local observations in deterministic member order."""
    collected = []
    for member in sorted(members, key=lambda item: item.get("ordinal", 0)):
        if member.get("outcome") != "usable":
            continue
        for observation in member.get("observations") or ():
            concept = str(observation.get("concept") or "").strip()
            if not concept:
                continue
            collected.append({"member_id": member["member_id"], "concept": concept,
                              "scope": observation.get("scope") or {},
                              "value": observation.get("value"),
                              "status": observation.get("status") or "claim",
                              "material": observation.get("material", True),
                              "citation": _citation(observation, member),
                              "note": observation.get("note")})
    return collected


def _citations(items: list[dict]) -> list[dict]:
    citations, seen = [], set()
    for observation in items:
        token = json.dumps(observation["citation"], sort_keys=True)
        if token not in seen:
            seen.add(token)
            citations.append(observation["citation"])
    return citations


def _finding(concept: str, scope: dict, value, status: str, items: list[dict]) -> dict:
    return {"concept": concept, "scope": dict(scope), "value": value, "status": status,
            "material": any(item["material"] for item in items),
            "citations": _citations(items), "conflict": False,
            "note": next((item["note"] for item in items if item.get("note")), None)}


def _conflict(concept: str, scope: dict, groups: dict[str, list[dict]]) -> dict:
    return {"concept": concept, "scope": dict(scope),
            "alternatives": [{"value": items[0]["value"], "citations": [
                {"member_id": item["member_id"], "url": item["citation"]["url"],
                 "artifact": item["citation"]["artifact"], "locator": item["citation"]["locator"],
                 "manifest_sha256": item["citation"]["manifest_sha256"]} for item in items]}
                for items in groups.values()],
            "reason": "Sources report incompatible values for the same concept and scope",
            "resolution_evidence": "Re-inspect the cited artifacts; do not pick a value silently"}


def merge_findings(members: Iterable[dict]) -> dict:
    """One finding per equivalent concept/scope; incompatible claims become conflicts."""
    groups: dict[tuple, list[dict]] = {}
    for observation in observations(members):
        key = (observation["concept"].casefold().strip(), _scope_key(observation["scope"]))
        groups.setdefault(key, []).append(observation)
    findings: list[dict] = []
    conflicts: list[dict] = []
    for key in sorted(groups, key=lambda item: item[0]):
        group = groups[key]
        concept, scope = key[0], group[0]["scope"]
        by_value: dict[str, list[dict]] = {}
        for observation in group:
            by_value.setdefault(_value_key(observation["value"]), []).append(observation)
        if len(by_value) == 1:
            items = next(iter(by_value.values()))
            status = ("default" if any(item["status"] == "default" for item in items)
                      else "override" if any(item["status"] == "override" for item in items)
                      else "claim")
            findings.append(_finding(concept, scope, items[0]["value"], status, items))
            continue
        defaults = {value: items for value, items in by_value.items()
                    if any(item["status"] == "default" for item in items)}
        others = {value: items for value, items in by_value.items() if value not in defaults}
        if defaults:
            for items in defaults.values():
                same = [*items, *others.pop(_value_key(items[0]["value"]), [])]
                findings.append(_finding(concept, scope, items[0]["value"], "default", same))
            if len(others) == 1:
                items = next(iter(others.values()))
                status = "override" if any(item["status"] == "override" for item in items) else "claim"
                findings.append(_finding(concept, scope, items[0]["value"], status, items))
            elif len(others) > 1:
                conflicts.append(_conflict(concept, scope, others))
        else:
            conflicts.append(_conflict(concept, scope, by_value))
    for index, finding in enumerate(findings, start=1):
        finding["id"] = f"f{index:03d}"
    for index, conflict in enumerate(conflicts, start=1):
        conflict["id"] = f"c{index:03d}"
    gaps = []
    for member in members:
        for gap in member.get("gaps") or ():
            gaps.append({"member_id": member["member_id"], "reason": str(gap)})
    ledger = {"schema": 1, "findings": findings, "conflicts": conflicts, "gaps": gaps,
              "members": [{"member_id": m["member_id"], "identity": m.get("identity"),
                           "kind": m.get("kind"), "outcome": m.get("outcome")}
                          for m in sorted(members, key=lambda item: item.get("ordinal", 0))]}
    return ledger


def findings_hash(ledger: dict) -> str:
    return hashlib.sha256(json.dumps(ledger, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def material_finding_ids(ledger: dict) -> list[str]:
    return [finding["id"] for finding in ledger["findings"] if finding.get("material", True)]
