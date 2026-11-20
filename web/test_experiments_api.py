"""Authenticated HTTP, run drilldown, chart and complete-export regressions."""
from __future__ import annotations

import json
import threading
import time
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from ai.providers.experiment_coding import MODEL, CodingProvider, CodingRates
from core.experiments.catalog import catalog
from core.experiments.contracts import BatchRequest, ExpectedParent, RevisionBundle, RevisionMessageInput
from core.experiments.service import ExperimentService
from core.experiments.store import ExperimentStore
from core.test_experiments import bars
from core.test_experiment_coding_provider import completion


@pytest.fixture
def app_client(tmp_path):
    service = ExperimentService(ExperimentStore(tmp_path),enumerate_symbols=lambda *_:["SPY"],loader=lambda *_:bars())
    with patch("web.auth.settings") as auth, patch("web.app.settings") as settings, \
            patch("web.experiments.get_service", return_value=service):
        for mocked in (auth,settings):
            mocked.web_ui_password = "test-experiment-password"
            mocked.web_ui_username = "admin"
            mocked.web_ui_users = ""
            mocked.web_ui_secret_key = "experiment-test-only"
            mocked.web_ui_https = False
            mocked.tasks_enabled = False
            mocked.volume_gate_enabled = False
        from web.app import create_app

        app = create_app()
        with TestClient(app) as client:
            client.post("/login",data={"username":"admin","password":"test-experiment-password",
                                       "next":"/experiments"})
            yield client, app, service


def completed(service):
    return service.submit(BatchRequest(start_date="2021-06-01",end_date="2021-11-30",
                                      idempotency_key="http-test"),background=False)


def test_page_catalog_and_auth(app_client):
    client, app, _ = app_client
    response = client.get("/experiments")
    assert response.status_code == 200
    assert 'href="/experiments"' in response.text
    assert 'id="exp-end"' in response.text and 'id="exp-start"' in response.text
    from core.market import default_market, get_market
    page = response.text
    assert page.find('id="exp-market"') < page.find('id="exp-n"') < page.find('id="exp-start"')
    assert f'value="{default_market().default_n_symbols}"' in page
    assert f'data-us="{get_market("us").default_n_symbols}"' in page
    assert f'data-ph="{get_market("ph").default_n_symbols}"' in page
    assert 'experiments.js' in response.text
    assert len(client.get("/api/experiments/catalog").json()["sources"]) == 449
    anonymous = TestClient(app)
    for path in ("/experiments","/api/experiments/catalog","/api/experiments/runs",
                 "/api/experiments/runs/nope", "/api/experiments/sources/nope",
                 "/api/experiments/sources/nope/video",
                 "/api/experiments/runs/nope/folders/nope/records",
                 "/api/experiments/runs/nope/folders/nope/chart?symbol=SPY",
                 "/api/experiments/runs/nope/folders/nope/export"):
        assert anonymous.get(path).status_code == 401
    assert anonymous.post("/api/experiments/runs",json={}).status_code == 401
    assert anonymous.post("/api/experiments/runs/nope/cancel").status_code == 401


def test_start_validation_and_unknown_ids(app_client):
    client,_,_ = app_client
    for body in ({},[],{"start_date":"2022-01-01","end_date":"2021-01-01","idempotency_key":"x"}):
        assert client.post("/api/experiments/runs",json=body).status_code == 400
    assert client.post("/api/experiments/runs",content="{broken",headers={"content-type":"application/json"}).status_code == 400
    assert client.get("/api/experiments/runs/no-such-run").status_code == 404
    assert client.get("/api/experiments/sources/no-such-source").status_code == 404


