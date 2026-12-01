"""Prepare local speech transcripts and timestamped frames for video review."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageDraw
import av
import imageio_ffmpeg
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def frames(directory: Path, media: Path) -> None:
    destination = directory / "frames"
    if (destination / "contact-sheet.jpg").exists():
        return
    destination.mkdir(exist_ok=True)
    with av.open(str(media)) as container:
        stream = container.streams.video[0]
        duration = float(stream.duration * stream.time_base) if stream.duration else container.duration / 1_000_000
    count = min(36, max(8, int(duration / 5)))
    columns = 4
    width, height = 360, 520
    sheet = Image.new("RGB", (columns * width, ((count + columns - 1) // columns) * height), "#151515")
    draw = ImageDraw.Draw(sheet)
    timestamps = []
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    for index in range(count):
        timestamp = max(0, duration - 0.75) * index / max(1, count - 1)
        target = destination / f"{index:02d}-{timestamp:07.2f}s.jpg"
        result = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", str(timestamp),
                                 "-i", str(media), "-frames:v", "1", "-q:v", "2", "-y", str(target)],
                                capture_output=True, timeout=45)
        if result.returncode or not target.exists():
            # Some containers overstate the video duration (for example, audio outlasts it).
            # Use the actual last decoded video frame instead of inventing a sample at EOF.
            last = None
            with av.open(str(media)) as container:
                for decoded_frame in container.decode(video=0):
                    last = decoded_frame
            if last is None:
                raise RuntimeError("No decodable video frames")
            timestamp = float(last.time or 0)
            target = destination / f"{index:02d}-{timestamp:07.2f}s.jpg"
            Image.fromarray(last.to_ndarray(format="rgb24")).save(target, quality=95)
        with Image.open(target) as picture:
            picture.thumbnail((width - 8, height - 28))
            x = (index % columns) * width
            y = (index // columns) * height
            sheet.paste(picture, (x + (width - picture.width) // 2, y + 25))
            draw.text((x + 8, y + 5), f"{timestamp:06.2f}s", fill="white")
        timestamps.append(dict(file=target.name, seconds=round(timestamp, 2)))
    (destination / "index.json").write_text(json.dumps(timestamps, indent=2) + "\n")
    sheet.save(destination / "contact-sheet.jpg", quality=90)


def transcript(directory: Path, media: Path, model: object) -> None:
    if (directory / "transcript.json").exists():
        return
    with av.open(str(media)) as container:
        has_audio = bool(container.streams.audio)
    if not has_audio:
        result = dict(method="container inspection with PyAV", status="video has no audio stream",
                      language="und", language_probability=0, segments=[])
        (directory / "transcript.json").write_text(json.dumps(result, indent=2) + "\n")
        (directory / "transcript.txt").write_text("This downloaded video has no audio stream. Review visible text and frames.\n")
        return
    decoded = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(media),
         "-vn", "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
        capture_output=True, check=True, timeout=180,
    )
    audio = np.frombuffer(decoded.stdout, dtype=np.float32).copy()
    segments, info = model.transcribe(audio, beam_size=5, vad_filter=True,
                                      condition_on_previous_text=False)
    records = [dict(start=round(s.start, 2), end=round(s.end, 2), text=s.text.strip(),
                    avg_logprob=round(s.avg_logprob, 3),
                    no_speech_prob=round(s.no_speech_prob, 3)) for s in segments]
    result = dict(method="faster-whisper small; CPU int8; automatic language detection; VAD",
                  status="machine transcript; requires review against frames/audio",
                  created_at=datetime.now(timezone.utc).isoformat(),
                  language=info.language, language_probability=info.language_probability,
                  duration=info.duration, segments=records)
    (directory / "transcript.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    (directory / "transcript.txt").write_text("Machine-generated transcript; may contain recognition errors.\n" +
        "\n".join(f"[{s['start']:07.2f}–{s['end']:07.2f}] {s['text']}" for s in records) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["frames", "transcribe"], required=True)
    parser.add_argument("--indices", nargs="+", type=int)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    model = None
    if args.mode == "transcribe":
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=8,
                             download_root="/tmp/indicator-whisper-models")
    visited = set()
    while True:
        manifest = json.loads((ROOT / "manifest.json").read_text())
        work = [i for i in manifest["items"] if i["download_status"] == "verified"
                and i["index"] not in visited
                and (not args.indices or i["index"] in args.indices)]

        def prepare(item: dict) -> str:
            directory = ROOT / item["directory"]
            media = directory / item["media"]["file"]
            if args.mode == "frames":
                frames(directory, media)
            else:
                transcript(directory, media, model)
            return f"{item['index']:03d} {args.mode} ready"

        with ThreadPoolExecutor(max_workers=args.workers if args.mode == "frames" else 1) as executor:
            future_items = {executor.submit(prepare, i): i for i in work}
            for future in as_completed(future_items):
                item = future_items[future]
                try:
                    print(future.result(), flush=True)
                except Exception as error:
                    print(f"{item['index']:03d} preparation error: {error}", flush=True)
                visited.add(item["index"])
        if not args.follow or all(i["download_status"] in {"verified", "failed"} for i in manifest["items"]):
            break
        time.sleep(10)


if __name__ == "__main__":
    main()
