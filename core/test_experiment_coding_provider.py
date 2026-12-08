"""One-call Responses transport, structured output and local billing estimates."""
from __future__ import annotations

import json
from unittest.mock import patch

import httpx
import pytest

from ai.providers.experiment_coding import MODEL, CodingProvider, CodingRates
from core.experiments.coding_context import freeze_context
from core.experiments.coding_usage import CodingUsage
from core.experiments.contracts import ExpectedParent
from core.experiments.imports import SourceImportService
from core.experiments.service import ExperimentService
from core.experiments.store import Conflict, ExperimentStore
from core.test_experiment_coding_context import parent, publish
from core.test_experiment_imports import Generator, URL, preparer


KEY = "mock-token-private-suffix"
USAGE = {"input_tokens": 1000, "output_tokens": 500,
         "input_tokens_details": {"cached_tokens": 200, "cache_write_tokens": 100}}


def completion(*, path="notes.md", content="Updated notes", usage=USAGE):
    text = json.dumps({"changes": [{"path": path, "content": content}], "explanation": "Updated.",
                       "assumptions": [], "unresolved_questions": []})
    return {"status": "completed", "id": "resp_test", "model": MODEL, "usage": usage,
            "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}]}


def provider(handler, key=KEY):
    return CodingProvider(key, 10, CodingRates(), transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("number", [406, 0, 32])
def test_serialized_http_body_includes_only_the_exact_frozen_context(tmp_path, number):
    service = ExperimentService(ExperimentStore(tmp_path))
    if number:
        expected = parent(service, number)
    else:
        imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
        workspace = service.open_workspace(imports.submit(URL, background=False)["source_id"])
        expected = ExpectedParent(source_id=workspace.source_id, revision_id=workspace.draft_id)
    draft = publish(service, expected, "Parent with line endings\r\n")
    publish(service, expected, "Excluded sibling")
    publish(service, parent(service, 167), "Excluded folder")
    source = service.checked_source(draft.source_id)
    context_id = freeze_context(service, draft, "Please retain the original inputs")
    calls = []

    def handle(request):
        calls.append(request)
        body = json.loads(request.content)
        assert request.url.path == "/v1/responses" and request.method == "POST"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert body["model"] == MODEL and body["store"] is False
        assert body["text"]["format"]["strict"] is True
        text = body["input"]
        assert source["writeup"] in text and source["plan"] in text
        assert "Parent with line endings\r\n" in text and "Please retain the original inputs" in text
        assert all(value not in text for value in (KEY, "Excluded sibling", "Excluded folder"))
        revision = service.store.revision(draft.source_id, draft.revision_id)
        assert all(file.decode() in text for file in revision.bundle.files.values())
        if number == 406:
            assert "'OR'" in text and "strategy(bars)" in text and "cross_above" in text
        elif number == 0:
            assert '"title": "RuleSpecification"' in text
        else:
            assert source["blocker"] in text
        return httpx.Response(200, json=completion(), headers={"x-request-id": "req_test"})

    usage = CodingUsage(service.store, provider(handle))
    reply = usage.generate(draft.source_id, context_id, event_id="once")
    assert reply.status == "complete" and reply.bundle.notes_md == b"Updated notes"
    with pytest.raises(Conflict, match="already been dispatched"):
        usage.generate(draft.source_id, context_id, event_id="once")
    assert len(calls) == 1
    summary = usage.summary(draft.source_id)
    assert summary["last"]["request_id"] == "req_test"
    assert summary["last"]["usage"]["cache_write_tokens"] == 100
    assert summary["app"]["estimated_usd"] == pytest.approx((700 * 2 + 200 * .10 + 100 * 2.50 + 500 * 10) / 1e6)
    assert not summary["folder"]["partial"] and summary["balance"]["state"] == "unavailable"
    assert KEY not in json.dumps(summary)


@pytest.mark.parametrize(("status", "code", "expected"), [
    (401, "invalid_api_key", "invalid_key"), (404, "model_not_found", "unavailable_model"),
    (429, "rate_limit_exceeded", "rate_limited"), (429, "credit_balance_exhausted", "credit_balance_exhausted"),
    (503, "server_error", "transport_failure"),
])
def test_deliberate_connection_check_maps_api_errors(status, code, expected):
    def handle(request):
        assert request.method == "GET" and request.url.path == f"/v1/models/{MODEL}"
        return httpx.Response(status, json={"error": {"code": code, "message": KEY}})

    result = provider(handle).check()
    assert result["state"] == expected and result["masked_key"].endswith(KEY[-4:])
    assert KEY not in json.dumps(result)
    no_call = provider(lambda _: pytest.fail("Blank key contacted OpenAI"), "")
    assert no_call.check()["state"] == "missing_key"


def test_timeout_invalid_context_and_invalid_outputs_do_not_retry(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    expected = parent(service, 406)
    calls = []

    def handle(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout("ambiguous", request=request)
        if len(calls) == 2:
            return httpx.Response(200, json=completion(path="../notes.md"))
        return httpx.Response(200, json=completion(content="é" * 80000, usage=None))

    usage = CodingUsage(service.store, provider(handle))
    source = service.checked_source(expected.source_id)
    with patch.object(service, "checked_source", return_value={**source, "writeup": "Tampered"}):
        with pytest.raises(ValueError, match="writeup.md"):
            freeze_context(service, expected, "Do not dispatch")
    oversized = publish(service, expected, "é" * 65000)
    with pytest.raises(ValueError, match="notes.md"):
        with patch("core.experiments.coding_context.MAX_CONTEXT_BYTES", 60000):
            freeze_context(service, oversized, "Do not dispatch")
    assert calls == []
    input_id = freeze_context(service, expected, "A single request")
    assert usage.generate(expected.source_id, input_id).status == "timeout"
    assert len(calls) == 1
    assert usage.generate(expected.source_id, input_id).status == "malformed"
    assert usage.generate(expected.source_id, input_id).status == "malformed"
    assert len(calls) == 3
    assert usage.summary(expected.source_id)["folder"]["partial"]


def test_manual_credit_snapshot_deducts_subsequent_usage_for_same_credential(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    expected = parent(service, 32)
    input_id = freeze_context(service, expected, "Expand notes")
    first = CodingUsage(service.store, provider(lambda _: httpx.Response(200, json=completion())))
    other = CodingUsage(service.store, provider(lambda _: httpx.Response(200, json=completion()), "mock-other-account-key"))
    first.generate(expected.source_id, input_id)
    first.set_snapshot(4)
    other.generate(expected.source_id, input_id)
    first.generate(expected.source_id, input_id)
    status = first.summary(expected.source_id)
    single = status["last"]["estimated_usd"]
    assert status["balance"]["estimated_usd"] == pytest.approx(4 - single)
    assert status["balance"]["source"] == "manual" and status["balance"]["recorded_at"]
    assert status["balance"]["low"] and not status["balance"]["partial"]
    assert status["app"]["estimated_usd"] == pytest.approx(3 * single)
    assert other.summary()["balance"]["state"] == "unavailable"


def test_known_credential_is_rejected_before_freezing_or_dispatch(tmp_path):
    import config

    service = ExperimentService(ExperimentStore(tmp_path))
    expected = parent(service, 32)
    settings = config.settings.model_copy(update={"openai_api_key": KEY})
    with patch("config.settings", settings):
        with pytest.raises(ValueError, match="Remove the OpenAI credential"):
            freeze_context(service, expected, f"Accidentally pasted {KEY}")
    bundle = service.store.revision(expected.source_id, expected.revision_id).bundle
    guarded = provider(lambda _: pytest.fail("Should reject before sending the credential"))
    reply = guarded.generate({"input": KEY, "instructions": "Fixture"}, bundle, client_id="no-dispatch")
    assert reply.status == "credential_in_input" and KEY not in reply.message


def test_adjustment_sessions_keep_separate_memory_and_drafts_after_reopening(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path))
    seed = parent(service, 406)
    source_id = seed.source_id
    first = service.store.create_adjustment_session(source_id)
    second = service.store.create_adjustment_session(source_id)
    inputs = []

    def handle(request):
        inputs.append(json.loads(request.content)["input"])
        return httpx.Response(200, json=completion(content=f"Draft notes for turn {len(inputs)}"))

    with patch.object(CodingProvider, "configured", return_value=provider(handle)):
        initial = service.coding.submit(seed, "Remember the TER replay ref A7.", session_id=first, background=False)
        assert initial["selected"] == 1, initial
        assert service.store.workspace(source_id, second).draft_id == seed.revision_id
        assert service.store.workspace(source_id).draft_id == seed.revision_id
        assert service.workspace_detail(source_id, second)["draft"]["messages"] == []
        other = service.coding.submit(seed, "Remember the SPY replay ref B9.", session_id=second, background=False)
        assert other["selected"] == 1, other
        assert {session["id"]: session["title"] for session in service.store.adjustment_sessions(source_id)} == {
            first: "Remember the TER replay ref A7.",
            second: "Remember the SPY replay ref B9.",
        }

        reopened = ExperimentService(ExperimentStore(tmp_path))
        assert [job["id"] for job in reopened.coding.listing(source_id, first)] == [initial["id"]]
        assert reopened.coding.listing(source_id) == []
        with pytest.raises(KeyError):
            reopened.coding.redo(source_id, initial["id"], session_id=second, background=False)

        # Returning to the saved strategy keeps the session conversation.
        expected = ExpectedParent(source_id=source_id, revision_id=initial["candidate_id"])
        reopened.store.discard_draft(expected, session_id=first)
        history = reopened.workspace_detail(source_id, first)["draft"]["messages"]
        assert [item["content"] for item in history] == ["Remember the TER replay ref A7.", "Updated."]
        follow_up = reopened.coding.submit(seed, "Which replay did we discuss?", session_id=first, background=False)
        assert follow_up["selected"] == 1, follow_up

    assert "TER replay ref A7" not in inputs[1]
    assert "TER replay ref A7" in inputs[2]
    assert "SPY replay ref B9" not in inputs[2]
    assert "Earlier assistant conversation" in inputs[2]