def test_workspace_actions_are_authenticated_and_source_scoped(app_client):
    client, app, service = app_client
    source_id = next(s["id"] for s in catalog() if s["number"] == 406)
    other = next(s["id"] for s in catalog() if s["number"] == 167)
    root = f"/api/experiments/sources/{source_id}/workspace"
    other_root = f"/api/experiments/sources/{other}/workspace"
    anonymous = TestClient(app)
    assert anonymous.get(root).status_code == 401
    assert client.get("/api/experiments/sources/missing/workspace").status_code == 404

    workspace = client.get(root).json()
    seed = workspace["draft_id"]
    first = ExpectedParent(source_id=source_id, revision_id=seed)
    candidate, _ = service.store.publish_candidate(
        first, RevisionBundle.from_files({"notes.md": b"Changed rules\n"}),
        messages=[RevisionMessageInput(role="user", content="Change the rules.")],
    )
    sibling, _ = service.store.publish_candidate(first, RevisionBundle.from_files({"notes.md": b"Sibling"}),
                                                messages=[RevisionMessageInput(role="user", content="Sibling only")])
    body = {"revision_id": candidate.revision_id}
    for action, payload in (("save", {**body, "name": "First save"}), ("discard", body),
                            ("restore", {**body, "checkpoint_id": seed})):
        assert anonymous.post(f"{root}/{action}", json=payload).status_code == 401
    assert anonymous.get(f"{root}/revisions/{candidate.revision_id}").status_code == 401

    detail = client.get(root).json()["draft"]
    assert detail["parent_id"] == seed
    assert detail["files"]["notes.md"] == "Changed rules\n"
    assert "+Changed rules" in detail["diff"]["notes.md"]
    assert "+++ /dev/null" in detail["diff"]["strategy.py"]
    assert [message["content"] for message in detail["messages"]] == ["Change the rules."]
    assert client.get(f"{root}/revisions/{sibling.revision_id}").json()["revision_id"] == sibling.revision_id
    other_workspace = client.get(other_root).json()
    assert client.get(f"{other_root}/revisions/{candidate.revision_id}").status_code == 404
    assert client.post(f"{root}/restore", json={**body, "checkpoint_id": other_workspace["draft_id"]}).status_code == 404
    assert client.post(f"{root}/save", json={"revision_id": seed, "name": "Stale"}).status_code == 409

    saved = client.post(f"{root}/save", json={**body, "name": "First save"}).json()
    assert saved["baseline_id"] == saved["draft_id"] == candidate.revision_id
    restored = client.post(f"{root}/restore", json={**body, "checkpoint_id": seed}).json()
    assert restored["draft_id"] != seed and restored["draft"]["parent_id"] == seed
    assert restored["baseline_id"] == candidate.revision_id and restored["draft"]["messages"] == []
    assert client.get(root).json()["draft_id"] == restored["draft_id"]
    discarded = client.post(f"{root}/discard", json={"revision_id": restored["draft_id"]}).json()
    assert discarded["draft_id"] == saved["draft_id"]


def test_coding_account_is_authenticated_and_manual_balance_is_labeled(app_client):
    client, app, _ = app_client
    anonymous = TestClient(app)
    root = "/api/experiments/coding"
    assert anonymous.get(root).status_code == 401
    assert anonymous.post(f"{root}/check").status_code == 401
    assert anonymous.post(f"{root}/credit-snapshot", json={"amount_usd": 4}).status_code == 401
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json={"id": MODEL})

    api_key = "mock-private-key-9876"
    provider = CodingProvider(api_key, 5, CodingRates(), transport=httpx.MockTransport(handle))
    with patch("ai.providers.experiment_coding.CodingProvider.configured", return_value=provider):
        overview = client.get(root)
        assert overview.json()["balance"]["state"] == "unavailable"
        assert overview.json()["masked_key"].endswith("9876") and api_key not in overview.text
        assert calls == []
        assert client.post(f"{root}/check").json()["state"] == "connected"
        assert len(calls) == 1
        snapshot = client.post(f"{root}/credit-snapshot", json={"amount_usd": 4}).json()["balance"]
        assert snapshot["source"] == "manual" and snapshot["recorded_at"] and snapshot["estimated_usd"] == 4
        assert len(calls) == 1


def _wait_for_job(client, url, identity, expected):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = client.get(url).json()
        match = next(job for job in result["jobs"] if job["id"] == identity)
        if match["state"] == expected:
            return match
        time.sleep(.025)
    pytest.fail(f"Coding job did not become {expected}: {match}")


