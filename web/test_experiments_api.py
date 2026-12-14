"""Authenticated HTTP, run drilldown, chart and complete-export regressions."""
from __future__ import annotations

import json
import threading
import time
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.providers.experiment_coding import MODEL, CodingProvider, CodingRates
from core.experiments.catalog import catalog
from core.experiments.contracts import BatchRequest, ExpectedParent, RevisionBundle, RevisionMessageInput
from core.experiments.service import ExperimentService
from core.experiments.store import ExperimentStore
from core.test_experiments import bars
from core.test_experiment_coding_provider import completion
from core.test_experiment_writeups import writeup_postgres


def _unannotated(chart):
    """Saved chart without the decision/fill markers the endpoint adds on read."""
    return {**chart, "panels": [{key: value for key, value in panel.items() if key != "markers"}
                                for panel in chart["panels"]]}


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
    return legacy_batch(service, key="http-test")


def legacy_batch(service, *, key, holdout=None):
    request = BatchRequest(start_date="2021-06-01", end_date="2021-11-30", holdout_start=holdout,
                           idempotency_key=key)
    manifest = [{key: value for key, value in source.items() if key != "native"} for source in service.catalog()
                if source["number"] in {406, 442}]
    batch_id, _ = service.store.create(request.model_dump(mode="json"), manifest)
    service.execute(batch_id)
    return service.snapshot(batch_id)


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
    assert 'id="exp-chart-copy-link"' in page
    assert 0 < page.find('id="exp-chart-entry-jump"') < page.find('id="exp-chart"') < page.find('id="exp-chart-entry"')
    assert len(client.get("/api/experiments/catalog").json()["sources"]) == 449
    anonymous = TestClient(app)
    for path in ("/experiments","/api/experiments/catalog","/api/experiments/runs",
                 "/api/experiments/runs/nope", "/api/experiments/runs/nope/status",
                 "/api/experiments/sources/nope",
                 "/api/experiments/sources/nope/video",
                 "/api/experiments/runs/nope/folders/nope/records",
                 "/api/experiments/runs/nope/folders/nope/chart?symbol=SPY",
                 "/api/experiments/runs/nope/folders/nope/cash-portfolios",
                 "/api/experiments/runs/nope/folders/nope/export"):
        assert anonymous.get(path).status_code == 401
    assert anonymous.post("/api/experiments/runs",json={}).status_code == 401
    assert anonymous.post("/api/experiments/runs/nope/cancel").status_code == 401


