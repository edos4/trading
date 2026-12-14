"""Ordered multi-source imports, manifests, Pine evidence and partial publication."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading

import pytest

from ai.providers.experiment_generation import GeneratedExperiment
from core.experiments.evidence import (EvidenceError, build_manifest, digest_manifest,
                                       experiment_evidence_digest, verify_manifest, write_manifest)
from core.experiments.findings import findings_hash, merge_findings
from core.experiments.imports import ImportCancelled, SourceImportService
from core.experiments.service import ExperimentService
from core.experiments.source_store import SourceStore
from core.experiments.source_urls import (SourceSubmissionError, parse_source, parse_source_submission,
                                          split_batch_text)
from core.experiments.store import Conflict, ExperimentStore
from core.test_experiment_imports import generated, specification

URL_A = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
URL_B = "https://www.youtube.com/watch?v=bbbbbbbbbbb"
URL_C = "https://www.youtube.com/watch?v=ccccccccccc"
URL_PINE = "https://www.tradingview.com/script/kCslacLV-Fair-Value-Gap-FVG-Filtered-Clean/"
# The preparer receives the validated fetch URL (host normalized by canonicalization).
FETCH_A = "https://youtube.com/watch?v=aaaaaaaaaaa"
FETCH_B = "https://youtube.com/watch?v=bbbbbbbbbbb"
FETCH_C = "https://youtube.com/watch?v=ccccccccccc"
TITLES = {FETCH_A: "Source A", FETCH_B: "Source B", FETCH_C: "Source C"}
OBSERVATIONS = {
    "Source A": [{"concept": "fact-1", "value": "entry above prior high", "status": "claim"},
                 {"concept": "fact-3", "value": "exit below EMA 20", "status": "claim"},
                 {"concept": "fact-5", "value": "risk one percent", "status": "claim"}],
    "Source B": [{"concept": "fact-2", "value": "ATR 14 filter", "status": "claim"},
                 {"concept": "fact-3", "value": "exit below EMA 20", "status": "claim"}],
    "Source C": [{"concept": "fact-4", "value": "session timezone New York", "status": "claim"}],
}
PINE_OBSERVATIONS = [{"concept": "fact-2", "value": "ATR 14 filter", "status": "default"},
                     {"concept": "fact-6", "value": "gap at least 0.55 ATR", "status": "default"}]
SCOPE = {"instrument": "SPY", "timeframe": "daily"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class VideoPreparer:
    def __init__(self, fail=()):
        self.calls: list[tuple[str | None, str]] = []
        self.fail = set(fail)

    def __call__(self, directory, url, cancelled, extra=None):
        self.calls.append((extra, url))
        if url in self.fail:
            raise ValueError("Fixture source download failed")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "frames").mkdir(exist_ok=True)
        media = directory / "video.mp4"
        media.write_bytes(b"media:" + url.encode())
        (directory / "video.description").write_text(f"Description for {url}")
        (directory / "transcript.txt").write_text("[1–3 s] fixture transcript")
        (directory / "frames/sample.jpg").write_bytes(b"image:" + url.encode())
        (directory / "frames/contact-sheet.jpg").write_bytes(b"sheet")
        frames = [{"file": "frames/sample.jpg", "review_file": "frames/sample.jpg", "seconds": 2.0}]
        for index, seconds in enumerate(extra or ()):
            name = f"frames/detail-{index:02d}.jpg"
            (directory / name).write_bytes(f"detail:{url}:{seconds}".encode())
            frames.append({"file": name, "review_file": name, "seconds": seconds})
        evidence = {"url": url, "title": TITLES.get(url, "Source"), "duration": 30.0,
                    "media": {"file": "video.mp4", "bytes": media.stat().st_size, "sha256": _sha(media)},
                    "description": (directory / "video.description").read_text(),
                    "transcript": {"segments": [{"start": 1, "end": 3, "text": "fixture"}]},
                    "frames": frames}
        (directory / "evidence.json").write_text(json.dumps(evidence))


class PinePreparer:
    def __init__(self):
        self.calls = 0

    def __call__(self, directory, item):
        self.calls += 1
        directory.mkdir(parents=True, exist_ok=True)
        code = "\n".join(f"// line {index}" for index in range(1, 21)) + "\n//@version=6"
        (directory / "source.pine").write_bytes(code.encode())
        metadata = {"url": item["canonical_url"], "publication_id": "PUB;" + "a" * 32,
                    "visibility": "open", "source_sha256": hashlib.sha256(code.encode()).hexdigest()}
        (directory / "metadata.json").write_bytes(json.dumps(metadata).encode())
        observations = [{**observation, "scope": dict(SCOPE),
                         "citation": {"artifact": "source.pine", "locator": {"lines": [1, 20]}}}
                        for observation in PINE_OBSERVATIONS]
        (directory / "findings.json").write_bytes(json.dumps({"schema": 1, "observations": observations}).encode())
        return {"state": "ready", "stage": "pine-ready", "message": "Pine source verified",
                "observations": observations, "gaps": [], "metadata": metadata}


class MultiGenerator:
    def __init__(self):
        self.multi_calls = 0
        self.ledger = None

    def available(self):
        return True

    def analyzer_ready(self):
        return True

    def draft_writeup(self, directory, evidence, cancelled):
        return {"draft": f"Draft for {evidence['title']}", "version": "fixture"}

    def generate(self, directory, evidence, *, draft, cancelled):
        observations = [{**item, "scope": dict(SCOPE),
                         "citation": {"artifact": "video-analysis.md", "locator": {"seconds": 2}}}
                        for item in OBSERVATIONS.get(evidence["title"], [])]
        result = generated(observations=observations)
        return result, {"requested_model": "fixture"}

    def generate_multi(self, directory, members, *, ledger, cancelled):
        self.multi_calls += 1
        self.ledger = ledger
        result = GeneratedExperiment.model_validate({**generated().model_dump(),
                                                     "observations": []})
        return result, {"provider": "fixture", "members": [m["member_id"] for m in members]}


def build(tmp_path, *, fail=()):
    store = ExperimentStore(tmp_path)
    videos, pine, generator = VideoPreparer(fail=fail), PinePreparer(), MultiGenerator()
    imports = SourceImportService(store, generator=generator, preparer=videos, script_preparer=pine)
    return store, imports, videos, pine, generator


def test_list_and_typed_submission_rules():
    specs = parse_source_submission({"urls": ' https://youtu.be/abc123 , '
                                     '"https://www.youtube.com/watch?v=abc123&t=9",, '
                                     'https://tradingview.com/script/kCslacLV-X/ , '
                                     'https://www.youtube.com/watch?v=abc123'})
    assert [spec.kind for spec in specs] == ["video", "pine"]
    assert specs[0].identity == "youtube:abc123"
    assert specs[1].identity == "pine:kCslacLV"
    # The first submitted order wins for a duplicate identity.
    assert specs[0].submitted == "https://youtu.be/abc123"
    assert parse_source_submission({"url": "https://youtu.be/abc123,def"})[0].identity == "youtube:abc123,def"
    with pytest.raises(ValueError):
        parse_source_submission({"url": "https://youtu.be/a", "urls": "https://youtu.be/b"})
    with pytest.raises(ValueError):
        parse_source_submission({"urls": " , , "})
    with pytest.raises(ValueError):
        parse_source_submission({"urls": 'https://youtu.be/a,"https://youtu.be/b'})
    with pytest.raises(SourceSubmissionError) as caught:
        parse_source_submission({"urls": "https://youtu.be/a, https://tradingview.com/chart/x/, nonsense"})
    assert [error["slot"] for error in caught.value.errors] == [2, 3]
    assert len(caught.value.errors) == 2
    for bad in ("https://eviltradingview.com/script/abc123/", "https://www.tradingview.com/chart/x/",
                "https://www.tradingview.com/script/abc/"):
        with pytest.raises((ValueError, SourceSubmissionError)):
            parse_source_submission({"urls": bad})
    for slot, value in ((".", "https://youtu.be/abc123"), ("https://youtu.be/abc123?t=30", "https://youtu.be/abc123")):
        assert parse_source(value).identity == "youtube:abc123"
    assert parse_source("https://youtu.be/abc123?t=30").locators == {"start": 30}
    assert len(parse_source_submission({"urls": [f"https://youtu.be/v{index:010d}" for index in range(8)]})) == 8
    with pytest.raises(ValueError):
        parse_source_submission({"urls": [f"https://youtu.be/v{index:010d}" for index in range(9)]})


def test_pasted_column_of_links_is_accepted():
    text = ("- https://youtu.be/aaaaaaaaaaa\n"
            "2) <https://www.youtube.com/watch?v=bbbbbbbbbbb>\n"
            "https://tradingview.com/script/kCslacLV-Fair-Value-Gap-FVG-Filtered-Clean/;\n"
            "\u200bhttps://youtu.be/ccccccccccc\t")
    specs = parse_source_submission({"urls": text})
    assert [spec.identity for spec in specs] == ["youtube:aaaaaaaaaaa", "youtube:bbbbbbbbbbb",
                                                 "pine:kCslacLV", "youtube:ccccccccccc"]
    assert [spec.slot for spec in specs] == [1, 2, 3, 4]
    # A quoted entry keeps delimiter characters that belong to the link.
    assert parse_source_submission({"urls": 'https://youtu.be/a,"https://youtu.be/b,t=9"'})[1].identity \
        == "youtube:b,t=9"
    # Blank lines separate folders; a single group is still one submission.
    assert split_batch_text("https://youtu.be/a\n\nhttps://youtu.be/b\n\n\n") == \
        ["https://youtu.be/a", "https://youtu.be/b"]
    assert split_batch_text("https://youtu.be/a\nhttps://youtu.be/b") == ["https://youtu.be/a\nhttps://youtu.be/b"]
    # Whitespace inside a link is still refused, with the slot named.
    with pytest.raises(SourceSubmissionError) as caught:
        parse_source_submission({"urls": "https://youtu.be/a b"})
    assert caught.value.errors[0]["slot"] == 1


def test_resubmitting_known_sources_can_reuse_the_existing_folder(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path)
    first = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    prepared = len(videos.calls)
    again = imports.submit({"urls": [URL_A], "reuse": True}, background=False)
    assert again["id"] == first["id"]
    assert again["reused_only"] is True
    assert [item["identity"] for item in again["reused"]] == ["youtube:aaaaaaaaaaa"]
    # Default stays "add a new copy": re-adding regenerates on purpose.
    copied = imports.submit({"urls": [URL_A]}, background=False)
    assert copied["id"] != first["id"]
    # Only the genuinely new link is prepared again, and reuse follows the newest copy.
    mixed = imports.submit({"urls": [URL_A, URL_C], "reuse": True}, background=False)
    assert mixed["id"] != first["id"]
    assert [row["identity"] for row in imports.jobs.get(mixed["id"])["sources"]] == ["youtube:ccccccccccc"]
    assert mixed["reused"] == [{"identity": "youtube:aaaaaaaaaaa", "import_id": copied["id"],
                                "member_id": "s01", "state": "published"}]
    assert len(videos.calls) == prepared + 2  # the intentional re-add, then the new C link
    assert store is not None and pine.calls == 0


def test_members_of_one_folder_prepare_concurrently(tmp_path, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "experiments_import_concurrency", 2, raising=False)
    store = ExperimentStore(tmp_path)
    barrier = threading.Barrier(2, timeout=10)

    def preparer(directory, url, cancelled, extra=None):
        barrier.wait()  # only two simultaneous members can satisfy this
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "frames").mkdir(exist_ok=True)
        media = directory / "video.mp4"
        media.write_bytes(b"media:" + url.encode())
        (directory / "video.description").write_text(f"Description for {url}")
        (directory / "transcript.txt").write_text("fixture")
        (directory / "frames/sample.jpg").write_bytes(b"image")
        (directory / "frames/contact-sheet.jpg").write_bytes(b"sheet")
        frames = [{"file": "frames/sample.jpg", "review_file": "frames/sample.jpg", "seconds": 2.0}]
        evidence = {"url": url, "title": TITLES.get(url, "Source"), "duration": 30.0,
                    "media": {"file": "video.mp4", "bytes": media.stat().st_size, "sha256": _sha(media)},
                    "description": "", "transcript": {"segments": []}, "frames": frames}
        (directory / "evidence.json").write_text(json.dumps(evidence))

    imports = SourceImportService(store, generator=MultiGenerator(), preparer=preparer)
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert job["state"] == "completed", job
    assert [member["member_id"] for member in job["sources"]] == ["s01", "s02"]


def test_import_slots_allow_more_than_one_job(tmp_path, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "experiments_import_slots", 2, raising=False)
    imports = SourceImportService(ExperimentStore(tmp_path), generator=MultiGenerator(),
                                  preparer=VideoPreparer())
    second, release = threading.Event(), threading.Event()

    def hold_second_slot():
        with imports._worker_slot(threading.Event()):
            second.set()
            assert release.wait(5)

    with imports._worker_slot(threading.Event()):
        threading.Thread(target=hold_second_slot, daemon=True).start()
        assert second.wait(5)  # two folders run at once with slots=2
        cancelled = threading.Event()
        threading.Timer(0.2, cancelled.set).start()
        with pytest.raises(ImportCancelled):  # the third folder waits for a slot
            with imports._worker_slot(cancelled):
                raise AssertionError("a third slot was granted")
        release.set()


def test_mixed_submission_publishes_one_folder_and_merges_findings(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_A, URL_B, URL_A, URL_C, URL_PINE]}, background=False)
    assert job["state"] == "completed", job
    assert job["coverage"] == "full" and job["source_id"] == job["id"]
    assert [(item["member_id"], item["kind"]) for item in job["sources"]] == [
        ("s01", "video"), ("s02", "video"), ("s03", "video"), ("s04", "pine")]
    assert len(imports.jobs.sources()) == 1
    source = imports.jobs.sources()[0]
    assert source["coverage"] == "full"
    assert len(source["sources"]) == 4
    ledger = json.loads((imports.jobs.directory(job["id"]) / "findings.json").read_text())
    assert [finding["concept"] for finding in ledger["findings"]] == [
        "fact-1", "fact-2", "fact-3", "fact-4", "fact-5", "fact-6"]
    fact_three = next(finding for finding in ledger["findings"] if finding["concept"] == "fact-3")
    assert {citation["member_id"] for citation in fact_three["citations"]} == {"s01", "s02"}
    fact_two = next(finding for finding in ledger["findings"] if finding["concept"] == "fact-2")
    assert {citation["member_id"] for citation in fact_two["citations"]} == {"s02", "s04"}
    writeup = source["writeup"]
    assert writeup.count("### ") == 6
    assert "Raw Video Analyzer output" not in writeup
    assert "Draft for Source A" not in writeup
    assert source["findings_sha256"] == findings_hash(ledger)
    assert (imports.jobs.directory(job["id"]) / "writeup.md").is_file()
    assert (imports.jobs.directory(job["id"]) / "33ai-integration.md").is_file()
    assert pine.calls == 1 and generator.multi_calls == 1
    assert source["rule_spec"] is not None and source["availability"] == "ready"
    # No replay run is created by submission or publication.
    assert store.listing() == []


def test_pine_only_submission_skips_every_video_step(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_PINE]}, background=False)
    assert job["state"] == "completed", job
    assert videos.calls == [] and pine.calls == 1
    assert [item["kind"] for item in job["sources"]] == ["pine"]
    assert generator.multi_calls == 1


def test_partial_publication_retries_same_ids_and_blocks_replay(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path, fail={FETCH_B})
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert job["state"] == "awaiting_partial_decision"
    assert job["ready_count"] == 1 and job["sources"][1]["state"] == "failed"
    first_attempt, revision = job["attempt"], job["progress_revision"]
    member_ids = [item["member_id"] for item in job["sources"]]
    # Retry keeps the same parent/member IDs and does not refetch the ready member.
    calls_before = list(videos.calls)
    retried = imports.retry(job["id"], background=False)
    assert retried["state"] == "awaiting_partial_decision"
    assert [item["member_id"] for item in retried["sources"]] == member_ids
    assert retried["attempt"] == first_attempt + 1
    assert [url for _, url in videos.calls[len(calls_before):]] == [FETCH_B]
    # Explicit partial publication pins the displayed attempt/revision.
    published = imports.publish_partial(job["id"], attempt=retried["attempt"],
                                        progress_revision=retried["progress_revision"], background=False)
    assert published["state"] == "completed" and published["coverage"] == "partial"
    source = imports.jobs.sources()[0]
    assert source["coverage"] == "partial"
    assert source["rule_spec"] is None and source["availability"] == "blocked"
    assert "Partial publication" in source["blocker"]
    assert [member["member_id"] for member in source["sources"]] == member_ids
    assert any(member["outcome"] == "omitted" for member in source["sources"])
    with pytest.raises(Conflict):
        imports.retry(job["id"], background=False)
    with pytest.raises(Conflict):
        imports.publish_partial(job["id"], attempt=retried["attempt"],
                                progress_revision=retried["progress_revision"], background=False)


def test_manifest_tamper_and_stale_worker_fence(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    root = imports.jobs.directory(job["id"])
    manifest = json.loads((root / "evidence/s01/manifest.json").read_text())
    assert digest_manifest(manifest) == job["sources"][0]["manifest_sha256"]
    verify_manifest(root / "evidence/s01", manifest)
    (root / "evidence/s01/video.mp4").write_bytes(b"tampered")
    with pytest.raises(EvidenceError):
        verify_manifest(root / "evidence/s01", manifest)
    before = experiment_evidence_digest(job["sources"])
    assert before == before
    fresh = imports.jobs.create_many(parse_source_submission({"url": URL_A}))
    attempt = imports.jobs.claim(fresh["id"])
    assert attempt == 1
    assert imports.jobs.item_update(fresh["id"], "s01", attempt=1, state="ready",
                                    stage="evidence-ready", message="ok")
    with store.connect() as con:
        con.execute("UPDATE source_imports SET lease_until=0 WHERE id=?", (fresh["id"],))
    assert not imports.jobs.item_update(fresh["id"], "s01", attempt=1, state="ready",
                                         stage="evidence-ready", message="stale")


def test_store_migrates_twice_without_changing_legacy_rows(tmp_path):
    store = ExperimentStore(tmp_path)
    with store.connect() as con:
        con.execute("""CREATE TABLE source_imports (
            id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, state TEXT NOT NULL, stage TEXT NOT NULL,
            message TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, lease_until REAL NOT NULL,
            attempt INTEGER NOT NULL, source_id TEXT, error TEXT)""")
        con.execute("INSERT INTO source_imports VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    ("url-legacy", "https://youtu.be/abc123", "preparing", "transcribing",
                     "Legacy job", 10.0, 11.0, 12.0, 3, None, None))
    first = SourceStore(store)
    row = first.get("url-legacy")
    assert row["attempt"] == 3 and row["lease_until"] == 12.0
    assert row["sources"][0]["member_id"] == "s01" and row["sources"][0]["layout"] == "flat"
    second = SourceStore(store)
    assert second.get("url-legacy")["sources"] == row["sources"]
    assert second.listing()[0]["attempt"] == 3


def test_merge_findings_preserves_conflicts_and_defaults():
    members = [
        {"member_id": "s01", "ordinal": 1, "kind": "video", "outcome": "usable", "identity": "v1",
         "url": URL_A, "manifest_sha256": "a" * 64, "observations": [
             {"concept": "ema period", "scope": SCOPE, "value": 20, "status": "claim",
              "citation": {"artifact": "video-analysis.md", "locator": {"seconds": 2}}}]},
        {"member_id": "s02", "ordinal": 2, "kind": "video", "outcome": "usable", "identity": "v2",
         "url": URL_B, "manifest_sha256": "b" * 64, "observations": [
             {"concept": "ema period", "scope": SCOPE, "value": 50, "status": "claim",
              "citation": {"artifact": "video-analysis.md", "locator": {"seconds": 4}}}]},
        {"member_id": "s03", "ordinal": 3, "kind": "pine", "outcome": "usable", "identity": "p1",
         "url": URL_PINE, "manifest_sha256": "c" * 64, "observations": [
             {"concept": "ema period", "scope": SCOPE, "value": 20, "status": "default",
              "citation": {"artifact": "source.pine", "locator": {"lines": [1, 2]}}}]},
    ]
    ledger = merge_findings(members)
    # A code default and a distinct claimed value stay distinguishable, not conflicting.
    assert [finding["status"] for finding in ledger["findings"]] == ["default", "claim"]
    assert [finding["value"] for finding in ledger["findings"]] == [20, 50]
    assert ledger["conflicts"] == []
    incompatible = [dict(member) for member in members[:2]]
    conflict = merge_findings(incompatible)
    assert conflict["findings"] == [] and len(conflict["conflicts"]) == 1
    assert len(conflict["conflicts"][0]["alternatives"]) == 2


def test_tradingview_snapshot_preserves_exact_bytes_and_lines(tmp_path):
    from scripts.experiment_tradingview import SnapshotProvider, prepare_script, derive_pine_findings

    code = ("//@version=6\r\nindicator(\"FVG\", overlay=true)\r\n"
            "minGap = input.float(0.55, \"Min gap ratio\", defval=0.55)\r\n"
            "atr = ta.atr(14)\r\n"
            "bullGap = low[0] - high[2]\r\n"
            "bearGap = low[2] - high[0]\r\n"
            "gapOk = bullGap > syminfo.mintick * 0\r\n"
            "htf = request.security(syminfo.tickerid, \"60\", close, lookahead=barmerge.lookahead_off)")
    snapshot = {"visibility": "open", "publication_id": "PUB;" + "b" * 32, "revision": 2,
                "title": "FVG", "author": "Aleksin_Aleksandar", "pine": code,
                "acquisition": "snapshot", "verification": "verified"}
    directory = tmp_path / "pine"
    item = {"canonical_url": URL_PINE, "identity": "pine:kCslacLV"}
    result = prepare_script(directory, item, snapshot=snapshot)
    assert result["state"] == "ready" and result["metadata"]["language_version"] == 6
    assert (directory / "source.pine").read_bytes() == code.encode()
    assert result["metadata"]["source_sha256"] == hashlib.sha256(code.encode()).hexdigest()
    concepts = [observation["concept"] for observation in result["observations"]]
    assert "Bullish Gap Formula" in concepts and "Bearish Gap Formula" in concepts
    assert any("Lookahead" == concept for concept in concepts)
    assert all(observation["citation"]["locator"]["lines"][0] >= 1 for observation in result["observations"])
    empty = tmp_path / "empty"
    limited = prepare_script(empty, item, provider=SnapshotProvider({"visibility": "protected", "pine": ""}))
    assert limited["state"] == "limited" and limited["metadata"]["visibility"] == "protected"
    assert not (empty / "source.pine").exists()
    assert "Pine source unavailable" in limited["gaps"][0]


def test_missing_exports_repair_from_committed_payload(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_A, URL_PINE]}, background=False)
    assert job["state"] == "completed"
    root = imports.jobs.directory(job["id"])
    source = imports.jobs.sources()[0]
    (root / "writeup.md").unlink()
    (root / "33ai-integration.md").write_text("tampered")
    imports.detail(job["id"])
    assert (root / "writeup.md").read_text() == source["writeup"]
    assert (root / "33ai-integration.md").read_text() == source["plan"]
    assert hashlib.sha256((root / "writeup.md").read_bytes()).hexdigest() == source["writeup_sha256"]


def test_source_detail_and_frozen_batch_keep_member_provenance(tmp_path):
    from core.experiments.contracts import BatchRequest
    from core.test_experiments import bars

    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_A, URL_PINE]}, background=False)
    service = ExperimentService(store, enumerate_symbols=lambda *_: ["SPY"], loader=lambda *_: bars())
    service._imports = imports
    published = imports.jobs.sources()[0]
    detail = service.source(job["id"])
    assert [member["member_id"] for member in detail["sources"]] == ["s01", "s02"]
    assert detail["evidence_sha256"] == published["evidence_sha256"]
    assert detail["findings_sha256"] == published["findings_sha256"]
    workspace = service.open_workspace(job["id"])
    seed = store.revision(workspace.source_id, workspace.draft_id)
    assert seed.pins.evidence_sha256 == published["evidence_sha256"]
    assert seed.pins.findings_sha256 == published["findings_sha256"]
    assert seed.pins.writeup_sha256 == published["writeup_sha256"]
    request = BatchRequest(start_date="2021-06-01", end_date="2021-11-30", source_ids=[job["id"]],
                           position_notional=1000, idempotency_key="multi-frozen")
    batch = service.submit(request, background=False)
    assert batch["state"] == "completed"
    frozen = next(source for source in batch["sources"] if source["id"] == job["id"])
    assert [member["member_id"] for member in frozen["sources"]] == ["s01", "s02"]
    assert frozen["writeup_sha256"] == published["writeup_sha256"]
    assert frozen["findings_sha256"] == published["findings_sha256"]
    exported = service.detail(batch["id"], job["id"])
    assert [member["member_id"] for member in exported["source"]["sources"]] == ["s01", "s02"]


def test_corrupt_derived_artifact_rebuilds_without_redownloading_intact_media(tmp_path):
    store, imports, videos, pine, generator = build(tmp_path, fail={FETCH_B})
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert job["state"] == "awaiting_partial_decision"
    root = imports.jobs.directory(job["id"])
    corrupt = root / "evidence/s01/frames/sample.jpg"
    corrupt.write_bytes(b"corrupt derived frame")
    before = [url for _, url in videos.calls].count(FETCH_A)
    retried = imports.retry(job["id"], background=False)
    assert retried["state"] == "awaiting_partial_decision"
    assert retried["sources"][0]["state"] == "ready"
    # Only the corrupt member is reprocessed; the failed one is retried as usual.
    assert [url for _, url in videos.calls].count(FETCH_A) == before + 1
    assert corrupt.read_bytes() == b"image:" + FETCH_A.encode()
    manifest = json.loads((root / "evidence/s01/manifest.json").read_text())
    verify_manifest(root / "evidence/s01", manifest)


def test_analyzer_and_pine_observations_reject_bad_locators(tmp_path):
    from core.experiments.observations import normalize_analyzer, normalize_pine

    member = {"member_id": "s01", "url": URL_A}
    member_dir = tmp_path / "s01"
    (member_dir / "frames").mkdir(parents=True)
    (member_dir / "video-analysis.md").write_text("draft")
    (member_dir / "source.pine").write_bytes(b"// one\n// two\n// three")
    (member_dir / "evidence.json").write_text(json.dumps({"duration": 10.0}))
    (member_dir / "frames/index.json").write_text(json.dumps([
        {"frame_id": "f0", "decoded_seconds": 2.0, "seconds": 2.0}]))
    (member_dir / "findings.json").write_text(json.dumps({
        "analyzer_observations": [
            {"chapter": "Ch", "start_time": 1, "end_time": 3,
             "frames": [{"frame_id": "f0", "seconds": 2.0}],
             "segments": [{"start": 1.0, "end": 3.0, "text": "hello"}], "text": "ok"},
            {"frames": [{"frame_id": "f9", "seconds": 2.0}], "text": "unknown frame"},
            {"frames": [{"frame_id": "f0", "seconds": 50.0}], "text": "outside duration"},
            {"segments": [{"start": 5.0, "end": 3.0, "text": "reversed"}], "text": "bad range"}],
        "observations": [
            {"concept": "fact", "value": 1, "citation": {"artifact": "source.pine",
                                                          "locator": {"lines": [1, 2]}}},
            {"concept": "fact", "value": 2, "citation": {"artifact": "source.pine",
                                                          "locator": {"lines": [2, 99]}}}]}))
    typed, gaps = normalize_analyzer(member, member_dir)
    assert len(typed) == 1 and typed[0]["frames"][0]["frame_id"] == "f0"
    assert typed[0]["citation"]["artifact_sha256"] == hashlib.sha256(b"draft").hexdigest()
    assert len([gap for gap in gaps if "committed frame index" in gap or "duration" in gap or "reversed" in gap]) == 3
    pine, pine_gaps = normalize_pine(member, member_dir)
    assert len(pine) == 1 and pine[0]["value"] == 1
    assert pine[0]["citation"]["locator"] == {"lines": [1, 2]}
    assert pine_gaps == ["Pine observation 2 line range does not resolve in source.pine"]


def test_writer_citation_to_uncommitted_artifact_blocks_publication(tmp_path):
    class BadWriter(MultiGenerator):
        def generate_multi(self, directory, members, *, ledger, cancelled):
            result, provenance = super().generate_multi(directory, members, ledger=ledger, cancelled=cancelled)
            return result.model_copy(update={"observations": [
                {"concept": "invented", "value": 1,
                 "citation": {"member_id": "s01", "artifact": "missing.md", "locator": {"lines": [1, 2]}}}]}
            ), provenance

    store = ExperimentStore(tmp_path)
    imports = SourceImportService(store, generator=BadWriter(), preparer=VideoPreparer(),
                                  script_preparer=PinePreparer())
    job = imports.submit({"urls": [URL_A, URL_PINE]}, background=False)
    assert job["state"] == "blocked"
    assert "was not committed" in job["message"]
    assert imports.jobs.sources() == ()
    assert (imports.jobs.directory(job["id"]) / "evidence/s01/manifest.json").is_file()


def test_concurrent_partial_publish_has_exactly_one_winner(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store, imports, videos, pine, generator = build(tmp_path, fail={FETCH_B})
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert job["state"] == "awaiting_partial_decision"
    attempt, revision = job["attempt"], job["progress_revision"]

    def publish():
        try:
            return imports.publish_partial(job["id"], attempt=attempt,
                                           progress_revision=revision, background=False)["state"]
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: publish(), range(2)))
    assert sorted(outcomes) == ["completed", "conflict"]
    assert len(imports.jobs.sources()) == 1
    assert imports.jobs.get(job["id"])["state"] == "completed"


def test_duplicate_finish_and_zero_success_publication_are_rejected(tmp_path):
    store = ExperimentStore(tmp_path)
    jobs = SourceStore(store)
    job = jobs.create_many(parse_source_submission({"url": URL_A}))
    attempt = jobs.claim(job["id"])
    source = {"id": job["id"], "availability": "ready"}
    assert jobs.finish(job["id"], source, attempt=attempt) is True
    assert jobs.finish(job["id"], source, attempt=attempt) is False
    assert len(jobs.sources()) == 1

    store2, imports, videos, pine, generator = build(tmp_path / "zero", fail={FETCH_A, FETCH_B})
    blocked = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert blocked["state"] == "blocked"
    with pytest.raises(Conflict):
        imports.publish_partial(blocked["id"], attempt=blocked["attempt"],
                                progress_revision=blocked["progress_revision"], background=False)
    assert imports.jobs.sources() == ()


def test_cancel_during_extra_frame_pass_retains_evidence_and_spends_one_pass(tmp_path):
    calls: list[list[float] | None] = []
    imports = None

    class CancelOnExtra(VideoPreparer):
        def __call__(self, directory, url, cancelled, extra=None):
            calls.append(list(extra) if extra else None)
            if extra:
                imports.jobs.cancel(directory.name)
                raise ImportCancelled()
            super().__call__(directory, url, cancelled, extra)

    class ExtraGenerator(MultiGenerator):
        def generate(self, directory, evidence, *, draft, cancelled):
            self.multi_calls += 1
            return (generated(frame_requests=[3.0], source_complete=False, rule_spec=None),
                    {"requested_model": "fixture"})

    store = ExperimentStore(tmp_path)
    imports = SourceImportService(store, generator=ExtraGenerator(), preparer=CancelOnExtra())
    job = imports.submit({"urls": [URL_A]}, background=False)
    assert job["state"] == "cancelled" and job["files"]
    assert calls == [None, [3.0]]
    assert not imports.jobs.sources()
    marker = json.loads((imports.jobs.directory(job["id"]) / "additional-frames.json").read_text())
    assert marker["passes"] == 1
    imports._generator = MultiGenerator()
    retried = imports.retry(job["id"], background=False)
    assert retried["state"] == "completed"
    # The one persisted follow-up allowance is never spent twice.
    assert [call for call in calls if call] == [[3.0]]


def test_competing_retries_advance_the_attempt_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store, imports, videos, pine, generator = build(tmp_path, fail={FETCH_B})
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    attempt = job["attempt"]

    def retry():
        try:
            return imports.jobs.retry(job["id"])["attempt"]
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: retry(), range(2)))
    assert sorted(map(str, outcomes)) == sorted([str(attempt + 1), "conflict"])
    assert imports.jobs.get(job["id"])["attempt"] == attempt + 1


def test_frozen_media_is_hidden_after_tamper_or_deletion(tmp_path):
    from core.experiments.contracts import BatchRequest
    from core.test_experiments import bars

    store, imports, videos, pine, generator = build(tmp_path)
    job = imports.submit({"urls": [URL_A, URL_PINE]}, background=False)
    service = ExperimentService(store, enumerate_symbols=lambda *_: ["SPY"], loader=lambda *_: bars())
    service._imports = imports
    batch = service.submit(BatchRequest(start_date="2021-06-01", end_date="2021-11-30",
                                        source_ids=[job["id"]], position_notional=1000,
                                        idempotency_key="multi-media"), background=False)
    detail = service.detail(batch["id"], job["id"])
    assert detail["source"]["media_available"] is True and detail["source"]["video_url"]
    recorded = next(member["media"] for member in detail["source"]["sources"] if member.get("media"))
    media_path = imports.jobs.directory(job["id"]) / "evidence/s01" / recorded["path"]
    media_path.write_bytes(b"tampered")
    tampered = service.detail(batch["id"], job["id"])
    assert tampered["source"]["media_available"] is False and tampered["source"]["video_url"] is None
    assert tampered["source"]["writeup"] == detail["source"]["writeup"]
    media_path.write_bytes(b"media:" + FETCH_A.encode())
    assert service.detail(batch["id"], job["id"])["source"]["media_available"] is True
    import shutil
    shutil.rmtree(imports.jobs.directory(job["id"]))
    missing = service.detail(batch["id"], job["id"])
    assert missing["source"]["media_available"] is False and missing["source"]["writeup"]


def test_authorized_pine_snapshot_unblocks_a_pine_only_job(tmp_path):
    code = ("//@version=6\nindicator(\"Snapshot study\")\n"
            "ratio = input.float(0.55, \"Ratio\", defval=0.55)\n"
            "atr = ta.atr(14)\n")
    store = ExperimentStore(tmp_path)
    imports = SourceImportService(store, generator=MultiGenerator())  # no live provider
    job = imports.submit({"urls": [URL_PINE]}, background=False)
    assert job["state"] == "blocked"
    attached = imports.attach_snapshot(job["id"], "s01", {
        "pine": code, "publication_id": "PUB;" + "b" * 32,
        "visibility": "open", "verification": "verified"})
    assert attached["attached"] and attached["byte_length"] == len(code.encode())
    completed = imports.retry(job["id"], background=False)
    assert completed["state"] == "completed" and completed["coverage"] == "full"
    directory = imports.jobs.directory(job["id"])
    assert (directory / "evidence/s01/source.pine").read_bytes() == code.encode()
    metadata = json.loads((directory / "evidence/s01/metadata.json").read_text())
    assert metadata["acquisition"] == "snapshot" and metadata["visibility"] == "open"
    assert imports.jobs.sources()[0]["availability"] == "ready"


def test_member_manifest_is_deterministic_and_excludes_documents(tmp_path):
    root = tmp_path / "evidence"
    root.mkdir()
    (root / "video.mp4").write_bytes(b"media")
    (root / "video.description").write_text("caption")
    (root / "transcript.txt").write_text("transcript")
    (root / "video-analysis.md").write_text("draft")
    (root / "findings.json").write_text("{}")
    manifest = build_manifest(member_id="s01", kind="video", identity="youtube:a",
                              canonical_url=URL_A, member_dir=root,
                              files=[root / name for name in ("video.mp4", "video.description",
                                                              "transcript.txt", "video-analysis.md",
                                                              "findings.json")])
    assert manifest["missing_roles"] == []
    name, sha = write_manifest(root, manifest)
    assert name == "manifest.json" and sha == digest_manifest(json.loads((root / name).read_text()))
    assert not any("writeup" in entry["path"] or "33ai" in entry["path"] for entry in manifest["artifacts"])


def test_multi_source_prompt_fits_the_provider_context_without_silent_loss():
    from ai.providers.experiment_generation import ExperimentGenerator

    generator = ExperimentGenerator()
    source = {"member_id": "s01", "kind": "video", "title": "A source", "description": "x" * 5000,
              "transcript": {"segments": [{"start": float(index), "text": "word " * 40}
                                          for index in range(400)]},
              "draft": "d" * 20000, "observations": [{"concept": "rule", "value": 1}] * 40}
    payload = {"sources": [source], "findings": [{"id": "f001", "concept": "rule", "value": 1}],
               "conflicts": [], "gaps": []}
    budget = len(json.dumps(payload, ensure_ascii=False)) // 3
    trimmed = generator._fit_sources(payload, budget)
    assert len(json.dumps(payload, ensure_ascii=False)) <= budget
    assert payload["findings"] == [{"id": "f001", "concept": "rule", "value": 1}]
    assert trimmed["s01"]["transcript_segments_omitted"] > 0
    assert trimmed["s01"]["draft_chars_omitted"] > 0
    # The cut is disclosed in the evidence itself, never purely dropped.
    assert "omitted to fit the generation context" in payload["sources"][0]["transcript"]["truncated"]
    assert "truncated at" in payload["sources"][0]["draft"]

    class Fitting(ExperimentGenerator):
        def available(self):
            return True

    fitting = Fitting()
    fitting.context_chars = 2000
    with pytest.raises(ValueError, match="was not silently truncated"):
        fitting.generate_multi(Path("."), [{"member_id": "s01", "artifact_dir": ".", "kind": "video"}],
                               ledger={"findings": [], "conflicts": [], "gaps": []})


def test_synthesis_failure_keeps_members_ready_so_retry_is_cheap(tmp_path):


    class BrokenWriter(MultiGenerator):
        def generate_multi(self, directory, members, *, ledger, cancelled):
            raise ValueError("Generated observation cites an unknown source member")

    store = ExperimentStore(tmp_path)
    videos, pine = VideoPreparer(), PinePreparer()
    imports = SourceImportService(store, generator=BrokenWriter(), preparer=videos, script_preparer=pine)
    job = imports.submit({"urls": [URL_A, URL_B]}, background=False)
    assert job["state"] == "blocked"
    # The failure is in synthesis, not in a member: every member stays ready.
    assert [source["state"] for source in imports.jobs.get(job["id"])["sources"]] == ["ready", "ready"]

    before = [url for _, url in videos.calls].count(FETCH_A)
    retried = imports.retry(job["id"], background=False)
    # A retry re-synthesizes from committed evidence; no member is re-fetched.
    assert retried["state"] == "blocked"
    assert [url for _, url in videos.calls].count(FETCH_A) == before
