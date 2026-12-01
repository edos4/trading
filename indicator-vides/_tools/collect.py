"""Resume the list.md video collection and maintain honest progress markers.

Run with a separate Python environment containing yt-dlp and imageio-ffmpeg.
No project dependencies, account cookies, or application runtime data are used.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT.parent / "list.md"
MANIFEST = ROOT / "manifest.json"
URL_RE = re.compile(r"https?://[^\s<>]+")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def slug(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-") or "untitled"


def initialize() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    original = LIST.read_text()
    (ROOT / "list.original.md").write_text(original)
    items = []
    group = ""
    for line in original.splitlines():
        match = URL_RE.search(line)
        if not match:
            if line.strip():
                group = line.strip()
            continue
        url = match.group()
        creator = line[:match.start()].strip().removesuffix("—").strip()
        identifier = url.split("?")[0].rstrip("/").split("/")[-1]
        index = len(items) + 1
        directory = f"{index:03d}-{slug(creator)}-{identifier}"
        (ROOT / directory).mkdir(exist_ok=True)
        item = dict(index=index, creator=creator, url=url, group=group,
                    directory=directory, download_status="pending",
                    writeup_status="pending", attempts=0)
        save(ROOT / directory / "source.json", item)
        items.append(item)
    manifest = dict(created_at=now(), updated_at=now(), items=items)
    save(MANIFEST, manifest)
    sync(manifest)
    return manifest


def sync(manifest: dict) -> None:
    for item in manifest["items"]:
        source = ROOT / item["directory"] / "source.json"
        if source.exists():
            item.update(json.loads(source.read_text()))
    by_url = {item["url"]: item for item in manifest["items"]}
    content = LIST.read_text()
    lines = []
    for line in content.splitlines():
        match = URL_RE.search(line)
        if not match or match.group() not in by_url:
            lines.append(line)
            continue
        item = by_url[match.group()]
        prefix = re.sub(r"^\s*- \[[ xX]\]\s*", "", line[:match.end()])
        done = (item["download_status"] == "verified"
                and item["writeup_status"] == "complete"
                and (ROOT / item["directory"] / "writeup.md").is_file())
        status = "DONE" if done else {
            "pending": "PENDING DOWNLOAD + WRITEUP",
            "downloading": "DOWNLOADING; WRITEUP PENDING",
            "failed": "DOWNLOAD FAILED; WRITEUP PENDING",
            "downloaded": "DOWNLOADED; VERIFICATION + WRITEUP PENDING",
            "verified": "VIDEO VERIFIED; WRITEUP PENDING",
        }[item["download_status"]]
        if item["writeup_status"] == "complete" and not done:
            status += "; WRITEUP READY"
        elif item["writeup_status"] == "drafted":
            status = status.replace("WRITEUP PENDING", "WRITEUP DRAFTED; REVIEW PENDING")
        folder = f"indicator-vides/{item['directory']}"
        lines.append(f"- [{'x' if done else ' '}] {prefix} — **{status}** — [files]({folder}/)")
    LIST.write_text("\n".join(lines) + "\n")
    manifest["updated_at"] = now()
    save(MANIFEST, manifest)


def ffmpeg_executable() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def verify(path: Path, ffmpeg: str) -> dict:
    """Decode every video/audio frame, and hash the completed local file."""
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-xerror", "-i", str(path),
         "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600,
    )
    if result.returncode:
        raise RuntimeError(f"Media validation failed: {result.stderr[-1500:]}")
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return dict(file=path.name, bytes=path.stat().st_size, sha256=digest,
                verification="full video/audio decode with ffmpeg -xerror",
                verified_at=now())


def download(item: dict, ffmpeg: str, format_selector: str) -> dict:
    item = dict(item)
    directory = ROOT / item["directory"]
    item["attempts"] += 1
    item["last_attempt_at"] = now()
    item["download_status"] = "downloading"
    save(directory / "source.json", item)
    command = [
        sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-progress",
        "--socket-timeout", "25", "--retries", "1", "--fragment-retries", "1",
        "--extractor-retries", "1", "--ffmpeg-location", ffmpeg,
        "--format", format_selector, "--merge-output-format", "mp4",
        "--write-info-json", "--write-description", "--write-subs",
        "--write-auto-subs", "--sub-langs", "all", "--no-overwrites",
        "--output", str(directory / "video.%(ext)s"), item["url"],
    ]
    try:
        with (directory / "download.log").open("a") as log:
            log.write(f"\nAttempt {item['attempts']} at {now()}\n")
            log.flush()
            result = subprocess.run(command, stdout=log, stderr=log, timeout=240)
        if result.returncode:
            raise RuntimeError(f"yt-dlp exited {result.returncode}; see download.log")
        candidates = [p for p in directory.glob("video.*")
                      if p.suffix in {".mp4", ".mkv", ".webm", ".mov"}
                      and not re.search(r"\.f[^.]+\.", p.name)]
        if len(candidates) != 1:
            raise RuntimeError(f"Expected one merged video, found {len(candidates)}")
        item["media"] = verify(candidates[0], ffmpeg)
        metadata = json.loads((directory / "video.info.json").read_text())
        item.update(download_status="verified", title=metadata.get("title"),
                    video_id=metadata.get("id"), duration=metadata.get("duration"),
                    resolved_url=metadata.get("webpage_url"))
        item.pop("error", None)
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
        item.update(download_status="failed", error=str(error))
    save(directory / "source.json", item)
    return item


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "download", "sync", "status"])
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--indices", type=int, nargs="+")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--format", default="bestvideo+bestaudio/best")
    args = parser.parse_args()
    manifest = initialize()
    if args.action == "download":
        allowed = {"pending", "downloading", "downloaded"}
        if args.retry_failed:
            allowed.add("failed")
        pending = [item for item in manifest["items"]
                   if item["download_status"] in allowed
                   and (not args.indices or item["index"] in args.indices)]
        if args.limit:
            pending = pending[:args.limit]
        ffmpeg = ffmpeg_executable()
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [executor.submit(download, item, ffmpeg, args.format) for item in pending]
            for future in as_completed(futures):
                item = future.result()
                manifest["items"][item["index"] - 1] = item
                sync(manifest)
                print(f"{item['index']:03d} {item['download_status']} {item['creator']}", flush=True)
    elif args.action == "sync":
        for item in manifest["items"]:
            item.update(json.loads((ROOT / item["directory"] / "source.json").read_text()))
        sync(manifest)
    counts: dict[str, int] = {}
    for item in manifest["items"]:
        key = item["download_status"] + "/" + item["writeup_status"]
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps(counts, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