def test_coding_api_reloads_preserves_siblings_and_redoes_frozen_input(app_client):
    client, _, service = app_client
    source_id = next(s["id"] for s in catalog() if s["number"] == 406)
    root = f"/api/experiments/sources/{source_id}/workspace"
    jobs = root + "/jobs"
    seed = client.get(root).json()["draft_id"]
    waiting = threading.Event()
    release = threading.Event()
    inputs = []

    def handle(request):
        payload = json.loads(request.content)
        inputs.append(payload["input"])
        if len(inputs) == 1:
            waiting.set()
            assert release.wait(8)
        return httpx.Response(200, json=completion(content=f"Candidate after {len(inputs)} calls"))

    provider = CodingProvider("mock-coding-key", 5, CodingRates(), transport=httpx.MockTransport(handle))
    with patch("ai.providers.experiment_coding.CodingProvider.configured", return_value=provider):
        try:
            first = client.post(jobs, json={"revision_id": seed, "instruction": "First edit"}).json()
            assert waiting.wait(5)
            reopened = ExperimentService(ExperimentStore(service.store.root))
            assert reopened.coding.get(source_id, first["id"])["state"] == "running"
            second = client.post(jobs, json={"revision_id": seed, "instruction": "Second edit"}).json()
            second = _wait_for_job(client, jobs, second["id"], "completed")
            assert second["selected"] == 1
        finally:
            release.set()
        first = _wait_for_job(client, jobs, first["id"], "completed")
        assert first["selected"] == 0
        assert client.get(root).json()["draft_id"] == second["candidate_id"]
        chosen = client.post(root + "/select", json={"revision_id": second["candidate_id"],
                                                     "candidate_id": first["candidate_id"]}).json()
        assert chosen["draft"]["messages"][0]["content"] == "First edit"
        assert chosen["draft_id"] == first["candidate_id"]
        redone = client.post(f"{jobs}/{first['id']}/redo").json()
        redone = _wait_for_job(client, jobs, redone["id"], "completed")
        assert redone["selected"] == 0 and inputs[0] == inputs[2] and inputs[0] != inputs[1]
        assert len(inputs) == 3


def test_coding_api_fences_expired_and_cancelled_attempts_and_fixes_exact_draft(app_client):
    client, _, service = app_client
    source_id = next(s["id"] for s in catalog() if s["number"] == 32)
    root = f"/api/experiments/sources/{source_id}/workspace"
    jobs = root + "/jobs"
    seed = client.get(root).json()["draft_id"]
    started = [threading.Event(), threading.Event()]
    release = [threading.Event(), threading.Event()]
    inputs = []

    def handle(request):
        index = len(inputs)
        inputs.append(json.loads(request.content)["input"])
        if index < len(started):
            started[index].set()
            assert release[index].wait(8)
        if index == 2:
            return httpx.Response(200, json=completion(path="rules.json", content="{"))
        return httpx.Response(200, json=completion())

    provider = CodingProvider("mock-coding-key", 5, CodingRates(), transport=httpx.MockTransport(handle))
    with patch("ai.providers.experiment_coding.CodingProvider.configured", return_value=provider):
        try:
            job = client.post(jobs, json={"revision_id": seed, "instruction": "Define a daily proxy"}).json()
            assert started[0].wait(5)
            with service.store.connect() as con:
                con.execute("UPDATE experiment_coding_jobs SET lease_until=0 WHERE id=?", (job["id"],))
            _wait_for_job(client, jobs, job["id"], "interrupted")
            assert client.post(f"{jobs}/{job['id']}/retry").json()["attempt"] == 2
            assert started[1].wait(5)
            assert client.post(f"{jobs}/{job['id']}/cancel").json()["state"] == "cancelled"
            assert client.get(root).json()["draft_id"] == seed
            assert client.post(f"{jobs}/{job['id']}/retry").json()["attempt"] == 3
            done = _wait_for_job(client, jobs, job["id"], "completed")
        finally:
            for event in release:
                event.set()
        invalid = client.get(root).json()["draft"]
        assert invalid["revision_id"] == done["candidate_id"] and invalid["validation"]["status"] == "invalid"
        assert inputs[0] == inputs[1] == inputs[2]
        fixed = client.post(jobs, json={"revision_id": done["candidate_id"], "instruction": "Repair the JSON", "fix": True}).json()
        _wait_for_job(client, jobs, fixed["id"], "completed")
        assert invalid["validation"]["diagnostic"] in inputs[3]
        assert "Repair the JSON" in inputs[3] and len(inputs) == 4