def test_trade_link_survives_login(app_client):
    _, app, _ = app_client
    anonymous = TestClient(app)
    link = "/experiments?batch=old-batch&folder=source&tab=trades&sample=holdout&symbol=BRK%2FB&record=202"
    redirect = anonymous.get(link, headers={"Accept": "text/html"}, follow_redirects=False)
    assert redirect.status_code == 303
    login = urlsplit(redirect.headers["location"])
    assert login.path == "/login"
    next_url, = parse_qs(login.query)["next"]
    assert next_url == link
    response = anonymous.post(login.path, data={"username": "admin", "password": "test-experiment-password",
                                                 "next": next_url}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == link


def test_status_endpoint_omits_manifest_summaries_and_request(app_client):
    client, _, service = app_client
    batch, _ = service.store.create(
        {"start_date": "2024-01-01", "end_date": "2024-02-01", "idempotency_key": "status-probe"},
        [{"id": "one", "availability": "ready"}])
    response = client.get(f"/api/experiments/runs/{batch}/status")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == batch and body["state"] == "queued"
    assert "sources" not in body and "request" not in body and "manifest" not in body
    assert [run["source"] for run in body["runs"]] == ["one"]
    assert "summary" not in body["runs"][0]
    assert body["counts"] == {"queued": 1}
    assert client.get("/api/experiments/runs/missing/status").status_code == 404


def test_start_validation_and_unknown_ids(app_client):
    client,_,_ = app_client
    for body in ({},[],{"start_date":"2022-01-01","end_date":"2021-01-01","idempotency_key":"x"}):
        assert client.post("/api/experiments/runs",json=body).status_code == 400
    assert client.post("/api/experiments/runs",content="{broken",headers={"content-type":"application/json"}).status_code == 400
    assert client.get("/api/experiments/runs/no-such-run").status_code == 404
    assert client.get("/api/experiments/sources/no-such-source").status_code == 404


def test_harness_workspaces_and_backtest_snapshots_are_folder_local(tmp_path, monkeypatch):
    from web import experiments

    service = ExperimentService(ExperimentStore(tmp_path))
    monkeypatch.setattr(experiments, "get_service", lambda: service)
    app = FastAPI()
    experiments.register_experiment_routes(app, None, None)
    client = TestClient(app)
    sources = {item["number"]: item["id"] for item in catalog()}
    first = sources[406]
    second = sources[167]
    route = f"/api/experiments/sources/{first}/harness"
    documents = route + "/documents"
    assert client.post(route).status_code == 401
    assert client.post(route + "/revision").status_code == 401
    assert client.get(documents).status_code == 401
    app.dependency_overrides[experiments.require_login] = lambda: "admin"
    assert client.get(documents).json() == {}
    with patch("web.experiments.settings.deepseek_harness_url", "http://127.0.0.1:3080"):
        path = Path(client.post(route).json()["path"])
        other = Path(client.post(f"/api/experiments/sources/{second}/harness").json()["path"])
        assert client.post("/api/experiments/sources/missing/harness").status_code == 404
        assert path.name == first and other.name == second
        assert (path / "native" / "exp_406_ema_panels.py").is_file()
        assert (path / "writeup.md").is_file()
        published_plan = (path / "plan.md").read_text(encoding="utf-8")
        assert client.get(documents).json() == {}
        (path / "writeup.md").write_text("Workspace writeup", encoding="utf-8")
        (path / "plan.md").write_text("Workspace plan", encoding="utf-8")
        current = client.get(documents)
        assert current.headers["cache-control"] == "no-store"
        assert current.json()["writeup"]["content"] == "Workspace writeup"
        assert current.json()["plan"]["content"] == "Workspace plan"
        (path / "plan.md").write_text("Second workspace plan", encoding="utf-8")
        assert client.get(documents).json()["plan"]["content"] == "Second workspace plan"
        assert client.get(f"/api/experiments/sources/{first}").json()["plan"] == published_plan
        assert client.get(f"/api/experiments/sources/{second}/harness/documents").json() == {}
        seed = service.store.workspace(first).draft_id
        before = (other / "notes.md").read_bytes()
        (path / "notes.md").write_text("Updated by the harness", encoding="utf-8")
        assert client.post(route).json()["path"] == str(path)
        assert (path / "notes.md").read_text(encoding="utf-8") == "Updated by the harness"
        assert (other / "notes.md").read_bytes() == before

    response = client.post(route + "/revision")
    assert response.status_code == 200
    reference = response.json()
    revision = service.store.revision(first, reference["revision_id"])
    assert revision.parent_id == seed
    assert revision.bundle.notes_md == b"Updated by the harness"
    assert reference["bundle_hash"] == revision.bundle_hash
    assert client.post(route + "/revision").json() == reference
    assert service.store.workspace(first).draft_id == seed
    (path / "notes.md").unlink()
    (path / "notes.md").symlink_to(other / "notes.md")
    assert client.post(route + "/revision").status_code == 400
    (path / "plan.md").unlink()
    (path / "plan.md").symlink_to(other / "plan.md")
    assert client.get(documents).status_code == 400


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
    assert saved_chart.json()["record"] == trade | {"record_kind": "trades"}
    assert any(level["title"] == "entry" for level in saved_chart.json()["levels"])
    entry_signal, = [s for s in lines if s["kind"] == "signals" and s["status"] == "entry-queued"
                     and s["variant"] == trade["variant"] and s["date"] == trade["signal_date"]]
    assert saved_chart.json()["event_evidence"] == entry_signal["evidence"]
    assert "entry_conditions" not in saved_chart.json()
    assert any(key.startswith("ema") for key in entry_signal["evidence"])
    for key, value in entry_signal["evidence"].items():
        if key.startswith("ema"):
            line, = [segment for segment in saved_chart.json()["segments"] if segment["label"] == key.upper()]
            values = {pt["time"]: pt["value"] for pt in line["data"]}
            assert values[trade["signal_date"]] == pytest.approx(value)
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
    batch = legacy_batch(service, key="holdout-test", holdout="2021-09-01")
    src = next(s["id"] for s in catalog() if s["number"] == 406)
    path = f"/api/experiments/runs/{batch['id']}/folders/{src}"
    assert batch["progress"]["evaluation"]["holdout_start"] == "2021-09-01"
    summary = client.get(path).json()["run"]["summary"]
    assert summary["trade_count"] and summary["holdout"]["trade_count"]
    rows = client.get(path+"/records?kind=holdout-trades&chronological=true").json()["rows"]
    assert rows and all(t["signal_date"] >= "2021-09-01" for t in rows)
    exported = [json.loads(line) for line in client.get(path+"/export").text.splitlines()]
    assert sum(row["kind"]=="holdout-trades" for row in exported) == len(rows)
    trade = next(t for t in rows if t["action"] == "BUY")
    cover, = [s for s in exported if s["kind"] == "holdout-signals" and s["status"] == "exit-queued" and s["variant"] == trade["variant"]
              and trade["entry_date"] <= s["date"] < trade["exit_date"]]
    chart = client.get(path+f"/chart?symbol=SPY&record={trade['cursor']}").json()
    assert [(m["text"], m["time"], m["position"]) for m in chart["markers"]] == [
        ("BUY signal", trade["signal_date"], "aboveBar"), ("Filled BUY", trade["entry_date"], "belowBar"),
        ("SELL signal", cover["date"], "belowBar"), ("Filled SELL", trade["exit_date"], "aboveBar")]
    # With a single symbol there is enough cash for every long opportunity.
    for holdout in (False, True):
        prefix = "holdout-" if holdout else ""
        accounts = client.get(path + "/cash-portfolios", params={"holdout": holdout}).json()["variants"]
        assert accounts.keys() == (summary["holdout"] if holdout else summary)["variants"].keys()
        for name, account in accounts.items():
            longs = [r for r in exported if r.get("variant") == name and r.get("action") == "BUY"]
            closed = [r for r in longs if r["kind"] == prefix + "trades"]
            opened = [r for r in longs if r["kind"] == prefix + "positions"]
            net = sum(r["pnl"] for r in closed) + sum(r["unrealized_pnl"] for r in opened)
            assert account["net_pnl"] == pytest.approx(net)
            assert (account["closed"], account["open"], account["skipped_cash"]) == (len(closed), len(opened), 0)


def test_cash_portfolio_reserves_at_decision_and_recycles_only_executed_proceeds(app_client):
    client, _, service = app_client
    store = service.store
    source = next(s for s in catalog() if s["number"] == 400)
    request = BatchRequest(start_date="2021-06-01", end_date="2021-06-11", initial_capital=100,
                           position_notional=100, idempotency_key="cash-portfolio")
    batch, _ = store.create(request.model_dump(mode="json"), [source])
    root = f"/api/experiments/runs/{batch}/folders/{source['id']}/cash-portfolios"
    assert client.get(root).status_code == 409
    variant = {"kind": "trades", "account_model": "independent-fixed-notional"}
    store.update_run(batch, source["id"], "completed", 3, {"variants": {"book": variant}})
    def record(symbol, day):
        return {"symbol": symbol, "action": "BUY", "variant": "book", "date": day, "status": "entry-queued"}
    def position(symbol, day, entry):
        return {"symbol": symbol, "action": "BUY", "variant": "book", "signal_date": day, "entry_date": entry,
                "entry_price": 49, "entry_fee": 1, "qty": 2}
    # ZZZ has a fill on June 2 but the alphabetically first order, AAA, expires.
    # Its reserved cash cannot be assigned retroactively to the successful order.
    store.save_result(batch, source["id"], "ZZZ", {"signals": [record("ZZZ", "2021-06-01")],
                      "positions": [{**position("ZZZ", "2021-06-01", "2021-06-02"), "current": 900}]})
    store.save_result(batch, source["id"], "AAA", {"signals": [record("AAA", "2021-06-01")]})
    # The June 3 order competes before the June 4 exit proceeds are known.
    store.save_result(batch, source["id"], "BBB", {"signals": [record("BBB", "2021-06-02")],
                      "trades": [{**position("BBB", "2021-06-02", "2021-06-03"),
                                  "exit_date": "2021-06-04", "exit_price": 55, "fees": 2, "pnl": 10}]})
    store.save_result(batch, source["id"], "CCC", {"signals": [record("CCC", "2021-06-03")]})
    store.save_result(batch, source["id"], "DDD", {"signals": [record("DDD", "2021-06-04")],
                      "positions": [{**position("DDD", "2021-06-04", "2021-06-07"), "current": 53}]})
    account = client.get(root).json()["variants"]["book"]
    assert account == {"initial_capital": 100, "ending_cash": 11, "open_value": 106, "ending_equity": 117,
                       "net_pnl": 17, "return_pct": 17, "realized_pnl": 10, "unrealized_pnl": 7,
                       "closed": 1, "open": 1, "skipped_cash": 2, "unfilled": 1}
    assert client.get(root, params={"holdout": True}).status_code == 400


def test_cash_portfolio_keeps_small_fill_gains_on_a_large_cash_balance():
    from analysis.experiment_portfolio import _allocate

    request = BatchRequest(start_date="2021-06-01", end_date="2021-06-11", initial_capital=1e12,
                           position_notional=1, idempotency_key="cash-precision")
    fill = {"entry_date": "2021-06-02", "qty": 1, "entry_price": .5, "entry_fee": .00001}
    closed = {**fill, "exit_date": "2021-06-03", "exit_price": .50005, "fees": .00002}
    opened = {**fill, "current": .50002}
    account = _allocate([("2021-06-01", "A", closed), ("2021-06-01", "B", opened)], request)
    assert account["realized_pnl"] == pytest.approx(.00003)
    assert account["unrealized_pnl"] == pytest.approx(.00001)
    assert account["net_pnl"] == pytest.approx(.00004)
    assert account["return_pct"] == pytest.approx(4e-15, abs=1e-25)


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
    entries = client.get("/api/experiments/catalog").json()["sources"]
    assert len(entries) == 450
    source = client.get(f"/api/experiments/sources/{job['id']}").json()
    assert source["rule_spec"]
    entry = next(entry for entry in entries if entry["id"] == job["id"])
    assert entry["import_state"] == source["import_state"] == "completed"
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


def test_import_batches_and_reuse_flag(app_client, monkeypatch):
    from core.experiments.imports import SourceImportService
    from core.test_experiment_imports import Generator, preparer
    from core.test_experiment_multi_source import URL_A, URL_B, URL_C

    client, _, service = app_client
    imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    service._imports = imports
    submit, submit_batches = imports.submit, imports.submit_batches
    monkeypatch.setattr(imports, "submit", lambda payload:submit(payload, background=False))
    monkeypatch.setattr(imports, "submit_batches",
                        lambda payload:submit_batches(payload, background=False))
    # A blank line starts a folder; bullets and numbering are ignored.
    response = client.post("/api/experiments/imports",
                           json={"batches":f"- {URL_A}\n2) {URL_B}\n\n{URL_C}"})
    assert response.status_code == 202, response.text
    payload = response.json()
    jobs = payload["jobs"]
    assert [job["state"] for job in jobs] == ["completed", "completed"]
    assert [len(job["sources"]) for job in jobs] == [2, 1]
    assert payload["reused"] == []
    assert client.post("/api/experiments/imports", json={"batches":"   "}).status_code == 400
    too_many = "\n\n".join(f"https://www.youtube.com/watch?v=dddddddddd{i}" for i in range(5))
    assert client.post("/api/experiments/imports", json={"batches":too_many}).status_code == 400
    # reuse skips links whose evidence exists and points at the existing folder.
    again = client.post("/api/experiments/imports", json={"urls":URL_A, "reuse":True})
    assert again.status_code == 202, again.text
    assert again.json()["reused_only"] is True
    assert again.json()["id"] == jobs[0]["id"]
    assert [item["identity"] for item in again.json()["reused"]] == ["youtube:aaaaaaaaaaa"]
    # Without the flag the same link still creates a new folder.
    assert client.post("/api/experiments/imports", json={"urls":URL_A}).json()["id"] != jobs[0]["id"]


def test_catalog_folders_are_hidden_not_deleted(app_client):
    client, _, service = app_client
    archived = next(s["id"] for s in catalog() if s["number"] == 48)
    total = len(client.get("/api/experiments/catalog").json()["sources"])
    assert client.delete(f"/api/experiments/sources/{archived}").json() == {"deleted": False, "hidden": True}
    remaining = client.get("/api/experiments/catalog").json()["sources"]
    assert len(remaining) == total - 1 and archived not in {s["id"] for s in remaining}
    assert client.get(f"/api/experiments/sources/{archived}").status_code == 404
    assert client.delete("/api/experiments/sources/no-such-source").status_code == 404
    assert client.post(f"/api/experiments/sources/{archived}/restore").json() == {"deleted": False, "hidden": False}
    assert len(client.get("/api/experiments/catalog").json()["sources"]) == total
    anonymous = TestClient(app_client[1])
    assert anonymous.delete(f"/api/experiments/sources/{archived}").status_code == 401


def test_hidden_folder_cannot_be_started(app_client):
    client, _, service = app_client
    archived = next(s["id"] for s in catalog() if s["number"] == 48)
    service.delete_source(archived)
    response = client.post("/api/experiments/runs", json={"start_date": "2021-06-01", "end_date": "2021-11-30",
                          "source_ids": [archived], "idempotency_key": "hidden-folder"})
    assert response.status_code == 400
    assert "Unknown selected experiment source" in response.json()["detail"]


def test_generated_folder_delete_removes_its_records_and_saved_batches_survive(app_client, monkeypatch):
    import time
    from core.experiments.imports import SourceImportService
    from core.test_experiment_imports import Generator, URL, preparer

    client, _, service = app_client
    imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    service._imports = imports
    submit = imports.submit
    monkeypatch.setattr(imports, "submit", lambda url:submit(url, background=False))
    job = client.post("/api/experiments/imports",json={"url":URL}).json()
    started = client.post("/api/experiments/runs",json={"start_date":"2021-06-01", "end_date":"2021-11-30",
                          "source_ids":[job["id"]], "position_notional":1000, "idempotency_key":"delete-generated"})
    batch = started.json()
    deadline = time.monotonic() + 5
    while batch["state"] in {"queued", "loading", "processing"} and time.monotonic() < deadline:
        time.sleep(.01)
        batch = client.get(f"/api/experiments/runs/{batch['id']}").json()
    assert batch["state"] == "completed"
    assert client.get(f"/api/experiments/sources/{job['id']}").json()["rule_spec"]
    assert client.delete(f"/api/experiments/sources/{job['id']}").json() == {"deleted": True, "hidden": False}
    assert client.get(f"/api/experiments/sources/{job['id']}").status_code == 404
    assert job["id"] not in {s["id"] for s in client.get("/api/experiments/catalog").json()["sources"]}
    assert client.get(f"/api/experiments/imports/{job['id']}").status_code == 404
    assert not (service.store.root / "sources" / job["id"]).exists()
    saved = client.get(f"/api/experiments/runs/{batch['id']}/folders/{job['id']}")
    assert saved.status_code == 200
    assert saved.json()["run"]["state"] == "completed"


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
    new_job = client.post("/api/experiments/imports",json={"url":URL}).json()
    assert new_job["id"] != job["id"] and new_job["attempt"] == 1
    assert new_job["state"] == "blocked"


def test_trade_dna_chart_preserves_confirmed_levels_and_cover_reason(app_client):
    from core.test_trade_dna import setup_tape

    client, _, service = app_client
    history, signal = setup_tape()
    history[signal+2]["low"] = 79
    service.loader = lambda *_: history
    source = next(s["id"] for s in catalog() if s["number"] == 115)
    batch = service.submit(BatchRequest(start_date=history[signal]["date"], end_date=history[signal+2]["date"],
        short_policy="assume-borrow", source_ids=[source], idempotency_key="weekly-daily-chart"), background=False)
    path = f"/api/experiments/runs/{batch['id']}/folders/{source}"
    trade, = client.get(path+"/records?kind=trades").json()["rows"]
    chart = client.get(path+f"/chart?symbol=SPY&record={trade['cursor']}").json()
    assert [(m["text"], m["time"]) for m in chart["markers"]] == [
        ("SELL signal", history[signal]["date"]), ("Filled SELL", trade["entry_date"]),
        ("Support target touched", trade["exit_date"]), ("Filled BUY", trade["exit_date"])]
    levels = {item["title"]: item["price"] for item in chart["levels"]}
    assert levels["stop"] == pytest.approx(108.2*1.001)
    assert levels["Weekly resistance"] == 108 and levels["target"] == 80
    assert chart["event_evidence"]["consolidation_start"] == history[signal-2]["date"]


def test_native_ema_chart_reads_saved_program_output(app_client):
    from core.independent_experiments import exp_406_ema_panels
    from core.test_independent_experiments import fixture_inputs, raw_daily

    client, _, service = app_client
    inputs = fixture_inputs("406")
    service.loader = lambda *_: raw_daily(inputs)
    source = exp_406_ema_panels.SOURCE_ID
    batch = service.submit(BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                                        source_ids=[source], idempotency_key="native-chart"), background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{source}"
    saved = service.store.result(batch["id"], source, inputs.symbol)
    native = client.get(root).json()["source"]["native"]
    assert native["label"] == "custom code"
    assert any("3% stop loss" in assumption for assumption in native["assumptions"])
    records = client.get(root + "/records?kind=trades").json()["rows"]
    stopped = [row for row in records if row["exit_reason"] == "stop-loss"]
    assert stopped and all(row["stop_loss"] == pytest.approx(row["entry_price"] * .97) for row in stopped)
    record, = [row for row in records if row["exit_reason"] == "signal-next-open"]
    assert record["signal_time"] < record["entry_time"] < record["exit_time"]
    with patch("data.history.load_daily_bars", side_effect=AssertionError("Chart must use frozen data")):
        card = client.get(root + f"/chart?symbol=SPY&record={record['cursor']}")
        assert card.status_code == 200, card.text
        assert card.json()["custom_chart"] == saved["custom_chart"]
        assert card.json()["record"] == record | {"record_kind": "trades"}
        assert card.json()["event_evidence"] == record["evidence"]
        crossover, filter_100, fill = card.json()["entry_conditions"]
        assert crossover["label"] == "Daily EMA crossover"
        assert "No EMA 10/50 up-cross" in crossover["detail"]
        assert "was above EMA 100" in filter_100["detail"]
        assert "Either condition can trigger entry" in filter_100["detail"]
        assert "later session open" in fill["detail"]
        overview = client.get(root + "/chart?symbol=SPY").json()
        assert overview["custom_chart"] == saved["custom_chart"]
        assert "entry_conditions" not in overview
    signals = client.get(root + "/records?kind=signals").json()["rows"]
    comparison = next(row for row in signals if row["variant"] == exp_406_ema_panels.FILTERED_PANEL)
    chart = client.get(root + f"/chart?symbol=SPY&record={comparison['cursor']}").json()["custom_chart"]
    panel = chart["panels"][2]
    assert "Research comparison" in panel["title"] and "AND" in panel["title"]
    expected = [(row["time"], row["status"]) for row in saved["signals"]
                if row["variant"] == comparison["variant"] and row["status"] in {"entry-queued", "exit-queued"}]
    assert [(m["time"], m["text"]) for m in panel["markers"]] == [
        (time, "ENTRY" if status == "entry-queued" else "EXIT") for time, status in expected]
    assert panel["markers"] != saved["custom_chart"]["panels"][2]["markers"]
    exported = client.get(root + "/export")
    assert json.loads(exported.text.splitlines()[0])["source"]["native"]["label"] == "custom code"


@pytest.mark.parametrize("explicit_empty", [False, True])
def test_start_all_forms_include_native_ordinary_and_blocked_rows(app_client, tmp_path, explicit_empty):
    from core.independent_experiments.registry import PROGRAMS
    from core.test_independent_experiments import _mixed_service

    client, _, current = app_client
    service, request, reads = _mixed_service(tmp_path / "fixture")
    current.loader = service.loader
    current.stream_loader = service.stream_loader
    current.total_threads = service.total_threads
    request = request.model_dump(mode="json")
    if not explicit_empty:
        request.pop("source_ids")
    response = client.post("/api/experiments/runs", json=request)
    assert response.status_code == 202, response.text
    batch_id = response.json()["id"]
    url = f"/api/experiments/runs/{batch_id}"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        batch = client.get(url).json()
        if batch["state"] not in {"queued", "loading", "processing"}:
            break
        time.sleep(0.025)
    assert batch["state"] == "completed-with-blockers"
    assert batch["progress"]["custom_workers"] == 6
    ready = [s for s in batch["sources"] if s.get("availability") == "ready"]
    assert batch["progress"]["ordinary_workers"] == len([s for s in ready if not s.get("native")])
    assert len(reads) == 1
    manifest = {s["id"]: s for s in batch["sources"]}
    assert {key for key, s in manifest.items() if s.get("native")} == PROGRAMS.keys()
    assert len(batch["sources"]) == len(batch["runs"]) == 449
    by_id = {row["source"]: row for row in batch["runs"]}
    assert all(row["batch"] == batch_id for row in by_id.values())
    assert by_id[next(key for key in by_id if key.startswith("040-"))]["state"] == "completed"
    assert by_id[next(key for key in by_id if key.startswith("442-"))]["state"] == "blocked"
    for key in PROGRAMS:
        assert by_id[key]["state"] == "completed"
        folder = f"{url}/folders/{key}"
        chart = client.get(folder + "/chart", params={"symbol": "SPY"}).json()["custom_chart"]
        assert chart["implementation"] == "custom code"
        assert _unannotated(chart) == _unannotated(current.store.result(batch_id, key, "SPY")["custom_chart"])
        records = client.get(folder + "/records", params={"kind": "signals"}).json()["rows"]
        assert by_id[key]["summary"]["kind"] == manifest[key]["native"]["kind"]
        assert all(row["first_known_at"] for row in records)


def test_native_indicator_keeps_chart_without_signals_and_exports_frozen_result(app_client, monkeypatch):
    from core.independent_experiments.exp_353_ema_pullback import SOURCE_ID
    from core.independent_experiments.registry import DESCRIPTORS, PROGRAMS
    from core.test_independent_experiments import fixture_inputs

    client, _, service = app_client
    fixture = fixture_inputs("353")
    stream = fixture.stream("1h")
    flat = stream.model_copy(update={"bars": tuple(
        bar.model_copy(update={"open": 100.0, "close": 100.0, "high": 101.0, "low": 99.0})
        for bar in stream.bars)})
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(
        flat if interval == "1h" else fixture.stream(interval) for interval in intervals)
    batch = service.submit(BatchRequest(start_date=fixture.start_date, end_date=fixture.end_date,
                                        source_ids=[SOURCE_ID], idempotency_key="no-signal"), background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{SOURCE_ID}"
    saved = service.store.result(batch["id"], SOURCE_ID, "SPY")
    assert batch["state"] == "completed"
    assert saved["performance"] == {
        "bullish-alignment": {"net_pnl": 0, "win_rate": None},
        "bullish-alignment-ema20-exit": {"net_pnl": 0, "win_rate": None},
    }
    assert saved["trades"] == saved["signals"] == []
    detail = client.get(root).json()
    assert detail["run"]["summary"]["chart_symbols"] == ["SPY"]
    assert detail["source"]["native"]["label"] == "custom code"
    assert client.get(root + "/records?kind=signals").json()["rows"] == []

    def forbidden(*args, **kwargs):
        pytest.fail("Reopening a chart must use the saved output")

    monkeypatch.setitem(PROGRAMS, SOURCE_ID, forbidden)
    monkeypatch.setitem(DESCRIPTORS, SOURCE_ID, {**DESCRIPTORS[SOURCE_ID], "code_sha256": "changed"})
    service.stream_loader = service.loader = forbidden
    response = client.get(root + "/chart", params={"symbol": "SPY", "sample": "training"})
    assert response.status_code == 200, response.text
    assert response.json()["custom_chart"] == saved["custom_chart"]
    exported = [json.loads(text) for text in client.get(root + "/export").text.splitlines()]
    manifest, result = exported
    assert manifest["source"]["native"]["code_sha256"] == saved["custom_chart"]["code_sha256"]
    assert result["kind"] == "custom-result" and result["implementation"] == "custom code"
    assert result["custom_chart"] == saved["custom_chart"]
    assert result["performance"] == saved["performance"] and result["input_digests"] == saved["input_digests"]


@pytest.mark.parametrize("at_open", [False, True])
def test_048_resting_limit_chart_and_shared_cash_keep_the_touch_bar(app_client, at_open):
    from core.independent_experiments.exp_048_fvg_retest import SOURCE_ID
    from core.test_independent_experiments import _change_bar, fixture_inputs, with_fvg_swings

    client, _, service = app_client
    inputs = with_fvg_swings(fixture_inputs("048"))
    first_return, touch = inputs.stream("15m").bars[12:14]
    inputs = _change_bar(inputs, "15m", first_return.opened_at, low=104.5)
    inputs = _change_bar(inputs, "15m", touch.opened_at, open=101 if at_open else touch.open,
                         low=96, close=98, high=111)
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(inputs.stream(i) for i in intervals)
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                           source_ids=[SOURCE_ID], idempotency_key="midpoint-limit-chart", participation=0.1)
    batch = service.submit(request, background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{SOURCE_ID}"
    trade, = client.get(root + "/records?kind=trades").json()["rows"]
    assert trade["variant"] == "fvg-1h-midpoint-limit-sweep-bos" and trade["exit_reason"] == "stop-loss"
    assert trade["entry_time"] == (touch.opened_at if at_open else touch.closed_at)
    assert trade["exit_time"] == touch.closed_at
    response = client.get(root + "/chart", params={"symbol": inputs.symbol, "record": trade["cursor"]})
    assert response.status_code == 200, response.text
    chart = response.json()
    assert chart["record"]["entry_bar_time"] == touch.opened_at
    entry = {row["label"]: row["detail"] for row in chart["entry_conditions"]}
    assert "1h candles formed a bullish fair value gap" in entry["Gap formation"]
    assert "swept the prior swing" in entry["Sweep and structure break"]
    assert "required >50%" in entry["Lower-timeframe confirmation"]
    assert "armed at the gap midpoint (102)" in entry["Midpoint limit"]
    assert ("15m open (101)" if at_open else "during the 15m candle (low 96)") in entry["Midpoint limit"]
    retests = next(panel for panel in chart["custom_chart"]["panels"] if panel["id"] == "fvg-retests")
    assert set(retests["trade_variants"]) == {"fvg-1h-sweep-bos", "fvg-1h-midpoint-limit-sweep-bos"}
    assert retests["show_trade_bracket"]
    accounts = client.get(root + "/cash-portfolios")
    assert accounts.status_code == 200, accounts.text
    variants = accounts.json()["variants"]
    assert variants["fvg-1h-sweep-bos"]["closed"] == 0
    limit = variants[trade["variant"]]
    assert limit["closed"] == 1 and limit["realized_pnl"] == pytest.approx(trade["pnl"])


def test_048_dale_saved_chart_explains_original_limit(app_client):
    from core.independent_experiments.exp_048_fvg_retest import DALE, SOURCE_ID
    from core.test_independent_experiments import dale_inputs

    client, _, service = app_client
    inputs = dale_inputs()
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(inputs.stream(i) for i in intervals)
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                           source_ids=[SOURCE_ID], idempotency_key="dale-chart")
    batch = service.submit(request, background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{SOURCE_ID}"
    trade, = client.get(root + "/records?kind=trades").json()["rows"]
    assert trade["variant"] == DALE
    response = client.get(root + "/chart", params={"symbol": inputs.symbol, "record": trade["cursor"]})
    assert response.status_code == 200, response.text
    chart = response.json()
    entry = {row["label"]: row["detail"] for row in chart["entry_conditions"]}
    assert "2 bullish 30m gaps" in entry["Gap formation"]
    assert "20 bins" in entry["Volume profile estimate"]
    assert "first candle’s high (100)" in entry["Candle 1 limit"]
    assert "Midpoint limit" not in entry
    assert chart["custom_chart"]["candles"]["30m"]
    assert chart["event_evidence"]["limit_price"] == 100


def test_110_selected_signal_chart(app_client):
    from core.independent_experiments.exp_110_prior_day_box import SOURCE_ID
    from core.test_independent_experiments import qualified_box_inputs

    client, _, service = app_client
    inputs, _ = qualified_box_inputs()
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(inputs.stream(i) for i in intervals)
    request = BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date, source_ids=[SOURCE_ID],
                           idempotency_key="prior-day-box-chart")
    batch = service.submit(request, background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{SOURCE_ID}"
    records = client.get(root + "/records", params={"kind": "signals"}).json()["rows"]
    summary = client.get(root).json()["run"]["summary"]
    assert summary["kind"] == "trades" and summary["signal_count"] == 4
    assert summary["trade_count"] == 2
    assert sum(record["status"] == "ineligible" for record in records) == 2
    for name in ("daily-range-reversal", "daily-range-reversal-2r"):
        assert summary["variants"][name]["net_pnl"] > 0
        assert summary["variants"][name]["win_rate"] == 1.0
    row = next(record for record in records if record["status"] == "entry-queued")
    response = client.get(root + "/chart", params={"symbol": row["symbol"], "record": row["cursor"]})
    assert response.status_code == 200, response.text
    assert "entry_conditions" not in response.json()
    panel, = response.json()["custom_chart"]["panels"]
    assert any(m["time"] == row["time"] and m["text"] == "Video long setup" for m in panel["markers"])
    trade = client.get(root + "/records?kind=trades").json()["rows"][0]
    chart = client.get(root + "/chart", params={"symbol": trade["symbol"], "record": trade["cursor"]}).json()
    entry = {item["label"]: item["detail"] for item in chart["entry_conditions"]}
    assert "opened at 111" in entry["Prior-day range"]
    assert "bullish engulfing reached the lower quarter (low 104, boundary 105)" in entry["15m reversal"]
    assert "Volume was 400" in entry["Volume and cooldown"]


def test_353_pullback_chart_keeps_the_research_signal_and_fill_timestamps(app_client):
    from core.independent_experiments.exp_353_ema_pullback import SOURCE_ID
    from core.test_independent_experiments import _change_bar, fixture_inputs

    client, _, service = app_client
    inputs = fixture_inputs("353")
    setup, fill, failure, following = inputs.stream("1h").bars[112:116]
    inputs = _change_bar(inputs, "1h", failure.opened_at, close=99.9, low=99.6)
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(inputs.stream(i) for i in intervals)
    batch = service.submit(BatchRequest(start_date=inputs.start_date, end_date=inputs.end_date,
                                        source_ids=[SOURCE_ID], idempotency_key="pullback-chart"), background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{SOURCE_ID}"
    trade, = [row for row in client.get(root + "/records?kind=trades").json()["rows"]
              if row["variant"] == "bullish-alignment"]
    response = client.get(root + "/chart", params={"symbol": inputs.symbol, "record": trade["cursor"]})
    assert response.status_code == 200, response.text
    record = response.json()["record"]
    assert (record["signal_time"], record["entry_time"], record["exit_time"]) == (
        setup.available_at, fill.opened_at, following.opened_at,
    )
    assert record["exit_trigger"]["close_below_ema50"]
    entry = {item["label"]: item["detail"] for item in response.json()["entry_conditions"]}
    assert "two consecutive 1h candles" in entry["Bullish alignment"]
    assert f"closed at {setup.close:.8g}, above both its open ({setup.open:.8g})" in entry["Fresh pullback"]
    panel, = response.json()["custom_chart"]["panels"]
    buy, = panel["markers"]
    assert buy["text"] == "Research BUY" and buy["time"] == setup.opened_at
    assert panel["reference_buy_callouts"]["count"] == 3


@pytest.mark.parametrize("number", ["056", "145"])
def test_native_holdout_record_selects_its_frozen_timestamped_chart(app_client, number):
    from core.independent_experiments.registry import PROGRAMS
    from core.test_independent_experiments import _change_bar, fixture_inputs

    client, _, service = app_client
    source_id, = [key for key in PROGRAMS if key.startswith(number + "-")]
    fixture = fixture_inputs(number)
    bars = fixture.stream("4h").bars
    fixture = _change_bar(fixture, "4h", bars[51].opened_at, high=112)
    fixture = _change_bar(fixture, "4h", bars[54].opened_at, high=113)
    split = date.fromisoformat("2025-03-26")
    service.loader = lambda *_: []
    service.stream_loader = lambda _, __, intervals, **kwargs: tuple(fixture.stream(i) for i in intervals)
    batch = service.submit(BatchRequest(start_date=fixture.start_date, end_date=fixture.end_date,
                                        holdout_start=split, source_ids=[source_id], idempotency_key="native-holdout",
                                        short_policy="assume-borrow"),
                           background=False)
    root = f"/api/experiments/runs/{batch['id']}/folders/{source_id}"
    saved = service.store.result(batch["id"], source_id, "SPY")
    record = client.get(root + "/records?kind=holdout-signals&limit=1&chronological=true").json()
    cursor = record["rows"][0]["cursor"]
    assert [row["timestamp"] for row in record["rows"]] == sorted(row["timestamp"] for row in record["rows"])
    assert record["next"]
    later = client.get(root + f"/records?kind=holdout-signals&chronological=true&after={record['next']}").json()
    assert later["rows"][0]["timestamp"] >= record["rows"][0]["timestamp"]
    training_chart = client.get(root + "/chart?symbol=SPY").json()["custom_chart"]
    assert _unannotated(training_chart) == _unannotated(saved["custom_chart"])
    guide, = training_chart["panels"][0]["guides"]
    assert guide["kind"] == "highs" and guide["first_known_at"] == bars[55].available_at
    response = client.get(root + f"/chart?symbol=SPY&sample=training&record={cursor}")
    assert response.status_code == 200, response.text
    assert _unannotated(response.json()["custom_chart"]) == _unannotated(saved["holdout"]["custom_chart"])
    assert guide not in response.json()["custom_chart"]["panels"][0]["guides"]
    assert client.get(root + f"/chart?symbol=QQQ&record={cursor}").status_code == 400
    trade, = [row for row in client.get(root + "/records?kind=holdout-trades").json()["rows"]
              if row["variant"] == "z-reversion-short"]
    response = client.get(root + f"/chart?symbol=SPY&record={trade['cursor']}")
    assert response.status_code == 200, response.text
    assert response.json()["custom_chart"]["sample"] == "holdout"
    assert response.json()["event_evidence"] == trade["evidence"]
    reversion = response.json()["entry_conditions"][0]
    assert reversion["label"] == "Fresh mean-reversion signal"
    assert "strictly between 2 and 2.5, with negative momentum" in reversion["detail"]
    samples = [json.loads(text) for text in client.get(root + "/export").text.splitlines()]
    exports = [row for row in samples if row["kind"] == "custom-result"]
    assert [row["sample"] for row in exports] == ["training", "holdout"]
    for output in exports:
        expected = saved if output["sample"] == "training" else saved["holdout"]
        assert output["custom_chart"] == expected["custom_chart"]


def test_writeup_versions_api(app_client, writeup_postgres):
    client, app, service = app_client
    service.writeups = writeup_postgres
    source, other = service.catalog()[:2]
    root = f"/api/experiments/sources/{source['id']}/writeup"
    other_root = f"/api/experiments/sources/{other['id']}/writeup"
    anon = TestClient(app)
    for path in ("/versions", "/versions/1", "/diff?from=1&to=1"):
        assert anon.get(root + path).status_code == 401
    for path in ("/versions", "/versions/1/restore"):
        assert anon.post(root + path, json={}).status_code == 401
    assert client.get(root + "/versions").json()["current_version"] == 1
    assert client.get("/api/experiments/sources/no-such-source/writeup/versions").status_code == 404
    assert client.get(root + "/versions/99").status_code == 404
    assert client.get(root + "/diff?from=1&to=99").status_code == 404
    assert client.get(root + "/diff?from=0&to=1").status_code == 400
    baseline = client.get(root + "/versions/1").json()
    for invalid in ({}, {"content": "  ", "author": "A"}, {"content": "text", "author": ""},
                    {"content": baseline["content"], "author": "A"}, {"content": "text", "author": "A" * 101},
                    {"content": "text", "author": "A", "note": "A" * 301}, {"content": "A" * 500_001, "author": "A"}):
        assert client.post(root + "/versions", json=invalid).status_code == 400
    assert client.post(root + "/versions", content="plain").status_code == 400
    assert client.post(root + "/versions", content="{", headers={"content-type": "application/json"}).status_code == 400

    save = client.post(root + "/versions", json={"content": "keep\nremove\nlast", "note": "Edit", "author": "Ada"})
    assert save.status_code == 201
    assert save.headers["content-type"] == "application/json"
    assert save.json()["version"] == 2
    assert client.get(other_root + "/versions/2").status_code == 404
    assert client.get(f"/api/experiments/sources/{source['id']}").json()["writeup"] == save.json()["content"]
    assert client.post(root + "/versions", json={"content": "keep\nadd\nlast\n", "author": "Ada"}).status_code == 201
    history = client.get(root + "/versions").json()
    assert history["current_version"] == 3
    assert [(v["version"], v["lines"]) for v in history["versions"][:2]] == [(3, 3), (2, 3)]
    assert history["versions"][1]["note"] == "Edit"
    assert history["versions"][1]["author"] == "Ada" and history["versions"][1]["saved_at"]
    assert client.get(root + "/diff?from=2&to=3").json()["diff"] == (
        "--- a/writeup.md\n+++ b/writeup.md\n@@ -1,3 +1,3 @@\n keep\n-remove\n-last\n"
        "\\ No newline at end of file\n+add\n+last\n"
    )
    assert client.post(root + "/versions/99/restore", json={"author": "Ada"}).status_code == 404
    assert client.post(root + "/versions/3/restore", json={"author": "Ada"}).status_code == 400
    restored = client.post(root + "/versions/1/restore", json={"author": "Ada"})
    assert restored.status_code == 201
    assert restored.json()["version"] == 4 and restored.json()["content"] == baseline["content"]
    assert client.get(root + "/versions/2").json() == save.json()


def test_multi_source_validation_and_partial_publish_routes(app_client, monkeypatch):
    from core.experiments.imports import SourceImportService
    from core.test_experiment_multi_source import (FETCH_B, MultiGenerator, PinePreparer, URL_A,
                                                   URL_B, URL_PINE, VideoPreparer)

    client, app, service = app_client
    imports = SourceImportService(service.store, generator=MultiGenerator(),
                                  preparer=VideoPreparer(), script_preparer=PinePreparer())
    service._imports = imports
    submit = imports.submit
    monkeypatch.setattr(imports, "submit", lambda payload: submit(payload, background=False))
    anonymous = TestClient(app)
    assert anonymous.post("/api/experiments/imports", json={"urls": URL_A}).status_code == 401
    rejected = client.post("/api/experiments/imports",
                           json={"urls": "https://youtu.be/a, https://www.tradingview.com/chart/x/, nonsense"})
    assert rejected.status_code == 400
    assert [error["slot"] for error in rejected.json()["errors"]] == [2, 3]
    assert client.get("/api/experiments/imports").json()["imports"] == []
    response = client.post("/api/experiments/imports", json={"urls": [URL_A, URL_PINE]})
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["state"] == "completed" and job["coverage"] == "full"
    assert [(item["member_id"], item["kind"]) for item in job["sources"]] == [
        ("s01", "video"), ("s02", "pine")]
    detail = client.get(f"/api/experiments/imports/{job['id']}").json()
    assert detail["sources"][1]["state"] in {"ready", "published"} and detail["attempt"] == 1
    assert client.get(f"/api/experiments/imports/{job['id']}/files/evidence/s02/source.pine").status_code == 200
    snapshot_path = f"/api/experiments/imports/{job['id']}/sources/s02/snapshot"
    assert anonymous.post(snapshot_path, json={"pine": "//@version=6"}).status_code == 401
    assert client.post(snapshot_path, json={"pine": "//@version=6\nindicator(\'x\')",
                                           "visibility": "open"}).status_code == 200
    assert client.post(snapshot_path, json={"pine": "x", "extra": 1}).status_code in {400, 422}
    assert client.post(f"/api/experiments/imports/{job['id']}/sources/s01/snapshot",
                       json={"pine": "x"}).status_code == 400
    assert client.post(f"/api/experiments/imports/{job['id']}/sources/nope/snapshot",
                       json={"pine": "x"}).status_code == 404

    partial_imports = SourceImportService(service.store, generator=MultiGenerator(),
                                          preparer=VideoPreparer(fail={FETCH_B}),
                                          script_preparer=PinePreparer())
    service._imports = partial_imports
    submit_partial = partial_imports.submit
    monkeypatch.setattr(partial_imports, "submit", lambda payload: submit_partial(payload, background=False))
    publish_partial = partial_imports.publish_partial
    monkeypatch.setattr(partial_imports, "publish_partial",
                        lambda identity, **kw: publish_partial(identity, **kw, background=False))
    parked = client.post("/api/experiments/imports", json={"urls": [URL_A, URL_B]}).json()
    assert parked["state"] == "awaiting_partial_decision" and parked["ready_count"] == 1
    path = f"/api/experiments/imports/{parked['id']}"
    assert anonymous.post(path + "/publish-partial",
                          json={"attempt": parked["attempt"],
                                "progress_revision": parked["progress_revision"]}).status_code == 401
    published = client.post(path + "/publish-partial",
                            json={"attempt": parked["attempt"],
                                  "progress_revision": parked["progress_revision"]})
    assert published.status_code == 202, published.text
    assert published.json()["state"] == "completed" and published.json()["coverage"] == "partial"
    assert client.post(path + "/publish-partial",
                       json={"attempt": parked["attempt"],
                             "progress_revision": parked["progress_revision"]}).status_code == 409
