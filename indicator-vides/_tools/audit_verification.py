"""Check source-fidelity markers without changing or granting verification."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def audit() -> dict:
    directories = sorted(
        path for path in ROOT.iterdir()
        if path.is_dir() and re.match(r"^\d{3}-", path.name)
    )
    errors: list[str] = []
    verified: list[str] = []
    unavailable: list[str] = []
    pending: list[str] = []
    for directory in directories:
        video = directory / "video.mp4"
        writeup = directory / "writeup.md"
        marker = directory / "verified"
        if not video.is_file():
            unavailable.append(directory.name)
            if marker.exists():
                errors.append(f"{directory.name}: marker exists without video.mp4")
            if not writeup.is_file():
                errors.append(f"{directory.name}: missing access-report writeup")
            continue
        if not marker.is_file():
            pending.append(directory.name)
            continue
        try:
            record = json.loads(marker.read_text())
        except (OSError, ValueError) as error:
            errors.append(f"{directory.name}: invalid marker: {error}")
            continue
        item_errors: list[str] = []
        if record.get("status") != "verified":
            item_errors.append("marker status is not verified")
        for field, path in [("video_sha256", video), ("writeup_sha256", writeup)]:
            if not path.is_file() or sha256(path) != record.get(field):
                item_errors.append(f"{field} mismatch or missing file; review again")
        evidence = record.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            item_errors.append("missing evidence list")
        else:
            for name in evidence:
                if not isinstance(name, str) or not (directory / name).is_file():
                    item_errors.append(f"missing evidence: {name}")
        if item_errors:
            errors.extend(f"{directory.name}: {error}" for error in item_errors)
        else:
            verified.append(directory.name)

    # Curated records must reproduce the reviewed prose rather than restore old text.
    canonical_count = 0
    seen: set[int] = set()
    for batch in sorted((ROOT / "_reviews").glob("*.json")):
        for review in json.loads(batch.read_text()):
            index = review["index"]
            if index in seen:
                errors.append(f"{index:03d}: duplicate canonical review")
            seen.add(index)
            matches = [p for p in directories if p.name.startswith(f"{index:03d}-")]
            if len(matches) != 1:
                errors.append(f"{index:03d}: canonical review has no unique directory")
                continue
            content = (matches[0] / "writeup.md").read_text()
            if content.splitlines()[0] != "# " + review["title"]:
                errors.append(f"{index:03d}: canonical title differs")
            for heading, prose in review["sections"].items():
                if f"## {heading}\n\n{prose}" not in content:
                    errors.append(f"{index:03d}: canonical section differs: {heading}")
            if review["evidence"] not in content:
                errors.append(f"{index:03d}: canonical evidence differs")
            if review.get("guide"):
                errors.append(f"{index:03d}: generic guide would be restored on rendering")
            canonical_count += 1
    return {
        "snapshot": datetime.now(ZoneInfo("Asia/Manila")).isoformat(),
        "scope": "Local video/writeup source-fidelity verification, not strategy validation or integration approval.",
        "total_folders": len(directories),
        "verified_count": len(verified),
        "missing_video_count": len(unavailable),
        "pending_available_count": len(pending),
        "canonical_reviews_checked": canonical_count,
        "video_and_writeup_hashes_rechecked": True,
        "verified_folders": verified,
        "missing_video_folders": unavailable,
        "pending_available_folders": pending,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Save verification-audit.json")
    args = parser.parse_args()
    report = audit()
    if args.report:
        (ROOT / "verification-audit.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        )
    print(json.dumps({key: value for key, value in report.items() if not key.endswith("_folders")}, indent=2))
    if report["errors"] or report["pending_available_count"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