def test_folder_drilldown_pagination_export_and_frozen_chart(app_client):
    client,_,service = app_client
    batch = completed(service)
    source = next(s for s in catalog() if s["number"] == 406)
    root = f"/api/experiments/runs/{batch['id']}/folders/{source['id']}"
    detail = client.get(root)
    assert detail.status_code == 200
    assert detail.json()["source"]["plan_sha256"] == source["plan_sha256"]
    assert detail.json()["run"]["summary"]["variants"]
    first = client.get(root+"/records?kind=signals&limit=1").json()
    assert len(first["rows"]) == 1 and first["next"]
    second = client.get(root+f"/records?kind=signals&limit=1&after={first['next']}").json()
    assert second["rows"][0]["cursor"] != first["rows"][0]["cursor"]
    assert client.get(root+"/records?kind=oops").status_code == 400
    assert client.get(root+"/records?limit=10000").status_code == 422
    exported = client.get(root+"/export")
    assert exported.status_code == 200
    lines = [json.loads(line) for line in exported.text.splitlines()]
    assert lines[0]["kind"] == "manifest"
    frozen = lines[0]["provenance"]
    assert frozen["symbols"] == ["SPY"] and frozen["txn_cost_pct"] == .001
    assert frozen["dataset_sha256"] and frozen["engine_sha256"] and frozen["tape_version"] == 2
    assert sum(line["kind"] == "signals" for line in lines) == first["total"]
    with patch("data.history.load_daily_bars",side_effect=AssertionError("Charts must use frozen data")):
        chart = client.get(root+"/chart?symbol=SPY")
    assert chart.status_code == 200,chart.text
    assert chart.json()["replay_id"] == batch["id"]
    assert chart.json()["candles"][-1]["time"] <= "2021-11-30"
    trade = client.get(root+"/records?kind=trades&limit=1").json()["rows"][0]
    saved_chart = client.get(root+f"/chart?symbol=SPY&record={trade['cursor']}")
    assert saved_chart.status_code == 200
    assert any(level["title"] == "entry" for level in saved_chart.json()["levels"])
    exit_signal, = [s for s in lines if s["kind"] == "signals" and s["status"] == "exit-queued"
                    and s["variant"] == trade["variant"] and trade["entry_date"] <= s["date"] < trade["exit_date"]]
    assert [(m["text"], m["time"], m["shape"]) for m in saved_chart.json()["markers"]] == [
        ("BUY signal", trade["signal_date"], "circle"), ("Filled BUY", trade["entry_date"], "arrowUp"),
        ("SELL signal", exit_signal["date"], "circle"), ("Filled SELL", trade["exit_date"], "arrowDown")]
    signal = first["rows"][0]
    chart = client.get(root+f"/chart?symbol=SPY&record={signal['cursor']}").json()
    assert [marker["text"] for marker in chart["markers"]] == [signal["status"].replace("-", " ")]
    assert client.get(root+"/chart?symbol=SPY&record=999999999").status_code == 404
    assert client.get(root+"/chart?symbol=UNKNOWN").status_code == 404


def test_blocked_folder_shows_reason_and_not_fake_metrics(app_client):
    client,_,service = app_client
    batch = completed(service)
    source=next(s for s in catalog() if s["number"] == 442)
    detail=client.get(f"/api/experiments/runs/{batch['id']}/folders/{source['id']}").json()
    assert detail["run"]["state"] == "blocked"
    assert detail["run"]["error"] and detail["source"]["gaps"]
    assert not detail["run"]["summary"]


