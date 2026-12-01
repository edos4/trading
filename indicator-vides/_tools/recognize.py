"""Read visible text in saved frames; preserve timestamps and confidence."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import time

from rapidocr import RapidOCR

ROOT = Path(__file__).resolve().parents[1]
TESSERACT_ROOT = Path("/tmp/indicator-tesseract/root/usr")


def tesseract_frame(directory: Path, frame: dict) -> dict:
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(TESSERACT_ROOT / "lib/x86_64-linux-gnu") + ":" + env.get("LD_LIBRARY_PATH", "")
    env["OMP_THREAD_LIMIT"] = "1"
    result = subprocess.run([
        str(TESSERACT_ROOT / "bin/tesseract"), str(directory / "frames" / frame["file"]),
        "stdout", "--tessdata-dir", str(TESSERACT_ROOT / "share/tesseract-ocr/5/tessdata"),
        "-l", "eng", "--psm", "11", "tsv"], env=env, capture_output=True, text=True,
        check=True, timeout=60)
    groups = {}
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if not row.get("text", "").strip() or float(row.get("conf", "-1")) < 55:
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        groups.setdefault(key, []).append(row)
    lines = [dict(text=" ".join(row["text"] for row in rows),
                  confidence=round(sum(float(row["conf"]) for row in rows) / len(rows) / 100, 4))
             for rows in groups.values()]
    return dict(seconds=frame["seconds"], frame=frame["file"], lines=lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--engine", choices=["rapidocr", "tesseract"], default="rapidocr")
    args = parser.parse_args()
    engine = None if args.engine == "tesseract" else RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 2,
                              "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                              "Global.log_level": "error"})
    visited = set()
    while True:
        for directory in sorted(ROOT.glob("[0-9][0-9][0-9]-*")):
            index = directory / "frames" / "index.json"
            if not index.exists() or directory in visited:
                continue
            visited.add(directory)
            target = directory / "screen-text.json"
            if target.exists():
                continue
            if args.engine == "tesseract":
                with ThreadPoolExecutor(max_workers=4) as executor:
                    records = list(executor.map(lambda f: tesseract_frame(directory, f), json.loads(index.read_text())))
            else:
                records = []
                for frame in json.loads(index.read_text()):
                    result = engine(directory / "frames" / frame["file"])
                    records.append(dict(seconds=frame["seconds"], frame=frame["file"],
                        lines=[dict(text=text, confidence=round(float(score), 4))
                               for text, score in zip(result.txts or (), result.scores or ())
                               if score >= 0.70]))
            target.write_text(json.dumps(dict(method=f"{args.engine}; sampled frames; machine confidence filtering",
                                              frames=records), indent=2, ensure_ascii=False) + "\n")
            lines = ["Machine OCR of sampled frames; text and numbers may be wrong."]
            for record in records:
                lines.append(f"\n[{record['seconds']:.2f}s frame {record['frame']}]")
                lines.extend(line["text"] for line in record["lines"])
            (directory / "screen-text.txt").write_text("\n".join(lines) + "\n")
            print(directory.name + " OCR ready", flush=True)
        sources = [json.loads(p.read_text()) for p in ROOT.glob("*/source.json")]
        active = any(i["download_status"] in {"pending", "downloading", "downloaded"} for i in sources)
        missing_frames = any(i["download_status"] == "verified" and not
                             (ROOT / i["directory"] / "frames" / "index.json").exists() for i in sources)
        if not args.follow or (not active and not missing_frames):
            break
        time.sleep(10)


if __name__ == "__main__":
    main()
