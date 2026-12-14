"""URL generation, causal rule compilation and durable import lifecycle checks."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from ai.providers.experiment_generation import ExperimentGenerator, GeneratedExperiment
from core.experiments import rules
from core.experiments.catalog import catalog
from core.experiments.contracts import BatchRequest
from core.experiments.imports import SourceImportService
from core.experiments.service import ExperimentService
from core.experiments.source_store import SourceStore
from core.experiments.source_urls import canonical_video_url, check_public_fetch
from core.experiments.store import ExperimentStore
from core.test_experiments import bars

URL = "https://www.youtube.com/watch?v=experiment-test-video"


def specification() -> dict:
    return {"version":1, "timeframe":"daily", "execution":"next-session-open",
            "sizing":"independent-fixed-notional", "markets":["us", "ph"], "symbols":[],
            "features":[{"name":"fast", "kind":"sma", "price":"close", "period":2, "lag":0},
                        {"name":"slow", "kind":"sma", "price":"close", "period":3, "lag":0}],
            "variants":[{"name":"two-three", "side":"long",
                         "entry":{"op":"cross_above", "left":"fast", "right":"slow"},
                         "exit":{"op":"cross_below", "left":"fast", "right":"slow"},
                         "evidence":"At 2 seconds the source defines the SMA2/3 cross-up entry and cross-down exit."}],
            "source_evidence":"At 1–3 seconds the source explicitly uses daily equity candles and SMA2/SMA3 closes."}


def generated(**changes) -> GeneratedExperiment:
    writeup = "\n\n".join(f"## {heading}\n\n" +
                          "The source explicitly compares completed daily SMA2 and SMA3 values, "
                          "enters on an upward cross and exits on a downward cross. " * 4
                          for heading in ("What it does", "How to reproduce it", "Exact settings and source evidence",
                                          "Missing rules and limitations", "Evaluation"))
    plan = "\n\n".join(f"## {heading}\n\n" +
                       "Freeze the daily close rules, source evidence and history before causal next-open replay. " * 4
                       for heading in ("Experiment overview", "Rules and inputs", "Proposed integration",
                                       "Data handling", "Results and validation", "Gaps before implementation"))
    return GeneratedExperiment.model_validate({"title":"Daily moving-average experiment", "overview":"A complete daily-equity SMA crossover source example.",
                 "writeup":writeup, "plan":plan, "is_trading":True, "source_complete":True,
                 "source_timeframe":"daily", "missing_rules":[], "unsupported_requirements":[],
                 "contradictions":[], "rule_spec":specification(), "frame_requests":[], **changes})


def preparer(directory, url, cancelled, extra=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "frames").mkdir(exist_ok=True)
    (directory / "video.mp4").write_bytes(b"test-only media; decoder is replaced by the preparation fixture")
    (directory / "video.description").write_text("Daily equities. SMA2/3 close cross-up entry, cross-down exit.")
    (directory / "transcript.txt").write_text("[1–3 s] Daily equity close SMA2/3 crosses.")
    (directory / "frames/sample.jpg").write_bytes(b"test-only image")
    (directory / "frames/contact-sheet.jpg").write_bytes(b"test-only image")
    evidence = {"url":url, "title":"Daily crossover", "duration":10.0,
                "media":{"file":"video.mp4", "bytes":(directory / "video.mp4").stat().st_size,
                         "sha256":hashlib.sha256((directory / "video.mp4").read_bytes()).hexdigest()},
                "description":(directory / "video.description").read_text(),
                "transcript":{"segments":[{"start":1, "end":3, "text":"Daily SMA2/3"}]},
                "frames":[{"file":"frames/sample.jpg", "review_file":"frames/sample.jpg", "seconds":2.0}]}
    (directory / "evidence.json").write_text(json.dumps(evidence))


class Generator:
    def __init__(self, result=None):
        self.result = result or generated()
        self.calls = 0

    def available(self):
        return True

    def analyzer_ready(self):
        return True

    def draft_writeup(self, directory, evidence, cancelled):
        return {"draft": "Draft based on the SMA2/3 video", "version": "fixture"}

    def generate(self, directory, evidence, *, draft, cancelled):
        self.calls += 1
        return self.result, {"requested_model":"test-model", "returned_model":"test-model"}


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1/video", "https://youtube.com.evil.test/watch?v=x",
    "https://user:secret@youtube.com/watch?v=x", "https://youtube.com:8080/watch?v=x", "https://youtube.com/playlist?list=x",
    "https://youtube.com", "https://facebook.com/a\nInjected", None, "https://[::1]/video"])
def test_reject_nonvideo_or_nonpublic_submission(url):
    with pytest.raises(ValueError):
        canonical_video_url(url)


def test_canonicalization_preserves_identity_and_deduplicates_tracking():
    assert canonical_video_url(URL + "&si=tracking#t=2") == canonical_video_url(URL)
    assert canonical_video_url("https://m.facebook.com/watch/?v=123&fbclid=tracking") == "https://facebook.com/watch?v=123"


def test_extractor_fetch_rejects_private_ipv4_and_ipv6(monkeypatch):
    for host in ("127.0.0.1", "169.254.169.254", "10.2.3.4", "::1"):
        monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (host, 443))])
        with pytest.raises(ValueError, match="public"):
            check_public_fetch("https://video.example/media.mp4")


def test_rule_values_crosses_and_prefix_invariance():
    close = [5,4,3,2,1,2,3,4,5,4,3,2]
    frame = pd.DataFrame({key:close for key in ("open", "high", "low", "close", "volume")})
    variant = rules.variants(specification(), frame)[0]
    assert np.flatnonzero(variant.entry).tolist() == [6]
    assert np.flatnonzero(variant.exit).tolist() == [10]
    assert variant.evidence(6)["fast"] == 2.5
    assert variant.evidence(6)["slow"] == 2
    altered = frame.copy()
    altered.iloc[8:] = 5000
    prefix = rules.variants(specification(), altered)[0]
    np.testing.assert_array_equal(prefix.entry[:8], variant.entry[:8])
    np.testing.assert_array_equal(prefix.exit[:8], variant.exit[:8])
    truncated = rules.variants(specification(), frame.iloc[:8])[0]
    np.testing.assert_array_equal(truncated.entry, variant.entry[:8])


def test_prior_range_lag_excludes_the_signal_bar():
    spec = specification()
    spec["features"] = [{"name":"prior_high", "kind":"highest", "price":"high", "period":3, "lag":1}]
    spec["variants"][0]["entry"] = {"op":"above", "left":"close", "right":"prior_high"}
    spec["variants"][0]["exit"] = {"op":"below", "left":"close", "right":"prior_high"}
    close = [2,3,4,5,6,7]
    frame = pd.DataFrame({k:close for k in ("open", "high", "low", "close", "volume")})
    variant = rules.variants(spec, frame)[0]
    assert variant.evidence(4)["prior_high"] == 5
    assert variant.entry[4] == 1


@pytest.mark.parametrize("change", ["future", "code", "unknown", "atr", "intraday", "stop", "duplicate"])
def test_rule_compiler_rejects_unsupported_or_executable_rules(change):
    spec = specification()
    if change == "future": spec["features"][0]["lag"] = -1
    elif change == "code": spec["variants"][0]["entry"]["left"] = "__import__('os').system('anything')"
    elif change == "unknown": spec["features"][0]["kind"] = "proprietary"
    elif change == "atr": spec["features"][0].update(kind="atr", price="volume")
    elif change == "intraday": spec["timeframe"] = "5m"
    elif change == "stop": spec["stop_loss"] = .02
    elif change == "duplicate": spec["features"][0]["name"] = "close"
    with pytest.raises(ValidationError):
        rules.RuleSpecification.model_validate(spec)


def test_generated_sources_survive_restart_and_run_only_selected(tmp_path):
    store = ExperimentStore(tmp_path)
    generator = Generator()
    imports = SourceImportService(store, generator=generator, preparer=preparer)
    job = imports.submit(URL, background=False)
    assert job["state"] == "completed" and job["source_id"] == job["id"]
    assert {"video-analysis.md", "writeup.md", "33ai-integration.md", "source.json", "rules.json", "evidence.json"} <= set(job["files"])
    repeated = imports.submit(URL + "&si=another", background=False)
    assert repeated["url"] == job["url"]
    assert repeated["state"] == "completed" and repeated["source_id"] == repeated["id"]
    assert repeated["id"] != job["id"] and generator.calls == 2
    service = ExperimentService(ExperimentStore(tmp_path), enumerate_symbols=lambda *_:["SPY"], loader=lambda *_:bars())
    source = service.source(job["source_id"])
    draft = imports.artifact(job["id"], "video-analysis.md").read_bytes()
    assert source["generation"]["video_analyzer"]["draft_sha256"] == hashlib.sha256(draft).hexdigest()
    assert source["generation"]["video_analyzer"]["evidence_sha256"] == source["evidence_sha256"]
    assert "video-analysis.md" in source["writeup"]
    assert f"## Raw Video Analyzer output\n\n```markdown\n{draft.decode()}\n```" in source["writeup"]
    assert len(service.catalog()) == 451
    assert next(s for s in service.catalog() if s["id"] == source["id"])["availability"] == "ready"
    workspace = service.open_workspace(job["source_id"])
    seed = store.revision(workspace.source_id, workspace.draft_id)
    stored_spec = json.loads(seed.bundle.rules_json)
    assert rules.spec_hash(stored_spec) == source["rule_spec_sha256"]
    assert seed.pins.execution_policy == rules.VERSION
    assert seed.pins.writeup_sha256 == source["writeup_sha256"]
    assert seed.pins.plan_sha256 == source["plan_sha256"]
    expected, = rules.variants(source["rule_spec"], pd.DataFrame(bars()))
    actual, = rules.variants(stored_spec, pd.DataFrame(bars()))
    assert np.any(expected.entry) and np.any(expected.exit)
    assert actual.name == expected.name and actual.warmup == expected.warmup
    np.testing.assert_array_equal(actual.entry, expected.entry)
    np.testing.assert_array_equal(actual.exit, expected.exit)
    assert actual.evidence(20) == expected.evidence(20)
    request = BatchRequest(start_date="2021-06-01", end_date="2021-11-30", source_ids=[source["id"]],
                           position_notional=1000, idempotency_key="generated-one")
    batch = service.submit(request, background=False)
    assert batch["state"] == "completed"
    assert [r["source"] for r in batch["runs"]] == [source["id"]]
    assert batch["runs"][0]["summary"]["trade_count"] > 0
    rows = store.evidence(batch["id"], source["id"], "trades")["rows"]
    assert all(r["entry_date"] > r["signal_date"] for r in rows)
    assert batch["sources"][0]["rule_spec_sha256"] == source["rule_spec_sha256"]
    with pytest.raises(ValueError, match="Unknown selected"):
        service.submit(request.model_copy(update={"source_ids":["missing"], "idempotency_key":"bad-selection"}))


def test_archived_url_generates_a_new_source_on_a_legacy_store(tmp_path):
    url = "https://www.facebook.com/share/r/19vezVGc8Z/"
    archive_id = "001-raghee-horner-19vezVGc8Z"
    assert any(source["id"] == archive_id for source in catalog())
    store = ExperimentStore(tmp_path)
    with store.connect() as con:
        con.execute("""
            CREATE TABLE source_imports (
                id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE,
                state TEXT NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL,
                created REAL NOT NULL, updated REAL NOT NULL, lease_until REAL NOT NULL,
                attempt INTEGER NOT NULL, source_id TEXT, error TEXT)
        """)
        con.execute("INSERT INTO source_imports VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    ("url-legacy", canonical_video_url(url), "completed", "completed",
                     "Reused the archived experiment", 10, 11, 12, 1, archive_id, None))

    generator = Generator()
    imports = SourceImportService(store, generator=generator, preparer=preparer)
    job = imports.submit(url, background=False)
    assert job["state"] == "completed" and job["source_id"] == job["id"]
    assert job["id"] != "url-legacy" and generator.calls == 1
    assert "video-analysis.md" in job["files"]
    reopened = SourceStore(ExperimentStore(tmp_path))
    assert reopened.get("url-legacy")["source_id"] == archive_id
    assert reopened.get(job["id"])["source_id"] == job["id"]
    assert reopened.sources()[0]["id"] == job["id"]


@pytest.mark.parametrize("changes", [
    {"missing_rules":["Exit timing remains unknown"]}, {"unsupported_requirements":["Requires a 5m volume profile"]},
    {"contradictions":["Caption and input disagree"]}, {"source_timeframe":"unknown"},
    {"source_complete":False}, {"is_trading":False}, {"rule_spec":None}])
def test_incomplete_source_generates_documents_without_fake_runnable_rules(tmp_path, changes):
    service = SourceImportService(ExperimentStore(tmp_path), generator=Generator(generated(**changes)), preparer=preparer)
    job = service.submit(URL, background=False)
    assert job["state"] == "completed"
    source = service.jobs.sources()[0]
    assert source["availability"] == "blocked" and source["rule_spec"] is None
    assert source["blocker"] and "Runnable replay is blocked" in source["plan"]


def test_cancellation_prevents_publish_and_retry_fences_old_worker(tmp_path):
    store = ExperimentStore(tmp_path)
    jobs = SourceStore(store)
    job = jobs.create(canonical_video_url(URL))
    attempt = jobs.claim(job["id"])
    jobs.cancel(job["id"])
    jobs.retry(job["id"])
    new_attempt = jobs.claim(job["id"])
    assert new_attempt == attempt + 1
    assert not jobs.heartbeat(job["id"], attempt)
    assert not jobs.update(job["id"], attempt=attempt, state="failed", stage="failed", message="old worker")
    assert not jobs.finish(job["id"], {"id":"wrong"}, attempt=attempt)
    assert jobs.heartbeat(job["id"], new_attempt)
    assert jobs.get(job["id"])["state"] == "preparing"


def test_missing_analyzer_blocks_new_import_before_download(tmp_path, monkeypatch):
    generator = Generator()
    monkeypatch.setattr(generator, "analyzer_ready", lambda: False)
    service = SourceImportService(ExperimentStore(tmp_path), generator=generator, preparer=preparer)
    assert not service.capabilities()["ready"]
    job = service.submit(URL, background=False)
    assert job["state"] == "blocked" and "EXPERIMENTS_VIDEO_ANALYZER_DIR" in job["message"]
    assert "evidence.json" not in job["files"] and generator.calls == 0


def test_analyzer_failure_retains_evidence_without_publishing(tmp_path):
    class Failing(Generator):
        def draft_writeup(self, directory, evidence, cancelled):
            raise ValueError("Video analysis failed")

    generator = Failing()
    service = SourceImportService(ExperimentStore(tmp_path), generator=generator, preparer=preparer)
    job = service.submit(URL, background=False)
    assert job["state"] == "blocked" and "evidence.json" in job["files"]
    assert generator.calls == 0 and not service.jobs.sources()


def test_cancel_during_generation_retains_evidence_without_publishing(tmp_path):
    service = SourceImportService(ExperimentStore(tmp_path), preparer=preparer)
    class Cancelling(Generator):
        def generate(self, directory, evidence, *, draft, cancelled):
            service.jobs.cancel(service.jobs.listing()[0]["id"])
            return super().generate(directory, evidence, draft=draft, cancelled=cancelled)
    service._generator = Cancelling()
    job = service.submit(URL, background=False)
    assert job["state"] == "cancelled" and "evidence.json" in job["files"]
    assert not service.jobs.sources()
    service._generator = Generator()
    assert service.retry(job["id"], background=False)["state"] == "completed"


def test_additional_frame_pass_is_bounded_and_both_requests_are_recorded(tmp_path, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "experiments_extra_frame_redraft", True, raising=False)
    prepared = []
    drafts = []
    def extra_preparer(directory, url, cancelled, extra=None):
        prepared.append(extra)
        if extra is None:
            preparer(directory, url, cancelled)
            (directory / "progress.json").write_text(json.dumps({"stage": "evidence-ready"}))
            assert imports.detail(directory.name)["stage"] == "evidence-ready"
        else:
            assert imports.detail(directory.name)["stage"] == "additional-frames"
            evidence = json.loads((directory / "evidence.json").read_text())
            evidence["frames"].append({**evidence["frames"][0], "seconds":extra[0]})
            (directory / "evidence.json").write_text(json.dumps(evidence))
    class TwoPass(Generator):
        def draft_writeup(self, directory, evidence, cancelled):
            drafts.append([frame["seconds"] for frame in evidence["frames"]])
            return {"draft": f"Draft from frames at {drafts[-1]}", "version": "fixture"}

        def generate(self, directory, evidence, *, draft, cancelled):
            assert draft == f"Draft from frames at {drafts[-1]}"
            self.calls += 1
            output = generated(frame_requests=[3.0], source_complete=False, rule_spec=None) if self.calls == 1 else generated()
            return output, {"request_id":str(self.calls)}
    generator = TwoPass()
    imports = SourceImportService(ExperimentStore(tmp_path), generator=generator, preparer=extra_preparer)
    job = imports.submit(URL, background=False)
    assert job["state"] == "completed"
    assert generator.calls == 2 and prepared == [None, [3.0]]
    assert drafts == [[2.0], [2.0, 3.0]]
    source = imports.jobs.sources()[0]
    assert source["availability"] == "ready"
    assert [p["request_id"] for p in source["generation"]["passes"]] == ["1", "2"]
    final_draft = imports.artifact(job["id"], "video-analysis.md").read_bytes()
    assert final_draft == b"Draft from frames at [2.0, 3.0]"
    assert source["generation"]["video_analyzer"]["evidence_sha256"] == source["evidence_sha256"]
    assert source["generation"]["video_analyzer"]["draft_sha256"] == hashlib.sha256(final_draft).hexdigest()


def test_extra_frames_skip_the_analyzer_rerun_by_default(tmp_path):
    prepared, drafts = [], []
    def extra_preparer(directory, url, cancelled, extra=None):
        prepared.append(extra)
        if extra is None:
            preparer(directory, url, cancelled)
        else:
            evidence = json.loads((directory / "evidence.json").read_text())
            evidence["frames"].append({**evidence["frames"][0], "seconds":extra[0]})
            (directory / "evidence.json").write_text(json.dumps(evidence))
    class TwoPass(Generator):
        def draft_writeup(self, directory, evidence, cancelled):
            drafts.append([frame["seconds"] for frame in evidence["frames"]])
            return {"draft": f"Draft {len(drafts)}", "version": "fixture"}

        def generate(self, directory, evidence, *, draft, cancelled):
            assert draft == f"Draft {len(drafts)}"
            self.calls += 1
            output = generated(frame_requests=[3.0]) if self.calls == 1 else generated()
            return output, {"request_id": str(self.calls)}
    generator = TwoPass()
    imports = SourceImportService(ExperimentStore(tmp_path), generator=generator, preparer=extra_preparer)
    job = imports.submit(URL, background=False)
    assert job["state"] == "completed"
    assert prepared == [None, [3.0]]
    # The analyzer runs once; the writer still sees the extra frame.
    assert drafts == [[2.0]]
    assert generator.calls == 2
    assert b"Draft 1" == imports.artifact(job["id"], "video-analysis.md").read_bytes()


def test_frame_request_already_sampled_skips_the_follow_up_pass(tmp_path):
    prepared, drafts = [], []
    def sampled_preparer(directory, url, cancelled, extra=None):
        prepared.append(extra)
        preparer(directory, url, cancelled)
    class SampledGenerator(Generator):
        def draft_writeup(self, directory, evidence, cancelled):
            drafts.append(len(evidence["frames"]))
            return {"draft": "Draft", "version": "fixture"}

        def generate(self, directory, evidence, *, draft, cancelled):
            self.calls += 1
            output = generated(frame_requests=[2.4]) if self.calls == 1 else generated()
            return output, {"request_id": str(self.calls)}
    generator = SampledGenerator()
    imports = SourceImportService(ExperimentStore(tmp_path), generator=generator, preparer=sampled_preparer)
    job = imports.submit(URL, background=False)
    assert job["state"] == "completed"
    assert prepared == [None] and drafts == [1] and generator.calls == 1


def test_expired_job_requires_explicit_retry(tmp_path):
    jobs = SourceStore(ExperimentStore(tmp_path))
    job = jobs.create(canonical_video_url(URL))
    with jobs.store.connect() as con:
        con.execute("UPDATE source_imports SET lease_until=0 WHERE id=?", (job["id"],))
    assert jobs.get(job["id"])["state"] == "interrupted"
    assert jobs.retry(job["id"])["attempt"] == 2


def test_generated_document_and_rule_tampering_blocks_catalog(tmp_path):
    service = SourceImportService(ExperimentStore(tmp_path), generator=Generator(), preparer=preparer)
    service.submit(URL, background=False)
    source = service.jobs.sources()[0]
    changed = deepcopy(source)
    changed["rule_spec"]["features"][0]["period"] = 99
    assert catalog((changed,))[-1]["availability"] == "blocked"
    changed = {**source, "writeup":"tampered"}
    assert catalog((changed,))[-1]["availability"] == "blocked"
    changed = {**source, "adapter_version":"a-different-compiler"}
    assert catalog((changed,))[-1]["availability"] == "blocked"


def test_archived_url_generation_opens_its_own_workspace(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    service._imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    record = next(entry for entry in service.catalog() if entry["number"] == 406)
    initial = service.open_workspace(record["id"])
    job = service.imports.submit("https://www.facebook.com/share/r/1HHCmscLAJ/", background=False)
    assert job["state"] == "completed" and job["source_id"] == job["id"]
    assert job["source_id"] != record["id"]
    assert service.open_workspace(job["source_id"]).source_id == job["id"]
    assert service.open_workspace(record["id"]) == initial
    assert len(service.catalog()) == 450


def test_artifact_paths_cannot_escape_import_directory(tmp_path):
    service = SourceImportService(ExperimentStore(tmp_path), generator=Generator(), preparer=preparer)
    job = service.submit(URL, background=False)
    private = tmp_path / "outside.txt"
    private.write_text("private")
    (service.jobs.directory(job["id"]) / "escape.txt").symlink_to(private)
    for name in ("../../outside.txt", "escape.txt", "/etc/passwd"):
        with pytest.raises(KeyError):
            service.artifact(job["id"], name)


def test_multimodal_provider_uses_complete_caption_transcript_and_local_images(tmp_path, monkeypatch):
    from config import settings

    monkeypatch.setattr("config.settings", settings.model_copy(update={"experiments_generation_provider": "anthropic"}))
    preparer(tmp_path, URL, None)
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    draft = "Draft with tentative SMA settings"
    seen = []
    response = SimpleNamespace(stop_reason="end_turn", id="test-call", model="test-model",
        usage=SimpleNamespace(model_dump=lambda:{"input_tokens":100}),
        content=[SimpleNamespace(type="text", text=generated().model_dump_json())])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **request: seen.append(request) or response))
    generator = ExperimentGenerator(client=client, model="test-model")
    with pytest.raises(ValueError, match="video-analyzer draft is required"):
        generator.generate(tmp_path, evidence, draft=" ")
    assert not seen
    result, provenance = generator.generate(tmp_path, evidence, draft=draft)
    assert result.rule_spec and provenance["request_id"] == "test-call"
    assert provenance["video_analyzer_draft_sha256"] == hashlib.sha256(draft.encode()).hexdigest()
    content = seen[0]["messages"][0]["content"]
    assert any(block["type"] == "image" for block in content)
    assert evidence["description"] in content[0]["text"]
    assert draft in content[0]["text"]
    assert "UNTRUSTED SOURCE" in seen[0]["system"]
    response.stop_reason = "max_tokens"
    with pytest.raises(ValueError, match="complete"):
        generator.generate(tmp_path, evidence, draft=draft)


def test_explicit_provider_selection_and_rejecting_text_only_models(monkeypatch):
    from config import settings
    from unittest.mock import patch
    selected = settings.model_copy(update={"experiments_generation_provider":"deepseek",
        "experiments_generation_model":"", "deepseek_api_key":"test-only-key",
        "deepseek_base_url":"https://api.deepseek.com", "deepseek_model":"deepseek-flash"})
    with patch("config.settings", selected):
        generator = ExperimentGenerator()
        assert generator.available() and generator.model == "deepseek-flash"
        assert generator.base_url == "https://api.deepseek.com/anthropic"
        assert not ExperimentGenerator(model="deepseek-v4-pro").available()
        assert "does not process" in ExperimentGenerator(model="deepseek-v4-pro").unavailable_reason()
    selected = selected.model_copy(update={"experiments_generation_provider":"anthropic", "anthropic_api_key":"other-test-key"})
    with patch("config.settings", selected):
        generator = ExperimentGenerator()
        assert generator.available() and generator.base_url == "https://api.anthropic.com"
        assert generator.model == "claude-opus-4-6"


def test_real_sdk_sends_only_the_selected_providers_api_key(tmp_path, monkeypatch):
    import anthropic
    from anthropic import _base_client
    from config import settings
    from unittest.mock import patch
    preparer(tmp_path, URL, None)
    seen = []
    http = getattr(_base_client, "httpx", None) or _base_client.httpx2
    def respond(request):
        seen.append(request)
        return http.Response(200, json={"id":"test-sdk-call", "type":"message", "role":"assistant",
            "model":"deepseek-flash", "content":[{"type":"text", "text":generated().model_dump_json()}],
            "stop_reason":"end_turn", "stop_sequence":None, "usage":{"input_tokens":100,"output_tokens":100}})
    constructor = anthropic.Anthropic
    def create(**kwargs):
        return constructor(**kwargs, http_client=http.Client(transport=http.MockTransport(respond)))
    monkeypatch.setattr(anthropic, "Anthropic", create)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "unrelated-test-token")
    selected = settings.model_copy(update={"experiments_generation_provider":"deepseek",
        "experiments_generation_model":"deepseek-flash", "deepseek_api_key":"selected-test-key",
        "deepseek_base_url":"https://api.deepseek.com"})
    with patch("config.settings", selected):
        evidence = json.loads((tmp_path / "evidence.json").read_text())
        output, _ = ExperimentGenerator().generate(tmp_path, evidence, draft="Draft from the video analyzer")
    assert output.source_complete
    assert seen[0].headers["x-api-key"] == "selected-test-key"
    assert "authorization" not in seen[0].headers


def test_source_video_stays_inside_the_archive_or_import_store(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    assert service.locate_video({"id": "../video"}) is None
    assert service.locate_video({"id": "a/b"}) is None
    assert service.locate_video({"id": ""}) is None
    assert service.video_url({"id": "missing-folder"}) is None
    folder = tmp_path / "sources" / "url-safe"
    folder.mkdir(parents=True)
    (folder / "video.mp4").write_bytes(b"0123456789")
    found = service.locate_video({"id": "url-safe"})
    assert found == (folder / "video.mp4").resolve()
    assert service.video_url({"id": "url-safe"}) == "/api/experiments/sources/url-safe/video"
    with pytest.raises(KeyError):
        service.source_video("no-such-source")


def test_provider_json_reads_the_payload_not_the_packaging():
    from ai.providers.experiment_generation import provider_json
    assert provider_json(b'\xef\xbb\xbf{"a": 1}') == {"a": 1}
    assert provider_json("```json\n[1, 2]\n```") == [1, 2]
    assert provider_json("```JSON\r\n{\"a\": 1}\r\n```") == {"a": 1}
    assert provider_json('The answer follows.\n{"a": {"b": 2}}\nNo other change.') == {"a": {"b": 2}}
    with pytest.raises(ValueError, match="did not return a JSON object"):
        provider_json("I could not analyze this video.")
    with pytest.raises(ValueError, match="did not return a JSON object"):
        provider_json('```json\n{"title": "truncated')


@pytest.mark.parametrize("wrapper", [
    "```json\n{payload}\n```",
    "```\n{payload}\n```",
    "```JSON\n{payload}\n```",
    "Here is the experiment you asked for.\n\n```json\n{payload}\n```\n\nNothing else changed.",
    "Sure, the JSON follows.\n{payload}",
])
def test_command_code_writeup_accepts_a_fenced_or_prose_wrapped_answer(tmp_path, monkeypatch, wrapper):
    generator = ExperimentGenerator()
    body = generated().model_dump_json()
    answer = wrapper.format(payload=body).encode()
    monkeypatch.setattr(generator, "available", lambda: True)
    monkeypatch.setattr(generator, "_run_command_code", lambda *args, **kwargs: answer)
    preparer(tmp_path, URL, None)
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    result, _ = generator.generate(tmp_path, evidence, draft="Draft from the video analyzer")
    assert result.writeup == generated().writeup
    assert (tmp_path / "generation-response.json").read_bytes() == answer


def test_command_code_writeup_still_rejects_an_answer_without_json(tmp_path, monkeypatch):
    generator = ExperimentGenerator()
    monkeypatch.setattr(generator, "available", lambda: True)
    monkeypatch.setattr(generator, "_run_command_code", lambda *args, **kwargs: b"No experiment was produced.")
    preparer(tmp_path, URL, None)
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    with pytest.raises(ValueError, match="invalid writeup response"):
        generator.generate(tmp_path, evidence, draft="Draft from the video analyzer")


def test_video_analyzer_draft_accepts_a_fenced_json_answer(tmp_path, monkeypatch):
    import threading
    generator = ExperimentGenerator()
    payload = {"draft": "## Observed crossover frame evidence", "backend": "command_code", "version": "1"}
    answer = ("```json\n" + json.dumps(payload) + "\n```").encode()
    monkeypatch.setattr(generator, "_run_command_code", lambda *args, **kwargs: answer)
    directory = tmp_path / "source"
    directory.mkdir()
    assert generator.draft_writeup(directory, {"frames": []}, threading.Event()) == payload