def test_cancel_and_conflict_are_http_errors_not_generic_server_failures(app_client):
    client,_,service = app_client
    manifest=[{**catalog()[0],"availability":"ready"}]
    req=BatchRequest(start_date="2021-06-01",end_date="2021-11-30",idempotency_key="queued")
    batch,_=service.store.create(req.model_dump(mode="json"),manifest)
    assert client.get(f"/api/experiments/runs/{batch}/folders/{manifest[0]['id']}/export").status_code == 409
    response=client.post("/api/experiments/runs",json={**req.model_dump(mode="json"),"idempotency_key":"other"})
    assert response.status_code == 409
    response=client.post(f"/api/experiments/runs/{batch}/cancel")
    assert response.status_code == 200 and response.json()["cancel"] == 1


def test_holdout_evidence_and_export_are_separate(app_client):
    client, _, service = app_client
    batch = service.submit(BatchRequest(start_date="2020-06-01", end_date="2021-11-30",
        holdout_start="2021-06-01", short_policy="assume-borrow", idempotency_key="holdout-test"), background=False)
    src = next(s["id"] for s in catalog() if s["number"] == 120)
    path = f"/api/experiments/runs/{batch['id']}/folders/{src}"
    assert batch["progress"]["evaluation"]["holdout_start"] == "2021-06-01"
    summary = client.get(path).json()["run"]["summary"]
    assert summary["trade_count"] and summary["holdout"]["trade_count"]
    rows = client.get(path+"/records?kind=holdout-trades&chronological=true").json()["rows"]
    assert rows and all(t["signal_date"] >= "2021-06-01" for t in rows)
    exported = [json.loads(line) for line in client.get(path+"/export").text.splitlines()]
    assert sum(row["kind"]=="holdout-trades" for row in exported) == len(rows)
    short = next(t for t in rows if t["action"] == "SELL")
    cover, = [s for s in exported if s["kind"] == "holdout-signals" and s["status"] == "exit-queued"
              and s["variant"] == short["variant"] and short["entry_date"] <= s["date"] < short["exit_date"]]
    chart = client.get(path+f"/chart?symbol=SPY&record={short['cursor']}").json()
    assert [(m["text"], m["time"], m["position"]) for m in chart["markers"]] == [
        ("SELL signal", short["signal_date"], "belowBar"), ("Filled SELL", short["entry_date"], "aboveBar"),
        ("BUY signal", cover["date"], "aboveBar"), ("Filled BUY", short["exit_date"], "belowBar")]


def test_exit_fill_and_decision_are_independent(app_client):
    client, _, service = app_client
    store = service.store
    source = next(s for s in catalog() if s["number"] == 400)
    request = BatchRequest(start_date="2019-06-03", end_date="2019-06-13", idempotency_key="chart-exits")
    batch, _ = store.create(request.model_dump(mode="json"), [source])
    history = bars(9)
    store.dataset(batch, "SPY", history)
    days = [bar["date"] for bar in history]
    holding = {"symbol": "SPY", "action": "BUY", "variant": "research", "signal_date": days[0],
               "entry_date": days[1], "entry_price": 100}
    forced = {**holding, "exit_date": days[8], "exit_price": 101, "exit_reason": "end-date-liquidation"}
    pending = {**holding, "variant": "other", "signal_date": days[4], "entry_date": days[5], "date": days[8]}
    decision = {"symbol": "SPY", "variant": "other", "status": "exit-queued", "action": "SELL", "date": days[7]}
    store.save_result(batch, source["id"], "SPY", {
        "positions": [pending], "trades": [forced], "signals": [{**decision, "date": days[2]}, decision]})
    root = f"/api/experiments/runs/{batch}/folders/{source['id']}"

    def markers(kind):
        row, = client.get(root+f"/records?kind={kind}").json()["rows"]
        chart = client.get(root+f"/chart?symbol=SPY&record={row['cursor']}").json()
        return [(m["text"], m["time"]) for m in chart["markers"]]

    assert markers("trades") == [("BUY signal", days[0]), ("Filled BUY", days[1]), ("Filled SELL", days[8])]
    assert markers("positions") == [("BUY signal", days[4]), ("Filled BUY", days[5]), ("SELL signal", days[7])]


