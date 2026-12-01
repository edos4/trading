"""Audit the saved collection and publish a compact, honest progress index."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hash", action="store_true", help="Recheck every final video SHA-256")
    args = parser.parse_args()
    items = sorted((json.loads(p.read_text()) for p in ROOT.glob("*/source.json")), key=lambda i: i["index"])
    original = re.findall(r"https?://[^\s<>]+", (ROOT / "list.original.md").read_text())
    current = re.findall(r"https?://[^\s<>]+", (ROOT.parent / "list.md").read_text())
    errors = []
    if original != current or original != [i["url"] for i in items]:
        errors.append("URL order or content differs between original, checklist, and source records")
    complete = 0
    checklist = {}
    for line in (ROOT.parent / "list.md").read_text().splitlines():
        match = re.match(r"^- \[([ xX])\].*?(https?://[^\s<>]+)", line)
        if match:
            checklist[match.group(2)] = match.group(1).lower() == "x"
    for item in items:
        directory = ROOT / item["directory"]
        expected_checked = item["download_status"] == "verified" and item["writeup_status"] == "complete"
        if checklist.get(item["url"]) != expected_checked:
            errors.append(f"{item['index']:03d}: checklist state disagrees with source record")
        if item["download_status"] == "verified":
            path = directory / item["media"]["file"]
            if not path.exists() or path.stat().st_size != item["media"]["bytes"]:
                errors.append(f"{item['index']:03d}: missing or wrong-sized final video")
            elif args.hash:
                with path.open("rb") as handle:
                    digest = hashlib.file_digest(handle, "sha256").hexdigest()
                if digest != item["media"]["sha256"]:
                    errors.append(f"{item['index']:03d}: video digest mismatch")
            for name in ["transcript.json", "frames/contact-sheet.jpg", "screen-text.json"]:
                if not (directory / name).exists():
                    errors.append(f"{item['index']:03d}: missing preparation artifact {name}")
        if item["writeup_status"] == "complete":
            complete += 1
            if item["download_status"] != "verified" or not (directory / "writeup.md").exists():
                errors.append(f"{item['index']:03d}: invalid completed-review state")
            else:
                content = (directory / "writeup.md").read_text()
                if item["url"] not in content:
                    errors.append(f"{item['index']:03d}: writeup missing original source link")
                for target in re.findall(r"\]\(([^)]+)\)", content):
                    if "://" not in target and not (directory / target).exists():
                        errors.append(f"{item['index']:03d}: broken local writeup link {target}")
    checked = len(re.findall(r"^- \[x\]", (ROOT.parent / "list.md").read_text(), re.M))
    if checked != complete:
        errors.append(f"Checklist has {checked} completed entries but source records have {complete}")
    counts = dict(Counter(item["download_status"] for item in items))
    writeups = dict(Counter(item["writeup_status"] for item in items))
    media_bytes = sum(item.get("media", {}).get("bytes", 0) for item in items if item["download_status"] == "verified")
    media_seconds = sum(item.get("duration", 0) or 0 for item in items if item["download_status"] == "verified")
    stamp = datetime.now(ZoneInfo("Asia/Manila")).strftime("%Y-%m-%d %H:%M") + " Asia/Manila (UTC+08:00)"
    review_summary = ("The notes pass remains incomplete while pending reviews exist."
                      if writeups.get("pending", 0) else
                      "Every verified video has a reviewed writeup. Unresolved downloads remain unchecked.")
    lines = ["# Collection progress", "", f"Snapshot: {stamp}.", "",
             f"- URLs and per-video directories: {len(items)}", f"- Verified downloads: {counts.get('verified', 0)}",
             f"- Failed downloads: {counts.get('failed', 0)}", f"- Completed, reviewed writeups: {complete}",
             f"- Verified media: {media_bytes / 1024**3:.2f} GiB across {media_seconds / 3600:.2f} hours",
             f"- Other writeup states: {json.dumps({k:v for k,v in writeups.items() if k != 'complete'}, sort_keys=True)}",
             f"- Audit: {'PASS' if not errors else 'ATTENTION REQUIRED'}", "",
             "Checked entries in [list.md](../list.md) require both verified media and a reviewed writeup. "
             + review_summary, "",
             "Search this index by indicator, pattern, or lesson title.", "",
             "| # | Creator | Topic | Duration | Download | Writeup | Files |",
             "|---:|---|---|---:|---|---|---|"]
    failures = ["# Unresolved video downloads", "", f"Snapshot: {stamp}.", "",
                "Each URL was tried with the primary downloader and an alternate combined-video format. "
                "Public-page checks are retained when available. An extraction failure does not prove deletion "
                "or privacy; the logged-out response did not yield usable video data. No account credentials "
                "were used. A further canonical-watch and public-embed recheck also found no usable media fields. "
                "An accessible source is needed before these contents can be reviewed.", "",
                "| # | Source | Evidence |", "|---:|---|---|"]
    for item in items:
        directory = item["directory"]
        note_path = ROOT / directory / "writeup.md"
        note = f"[{item['writeup_status']}]({directory}/writeup.md)" if note_path.exists() else item["writeup_status"]
        title = note_path.read_text().splitlines()[0].removeprefix("# ") if note_path.exists() else "Review pending"
        duration = item.get("duration")
        duration_label = f"{int(duration) // 60}:{int(duration) % 60:02d}" if duration is not None else "—"
        lines.append(f"| {item['index']:03d} | {item['creator'].replace('|','/')} | {title.replace('|','/')} | {duration_label} | {item['download_status']} | {note} | [folder]({directory}/) |")
        if item["download_status"] == "failed":
            recheck = f", [public recheck]({directory}/retry-public-check.json)" if (ROOT / directory / "retry-public-check.json").exists() else ""
            if (ROOT / directory / "browser-access-check.json").exists():
                recheck += f", [browser check]({directory}/browser-access-check.json)"
            failures.append(f"| {item['index']:03d} | [{item['creator']}]({item['url']}) | [log]({directory}/download.log), [record]({directory}/source.json){recheck} |")
    if errors:
        lines.extend(["", "## Audit findings", "", *[f"- {error}" for error in errors]])
    (ROOT / "PROGRESS.md").write_text("\n".join(lines) + "\n")
    (ROOT / "UNRESOLVED.md").write_text("\n".join(failures) + "\n")
    report = dict(snapshot=stamp, total=len(items), downloads=counts, writeups=writeups,
                  checklist_checked=checked, media_bytes=media_bytes, media_seconds=round(media_seconds, 3),
                  hashes_rechecked=args.hash, errors=errors)
    (ROOT / "audit.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, sort_keys=True))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
