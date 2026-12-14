"""Read the shipped per-folder source manifest; never execute Markdown."""
from __future__ import annotations

import json
import hashlib
from functools import lru_cache
from pathlib import Path

MANIFEST = Path(__file__).with_name("sources.json")


@lru_cache(maxsize=1)
def sources() -> tuple[dict, ...]:
    payload = json.loads(MANIFEST.read_text())
    entries = payload["sources"]
    ids = [entry["id"] for entry in entries]
    numbers = [entry["number"] for entry in entries]
    if len(ids) != len(set(ids)) or len(numbers) != len(set(numbers)):
        raise ValueError("Duplicate experiment source IDs/numbers")
    for entry in entries:
        for name,digest in (("writeup","writeup_sha256"),("plan","plan_sha256")):
            if hashlib.sha256(entry[name].encode()).hexdigest() != entry[digest]:
                raise ValueError(f"Experiment source {entry['id']} failed the {name} integrity check")
    return tuple(entries)


def catalog(additional: tuple[dict, ...] = (), *,
            writeups: dict[str, dict] | None = None, pinned_revision: bool = False,
            hidden: set[str] | frozenset[str] = frozenset(),
            pending: list[dict] = ()) -> list[dict]:
    """Resolve review pins for the supplied writeups and their runtime mode."""
    from core.experiments.adapters import definition
    from core.independent_experiments.registry import DESCRIPTORS, checked_descriptor

    reviewed = json.loads(MANIFEST.with_name("reviewed_sources.json").read_text())
    writeups = writeups or {}
    output = []
    for baseline in sources():
        source = _with_writeup_head(baseline, writeups)
        if source["id"] in hidden:
            continue
        implementation = definition(source["number"])
        if implementation["availability"] == "blocked" and source["number"] not in {331,350,374,412,418,429,432,439}:
            gap = source.get("gaps", "").split("\n\n")[0].strip()
            implementation["blocker"] = gap or implementation["blocker"]
        if implementation["availability"] == "ready":
            review = reviewed.get(str(source["number"]), {})
            pinned = review.get("versions", {}).get(source["writeup_sha256"], review)
            if any(pinned.get(name) != source[name] for name in ("writeup_sha256", "plan_sha256")):
                implementation.update(availability="blocked", blocker="Writeup or integration plan changed; re-review the adapter and its source pins before running")
            elif not pinned_revision:
                # Strategy revisions carry their own code rather than using the live native descriptor.
                if descriptor := checked_descriptor(source):
                    implementation["native"] = descriptor
                elif source["id"] in DESCRIPTORS:
                    implementation.update(availability="blocked", blocker="Custom code must be reviewed against the current writeup")
        output.append({
            **{key: value for key, value in source.items()
               if key not in {"writeup", "plan"}},
            **implementation,
        })
    from core.experiments import rules
    ids = {entry["id"] for entry in output}
    for source in additional:
        if source["id"] in ids:
            raise ValueError("Duplicate generated source identity")
        ids.add(source["id"])
        if source["id"] in hidden:
            continue
        try:
            for name in ("writeup", "plan"):
                if hashlib.sha256(source[name].encode()).hexdigest() != source[name + "_sha256"]:
                    raise ValueError("Generated source document integrity check failed")
            if source.get("rule_spec"):
                if source.get("adapter_version") != rules.VERSION:
                    raise ValueError("Generated rule compiler revision changed; regenerate before running")
                implementation = rules.definition(source["rule_spec"])
                if implementation["rule_spec_sha256"] != source.get("rule_spec_sha256"):
                    raise ValueError("Generated rule specification changed; regenerate before running")
            else:
                implementation = {key:source[key] for key in ("availability", "kind", "scope", "blocker",
                                  "parameters", "assumptions", "limitations", "adapter_version",
                                  "native", "tested_label") if key in source}
        except ValueError:
            implementation = {"availability":"blocked", "kind":"blocked",
                              "blocker":"Generated documents or rules failed integrity/contract checks; regenerate before running"}
        current = _with_writeup_head(source, writeups)
        if (implementation["availability"] == "ready" and source.get("rule_spec")
                and current["writeup_sha256"] != source["writeup_sha256"]):
            pinned = reviewed.get(source["id"], {}).get("versions", {}).get(current["writeup_sha256"], {})
            if any(pinned.get(key) != current[key] for key in ("plan_sha256", "rule_spec_sha256")):
                implementation.update(availability="blocked", blocker="Writeup edited since review; re-review the generated rules before running")
        output.append({**{k:v for k,v in current.items() if k not in {"writeup", "plan"}}, **implementation,
                       "import_state": "completed", "import_stage": "completed"})
    for job in pending:
        if job["state"] == "completed" or job["id"] in ids or job["id"] in hidden:
            continue
        ids.add(job["id"])
        output.append(pending_entry(job))
    return output


def pending_entry(job: dict) -> dict:
    """One import job as a folder row until its source documents are published."""
    sources = job.get("sources") or ()
    summaries = [{key: item.get(key) for key in ("member_id", "ordinal", "kind", "state", "stage",
                                                 "message", "error", "retry_reason", "locators")}
                 for item in sources]
    return {
        "id": job["id"], "number": 0, "origin": "url", "title": job.get("url") or job["id"],
        "overview": job.get("message") or "Generating an experiment from these sources.",
        "availability": "blocked", "kind": "blocked", "scope": "Generated source and integration plan",
        "blocker": job.get("error") or job.get("message") or "Generation is still in progress",
        "adapter_version": None, "parameters": {}, "assumptions": [], "limitations": [],
        "import_state": job["state"], "import_stage": job["stage"],
        "attempt": job.get("attempt"),
        "progress_revision": job.get("progress_revision"), "coverage": job.get("coverage"),
        "sources": summaries, "source_count": len(summaries),
        "ready_count": sum(item.get("state") in {"ready", "published"} for item in sources),
    }


def _with_writeup_head(source: dict, writeups: dict[str, dict]) -> dict:
    head = writeups.get(source["id"])
    if not head:
        return source
    return {**source, "writeup_sha256": head["sha256"], "writeup_version_id": head["version"]}


def source_by_id(source_id: str, additional: tuple[dict, ...] = ()) -> dict:
    found = next((source for source in (*sources(), *additional) if source["id"] == source_id), None)
    if found is None:
        raise KeyError("Unknown experiment folder")
    return found