def test_url_generation_auth_validation_files_and_selected_source(app_client, monkeypatch):
    from core.experiments.imports import SourceImportService
    from core.test_experiment_imports import Generator, URL, preparer
    import time

    client, app, service = app_client
    imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    service._imports = imports
    submit = imports.submit
    monkeypatch.setattr(imports, "submit", lambda url:submit(url, background=False))
    anonymous = TestClient(app)
    assert anonymous.get("/api/experiments/imports").status_code == 401
    assert anonymous.post("/api/experiments/imports",json={"url":URL}).status_code == 401
    for payload in ({}, [], {"url":"http://127.0.0.1/video"}, {"url":URL,"command":"anything"}):
        assert client.post("/api/experiments/imports",json=payload).status_code == 400
    response = client.post("/api/experiments/imports",json={"url":URL})
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["state"] == "completed"
    path = f"/api/experiments/imports/{job['id']}"
    assert client.get(path).json()["source_id"] == job["id"]
    assert client.get("/api/experiments/imports").json()["capabilities"]["ready"]
    assert len(client.get("/api/experiments/catalog").json()["sources"]) == 450
    assert client.get(f"/api/experiments/sources/{job['id']}").json()["rule_spec"]
    video_url = f"/api/experiments/sources/{job['id']}/video"
    assert client.get(f"/api/experiments/sources/{job['id']}").json()["video_url"] == video_url
    video = client.get(video_url)
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    assert "inline" in video.headers["content-disposition"]
    partial_video = client.get(video_url, headers={"Range": "bytes=0-5"})
    assert partial_video.status_code == 206 and len(partial_video.content) == 6
    assert anonymous.get(video_url).status_code == 401
    assert client.get("/api/experiments/sources/no-such-source/video").status_code == 404
    assert client.get(path+"/files/writeup.md").status_code == 200
    partial = client.get(path+"/files/video.mp4",headers={"Range":"bytes=0-5"})
    assert partial.status_code == 206 and len(partial.content) == 6
    assert anonymous.get(path+"/files/writeup.md").status_code == 401
    assert anonymous.post(path+"/retry").status_code == 401
    assert anonymous.post(path+"/cancel").status_code == 401
    assert client.post(path+"/retry").status_code == 409
    assert client.get(path+"/files/missing.txt").status_code == 404
    assert client.get("/api/experiments/imports/no-such-job").status_code == 404
    assert client.post(path+"/cancel").json()["state"] == "completed"

    started = client.post("/api/experiments/runs",json={"start_date":"2021-06-01", "end_date":"2021-11-30",
                          "source_ids":[job["id"]], "position_notional":1000, "idempotency_key":"url-selected"})
    assert started.status_code == 202
    batch = started.json()
    assert [r["source"] for r in batch["runs"]] == [job["id"]]
    deadline = time.monotonic() + 5
    while batch["state"] in {"queued", "loading", "processing"} and time.monotonic() < deadline:
        time.sleep(.01)
        batch = client.get(f"/api/experiments/runs/{batch['id']}").json()
    assert batch["state"] == "completed"
    folder = client.get(f"/api/experiments/runs/{batch['id']}/folders/{job['id']}")
    assert folder.status_code == 200
    assert folder.json()["source"]["video_url"] == f"/api/experiments/sources/{job['id']}/video"


def test_generation_error_is_saved_and_retry_is_explicit(app_client, monkeypatch):
    from core.experiments.imports import SourceImportService
    from core.test_experiment_imports import Generator, URL

    client, _, service = app_client
    def unavailable(*_):
        raise ValueError("Public video could not be downloaded")
    imports = SourceImportService(service.store, generator=Generator(), preparer=unavailable)
    service._imports = imports
    submit = imports.submit
    monkeypatch.setattr(imports, "submit", lambda url:submit(url, background=False))
    response = client.post("/api/experiments/imports",json={"url":URL})
    job = response.json()
    assert job["state"] == "blocked"
    assert "could not be downloaded" in job["error"]
    assert not imports.jobs.sources()
    assert client.post("/api/experiments/imports",json={"url":URL}).json()["attempt"] == 1
