"""Render manually authored review records; never infer a strategy from a title."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from guide_parts import GUIDES

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    for batch in sorted((ROOT / "_reviews").glob("*.json")):
        for review in json.loads(batch.read_text()):
            directory = next(ROOT.glob(f"{review['index']:03d}-*"))
            source_file = directory / "source.json"
            source = json.loads(source_file.read_text())
            if source["download_status"] != "verified":
                raise ValueError(f"Video {review['index']} is not verified")
            lines = [f"# {review['title']}", "",
                     f"Source: [{source['creator']}]({source['url']}). "
                     f"Downloaded duration: {source.get('duration', '?')} seconds. "
                     "The source is a lesson or demonstration, not independently verified performance evidence.", ""]
            for heading, content in review["sections"].items():
                lines.extend([f"## {heading}", "", content, ""])
            if review.get("guide"):
                lines.extend(["## Implementation and evaluation reference", "", GUIDES[review["guide"]], ""])
            lines.extend(["## Local evidence and reproducibility", "",
                          review["evidence"], "",
                          f"Reviewed using: {review['method']}.", "",
                          f"[Downloaded video]({source['media']['file']}) · "
                          "[Page description](video.description) · "
                          "[Timestamped machine transcript](transcript.txt) · "
                          "[Sampled frames](frames/contact-sheet.jpg) · "
                          f"[Metadata]({source.get('metadata_file', 'video.info.json')}) · [Integrity record](source.json)", "",
                          "Machine transcripts may misrecognize names, numbers, and music. "
                          "Settings and claims that could not be established are identified above. "
                          "Any implementation examples added in this writeup are research choices, "
                          "not extra rules attributed to the video.", ""])
            (directory / "writeup.md").write_text("\n".join(lines))
            source.update(writeup_status="complete",
                          reviewed_at=datetime.now(timezone.utc).isoformat(),
                          review_method=review["method"])
            temporary = source_file.with_suffix(".review.tmp")
            temporary.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
            temporary.replace(source_file)
            print(f"{review['index']:03d} writeup complete")


if __name__ == "__main__":
    main()
