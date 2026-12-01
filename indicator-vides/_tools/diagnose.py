"""Record public-page diagnostics for failed extractions without account access."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]


class Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title = ""
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            key = values.get("property") or values.get("name")
            if key in {"og:title", "og:description", "description"}:
                self.meta[key] = values.get("content", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, value: str) -> None:
        if self.in_title:
            self.title += value


def diagnose(path: Path) -> None:
    source = json.loads(path.read_text())
    if source["download_status"] != "failed":
        return
    result = dict(checked_at=datetime.now(timezone.utc).isoformat(), original_url=source["url"],
                  mode="public logged-out HTTP request; no account credentials or cookies")
    try:
        response = requests.get(source["url"], timeout=30)
        head = Head()
        head.feed(response.text)
        result.update(http_status=response.status_code, final_url=response.url,
                      title=head.title, meta=head.meta,
                      unavailable_phrase_present=any(phrase in response.text.lower() for phrase in
                          ["this content isn't available", "this content isn’t available", "content not found"]),
                      interpretation="HTTP success alone does not establish accessible video content; "
                                     "an extractor failure does not by itself establish deletion or privacy.")
    except requests.RequestException as error:
        result["error"] = str(error)
    (path.parent / "access-check.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"{source['index']:03d} public access check: {result.get('title', result.get('error', '?'))}", flush=True)


def main() -> None:
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(diagnose, sorted(ROOT.glob("*/source.json"))))


if __name__ == "__main__":
    main()
