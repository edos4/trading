"""Authenticated Experiments page and isolated batch APIs."""
from __future__ import annotations

import asyncio
import json
import math
import re
from bisect import bisect_left
from datetime import date, timedelta
from typing import Literal

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

from analysis.experiment_portfolio import cash_portfolios
from config import settings
from core.experiments import adapters
from core.experiments.coding_context import MAX_INSTRUCTION_CHARS, RunReference
from core.experiments.coding_usage import CodingUsage
from core.experiments.comparisons import comparison_detail, start_comparison
from core.experiments.contracts import BatchRequest, CheckpointName, ExpectedParent, RevisionId, Sha256, SourceId
from core.experiments.git_export import GitExporter
from core.experiments.harness import harness_documents, open_harness_workspace, snapshot_harness_strategy
from core.experiments.service import get_service
from core.experiments.store import Conflict
from core.experiments.writeups import MAX_CONTENT, VersionNumber, WriteupEdit, WriteupMetadata, WriteupStorageError
from core.independent_experiments import exp_056_rolling_z, exp_406_ema_panels
from core.market import default_market, get_market
from web.auth import require_login
from web.experiment_entry import trade_entry
from web.experiment_z_chart import trade_chart as z_trade_chart
from utils.logger import log


KINDS = {"signals", "trades", "positions", "outcomes", "logs"}


def _fill_stamp(bars: list[dict], stamp: object) -> int | None:
    """Snap a fill timestamp to the panel bar that contains it."""
    if stamp is None or not bars:
        return None
    try:
        target = float(stamp)
    except (TypeError, ValueError):
        return None
    index = bisect_left([bar["time"] for bar in bars], target)
    if index < len(bars) and bars[index]["time"] == target:
        return bars[index]["time"]
    return bars[index - 1]["time"] if index else bars[0]["time"]


def _fill_price(value: object) -> str | None:
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _price_chart_fills(saved: dict) -> dict:
    """Mark every saved fill on the trade panel so a folder chart shows where."""
    chart = saved["custom_chart"]
    holdings = [*saved.get("trades", ()), *saved.get("positions", ())]
    panels = []
    for panel in chart["panels"]:
        variants = set(panel.get("trade_variants", ()))
        bars = chart.get("candles", {}).get(panel.get("interval")) or []
        markers = list(panel.get("markers", ()))
        if variants and bars:
            seen = {(item.get("time"), item.get("text"), item.get("position")) for item in markers}
            for holding in holdings:
                if holding.get("variant") not in variants:
                    continue
                action = holding.get("action")
                fills = [(holding.get("entry_bar_time") or holding.get("entry_time"),
                          action, holding.get("entry_price"))]
                if holding.get("exit_price") is not None:
                    fills.append((holding.get("time") or holding.get("exit_time"),
                                  "SELL" if action == "BUY" else "BUY", holding.get("exit_price")))
                for stamp, side, price in fills:
                    time, label = _fill_stamp(bars, stamp), _fill_price(price)
                    if time is None or label is None:
                        continue
                    marker = {"time": time, "text": f"{'Buy' if side == 'BUY' else 'Sell'} fill {label}",
                              "color": "#77c9ff" if side == "BUY" else "#ff9da9", "shape": "circle",
                              "position": "belowBar" if side == "BUY" else "aboveBar"}
                    key = (marker["time"], marker["text"], marker["position"])
                    if key not in seen:
                        markers.append(marker)
                        seen.add(key)
        panels.append({**panel, "markers": markers})
    return {**chart, "panels": panels}


def _native_chart(saved: dict, *, show_all_fills: bool, variant: str | None = None) -> dict | None:
    """Annotate the saved chart using decisions and fills from its own sample."""
    chart = saved["custom_chart"]
    if chart and chart["source_id"] == exp_406_ema_panels.SOURCE_ID and variant == exp_406_ema_panels.FILTERED_PANEL:
        panels = []
        for panel in chart["panels"]:
            if variant in panel.get("trade_variants", ()):
                panel = {**panel, "title": "Research comparison · 10/50 up-cross AND close above EMA 100",
                         "markers": exp_406_ema_panels.decision_markers(saved["signals"], variant)}
            panels.append(panel)
        return {**chart, "panels": panels}
    if not chart:
        return chart
    if chart["layout"] == "price":
        return _price_chart_fills(saved) if show_all_fills else chart
    if chart["layout"] != "oscillator":
        return chart
    purposes = {"entry-queued": "entry", "exit-queued": "exit", "ineligible": "blocked"}
    panels = []
    for panel in chart["panels"]:
        variants = set(panel.get("trade_variants", []))
        markers = list(panel.get("markers", []))
        for signal in saved["signals"]:
            purpose = purposes.get(signal["status"])
            if signal["variant"] not in variants or purpose is None:
                continue
            buy = signal["action"] == "BUY"
            markers.append({"time": signal["time"], "text": f"{'Buy' if buy else 'Sell'} {purpose}",
                            "color": "#aeb8c8" if purpose == "blocked" else ("#32ffd1" if buy else "#ff6978"),
                            "shape": "arrowUp" if buy else "arrowDown",
                            "position": "belowBar" if buy else "aboveBar"})
        if show_all_fills:
            for holding in (*saved["trades"], *saved["positions"]):
                if holding["variant"] not in variants:
                    continue
                long = holding["action"] == "BUY"
                fills = [(holding.get("entry_bar_time", holding["entry_time"]), long)]
                if "exit_time" in holding:
                    fills.append((holding["time"], not long))
                for stamp, buy in fills:
                    markers.append({"time": stamp, "text": "Buy fill" if buy else "Sell fill",
                                    "color": "#77c9ff", "shape": "circle",
                                    "position": "belowBar" if buy else "aboveBar"})
        panels.append({**panel, "markers": markers})
    return {**chart, "panels": panels}


def _study_price_lines(source: dict, record: dict, readings: dict | None, frame, visible: set[str]) -> list[dict]:
    """Draw native price indicators only when their values match the frozen decision."""
    if source.get("revision") or source.get("number") not in adapters.SPECS or not readings:
        return []
    definition = adapters.definition(source["number"])
    if any(source.get(key) != definition[key] for key in ("policy_id", "adapter_version")):
        return []
    keys = [key for key in readings if re.fullmatch(r"(?:d?ema|sma)[0-9]+(?:_(?:high|low|close))?|prior_(?:[0-9]+_)?(?:high|low|midpoint)", key)]
    if not keys:
        return []
    panel = next((v for v in adapters.variants(source["number"], frame) if v.name == record.get("variant")), None)
    if panel is None:
        return []
    dates = frame.index.strftime("%Y-%m-%d")
    day = record.get("signal_date") or record.get("date")
    if day not in dates:
        return []
    computed = panel.evidence(dates.get_loc(day))
    if any(readings[key] is None or computed.get(key) is None or
           not math.isclose(computed[key], readings[key], rel_tol=1e-10, abs_tol=1e-12) for key in keys):
        return []
    points = [(d, panel.evidence(i)) for i, d in enumerate(dates) if d in visible and i >= panel.warmup]
    colors = ("#66bdfa", "#e2af5e", "#b38ae4")
    return [{"label": key.replace("_", " ").upper(), "color": colors[j % len(colors)], "width": 1,
             "data": [{"time": d, "value": value[key]} for d, value in points
                      if value[key] is not None and math.isfinite(value[key])]}
            for j, key in enumerate(keys)]


class SubmissionRequest(BaseModel):
    """One URL, a pasted list, or blank-line-separated groups (one folder each)."""

    model_config = ConfigDict(extra="forbid")
    url: str | None = Field(default=None, min_length=1, max_length=64 * 1024)
    urls: str | list[str] | None = None
    batches: str | None = Field(default=None, max_length=64 * 1024)
    # Skip links whose evidence already exists instead of generating a new folder.
    reuse: bool = False

    @model_validator(mode="after")
    def one_field(self) -> SubmissionRequest:
        provided = [value for value in (self.url, self.urls, self.batches) if value is not None]
        if len(provided) != 1:
            raise ValueError('Provide exactly one of "url", "urls" or "batches"')
        return self


class PublishPartial(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt: int = Field(ge=1)
    progress_revision: int = Field(ge=1)


class PineSnapshotRequest(BaseModel):
    """An operator-supplied, authorized TradingView source snapshot."""

    model_config = ConfigDict(extra="forbid")
    pine: str = Field(default="", max_length=512 * 1024)
    publication_id: str | None = Field(default=None, max_length=80)
    url_id: str | None = Field(default=None, max_length=80)
    revision: str | int | None = None
    title: str | None = Field(default=None, max_length=200)
    author: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=20000)
    visibility: Literal["open", "protected", "invite_only", "unknown"] | None = None
    access: str | None = Field(default=None, max_length=80)
    verification: str | None = Field(default=None, max_length=80)


class WorkspaceAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_id: RevisionId


class SaveRevision(WorkspaceAction):
    name: CheckpointName


class RestoreRevision(WorkspaceAction):
    checkpoint_id: RevisionId


class SelectCandidate(WorkspaceAction):
    candidate_id: RevisionId


class CodingRequest(WorkspaceAction):
    instruction: str = Field(min_length=1, max_length=MAX_INSTRUCTION_CHARS)
    fix: bool = False
    run: RunReference | None = None


class CreditSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    amount_usd: float = Field(ge=0, le=1e8)


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_id: RevisionId
    idempotency_key: str = Field(min_length=1, max_length=100)


class CommitRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_token: Sha256
    run_id: RevisionId
    message: str = Field(min_length=1, max_length=4000)


def _failure(exc: Exception) -> JSONResponse:
    from core.experiments.source_urls import SourceSubmissionError

    if isinstance(exc, KeyError):
        return JSONResponse({"detail": str(exc).strip("'")}, status_code=404)
    if isinstance(exc, SourceSubmissionError):
        return JSONResponse({"detail": str(exc), "errors": exc.errors}, status_code=400)
    if isinstance(exc, Conflict):
        return JSONResponse({"detail": str(exc)}, status_code=409)
    if isinstance(exc, ValidationError):
        return JSONResponse({"detail": "; ".join(error["msg"] for error in exc.errors())}, status_code=400)
    if isinstance(exc, ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=400)
    if isinstance(exc, WriteupStorageError):
        log.warning("Experiments | {}", exc)
        return JSONResponse({"detail": str(exc)}, status_code=503)
    log.exception("Experiments | request failed")
    return JSONResponse({"detail": "Experiment storage/service unavailable; check server logs"}, status_code=503)


def register_experiment_routes(app, templates, ctx) -> None:
    @app.get("/experiments", response_class=HTMLResponse)
    async def page(request: Request, _user: str = Depends(require_login)):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        today = datetime.now(ZoneInfo("Asia/Manila")).date()
        market = default_market()
        return templates.TemplateResponse(request, "experiments.html", ctx(
            request, active="experiments", default_market=market.id,
            default_n_symbols=market.default_n_symbols,
            us_n_symbols=get_market("us").default_n_symbols,
            ph_n_symbols=get_market("ph").default_n_symbols,
            start_default=(today - timedelta(days=365)).isoformat(),
            end_default=today.isoformat()))

    @app.get("/api/experiments/catalog")
    async def api_catalog(_user: str = Depends(require_login)):
        try:
            return {"sources": await asyncio.to_thread(get_service().catalog)}
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}")
    async def api_source(source_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().source, source_id)
        except Exception as exc:
            return _failure(exc)

    @app.delete("/api/experiments/sources/{source_id}")
    async def api_delete_source(source_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().delete_source, source_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/restore")
    async def api_restore_source(source_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().restore_source, source_id)
        except Exception as exc:
            return _failure(exc)

    writeup_version_number = TypeAdapter(VersionNumber)
    writeup_path = "/api/experiments/sources/{source_id}/writeup"

    async def writeup_payload[T: WriteupMetadata](request: Request, model: type[T]) -> T:
        media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media != "application/json":
            raise ValueError("Send an application/json request body")
        # A non-BMP code point can occupy twelve bytes as a JSON surrogate pair.
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 12 * (MAX_CONTENT + 400) + 1024:
                raise ValueError("Writeup request is too large")
            body.extend(chunk)
        try:
            return model.model_validate_json(body)
        except ValidationError as exc:
            raise ValueError(", ".join(error["msg"] for error in exc.errors(include_input=False))) from None

    @app.get(writeup_path + "/versions")
    def api_writeup_history(source_id: str, _user: str = Depends(require_login)):
        try:
            return get_service().writeup_history(source_id)
        except Exception as exc:
            return _failure(exc)

    @app.get(writeup_path + "/versions/{version}")
    def api_writeup_version(source_id: str, version: str, _user: str = Depends(require_login)):
        try:
            return get_service().writeup_version(source_id, writeup_version_number.validate_python(version))
        except Exception as exc:
            return _failure(exc)

    @app.post(writeup_path + "/versions", status_code=201)
    async def api_save_writeup(source_id: str, request: Request, _user: str = Depends(require_login)):
        try:
            edit = await writeup_payload(request, WriteupEdit)
            return await asyncio.to_thread(get_service().save_writeup, source_id, edit, content=edit.content)
        except Exception as exc:
            return _failure(exc)

    @app.post(writeup_path + "/versions/{version}/restore", status_code=201)
    async def api_restore_writeup(source_id: str, version: str, request: Request,
                                  _user: str = Depends(require_login)):
        try:
            metadata = await writeup_payload(request, WriteupMetadata)
            return await asyncio.to_thread(get_service().save_writeup, source_id, metadata,
                                           restore=writeup_version_number.validate_python(version))
        except Exception as exc:
            return _failure(exc)

    @app.get(writeup_path + "/diff")
    def api_writeup_diff(source_id: str, before: str | None = Query(default=None, alias="from"),
                         after: str | None = Query(default=None, alias="to"), _user: str = Depends(require_login)):
        try:
            return get_service().writeup_diff(source_id, writeup_version_number.validate_python(before),
                                             writeup_version_number.validate_python(after))
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}/video")
    async def api_source_video(source_id: str, _user: str = Depends(require_login)):
        try:
            path = await asyncio.to_thread(get_service().source_video, source_id)
            media = {".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska"}
            return FileResponse(path, filename=path.name, media_type=media.get(path.suffix, "application/octet-stream"),
                                content_disposition_type="inline")
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}/workspace")
    def api_workspace(source_id: str, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            return get_service().workspace_detail(source_id, session_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/harness")
    def api_harness_workspace(source_id: SourceId, _user: str = Depends(require_login)):
        if not settings.deepseek_harness_url.strip():
            raise HTTPException(status_code=503, detail="Configure DeepSeek Harness to open this workspace")
        try:
            return {"path": str(open_harness_workspace(get_service(), source_id))}
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/harness/revision")
    def api_harness_revision(source_id: SourceId, _user: str = Depends(require_login)):
        try:
            revision = snapshot_harness_strategy(get_service(), source_id)
            return {"source_id": source_id, "revision_id": revision.revision_id, "bundle_hash": revision.bundle_hash}
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}/harness/documents")
    def api_harness_documents(source_id: SourceId, _user: str = Depends(require_login)):
        try:
            return JSONResponse(harness_documents(get_service(), source_id), headers={"Cache-Control": "no-store"})
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/sessions", status_code=201)
    def api_create_adjustment_session(source_id: str, session_id: RevisionId | None = None,
                                      _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.open_workspace(source_id)
            created = service.store.create_adjustment_session(source_id, session_id)
            return {"session_id": created}
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}/workspace/revisions/{revision_id}")
    def api_workspace_revision(source_id: str, revision_id: RevisionId, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            return service.workspace_revision(source_id, revision_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/commit-capability")
    def api_commit_capability(_user: str = Depends(require_login)):
        return GitExporter(get_service()).capability()

    @app.get("/api/experiments/sources/{source_id}/workspace/revisions/{revision_id}/commit-preview")
    def api_commit_preview(source_id: str, revision_id: RevisionId, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            return GitExporter(service, session_id=session_id).preview(source_id, revision_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/revisions/{revision_id}/commit")
    def api_commit_revision(source_id: str, revision_id: RevisionId, body: CommitRevision,
                            session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            return GitExporter(service, session_id=session_id).commit(source_id, revision_id, body.preview_token, body.run_id, body.message)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/save")
    def api_workspace_save(source_id: str, body: SaveRevision, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            service.store.save_revision(ExpectedParent(source_id=source_id, revision_id=body.revision_id), body.name, session_id=session_id)
            return service.workspace_detail(source_id, session_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/discard")
    def api_workspace_discard(source_id: str, body: WorkspaceAction, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            service.store.discard_draft(ExpectedParent(source_id=source_id, revision_id=body.revision_id), session_id=session_id)
            return service.workspace_detail(source_id, session_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/restore")
    def api_workspace_restore(source_id: str, body: RestoreRevision, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            service.store.restore_revision(ExpectedParent(source_id=source_id, revision_id=body.revision_id), body.checkpoint_id, session_id=session_id)
            return service.workspace_detail(source_id, session_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/coding")
    def api_coding_summary(source_id: str | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            if source_id:
                service.checked_source(source_id)
            return CodingUsage(service.store).summary(source_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/select")
    def api_workspace_select(source_id: str, body: SelectCandidate, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            service.store.select_candidate(ExpectedParent(source_id=source_id, revision_id=body.revision_id), body.candidate_id, session_id=session_id)
            return service.workspace_detail(source_id, session_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/sources/{source_id}/workspace/jobs")
    def api_coding_jobs(source_id: str, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            return {"jobs": service.coding.listing(source_id, session_id), "account": CodingUsage(service.store).summary(source_id)}
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/jobs", status_code=202)
    def api_coding_generate(source_id: str, body: CodingRequest, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            expected = ExpectedParent(source_id=source_id, revision_id=body.revision_id)
            return get_service().coding.submit(expected, body.instruction, fix=body.fix, run=body.run, session_id=session_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/sources/{source_id}/workspace/jobs/{job_id}/{action}")
    def api_coding_job_action(source_id: str, job_id: RevisionId, action: Literal["redo", "retry", "cancel"],
                              session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            service = get_service()
            service.checked_source(source_id)
            commands = {"redo": service.coding.redo, "retry": service.coding.retry, "cancel": service.coding.cancel}
            return commands[action](source_id, job_id, session_id=session_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/coding/check")
    def api_coding_check(_user: str = Depends(require_login)):
        try:
            return CodingUsage(get_service().store).provider.check()
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/coding/credit-snapshot")
    def api_coding_credit(body: CreditSnapshot, _user: str = Depends(require_login)):
        try:
            return CodingUsage(get_service().store).set_snapshot(body.amount_usd)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/imports")
    async def api_imports(_user: str = Depends(require_login)):
        try:
            service = get_service().imports
            return {"imports":await asyncio.to_thread(service.jobs.listing),
                    "capabilities":await asyncio.to_thread(service.capabilities)}
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/imports", status_code=202)
    async def api_import_url(request: Request, _user: str = Depends(require_login)):
        try:
            media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media != "application/json":
                raise ValueError("Send an application/json request body")
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 64 * 1024:
                    raise ValueError("A source submission may be at most 64 KiB")
                body.extend(chunk)
            submitted = SubmissionRequest.model_validate_json(bytes(body))
            payload = submitted.model_dump(exclude_none=True)
            service = get_service().imports
            if "batches" in payload:
                return await asyncio.to_thread(service.submit_batches, payload)
            return await asyncio.to_thread(service.submit, payload)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/imports/{identity}")
    async def api_import_detail(identity: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().imports.detail, identity)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/imports/{identity}/retry", status_code=202)
    async def api_import_retry(identity: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().imports.retry, identity)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/imports/{identity}/publish-partial", status_code=202)
    async def api_import_publish_partial(identity: str, body: PublishPartial,
                                         _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().imports.publish_partial, identity,
                                           attempt=body.attempt,
                                           progress_revision=body.progress_revision)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/imports/{identity}/sources/{member_id}/snapshot")
    async def api_attach_snapshot(identity: str, member_id: str, body: PineSnapshotRequest,
                                  _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().imports.attach_snapshot, identity, member_id,
                                           body.model_dump(exclude_none=True))
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/imports/{identity}/cancel")
    async def api_import_cancel(identity: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().imports.jobs.cancel, identity)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/imports/{identity}/files/{name:path}")
    async def api_import_file(identity: str, name: str, _user: str = Depends(require_login)):
        try:
            path = await asyncio.to_thread(get_service().imports.artifact, identity, name)
            return FileResponse(path, filename=path.name,
                                content_disposition_type="inline" if path.suffix in {".mp4", ".webm", ".jpg"} else "attachment")
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs")
    async def api_batches(_user: str = Depends(require_login)):
        try:
            return {"batches": await asyncio.to_thread(get_service().store.listing)}
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/runs", status_code=202)
    async def api_start(request: Request, _user: str = Depends(require_login)):
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object")
            validated = BatchRequest.model_validate(payload)
            return await asyncio.to_thread(get_service().submit, validated)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/status")
    async def api_run_status(batch_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().status, batch_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}")
    async def api_status(batch_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().snapshot, batch_id)
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/runs/{batch_id}/cancel")
    async def api_cancel(batch_id: str, _user: str = Depends(require_login)):
        try:
            await asyncio.to_thread(get_service().store.cancel, batch_id)
            return await asyncio.to_thread(get_service().snapshot, batch_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}")
    async def api_detail(batch_id: str, source_id: str, _user: str = Depends(require_login)):
        try:
            return await asyncio.to_thread(get_service().detail, batch_id, source_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}/comparison")
    def api_comparison(batch_id: str, source_id: str, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            return comparison_detail(get_service(), batch_id, source_id, session_id=session_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}/cash-portfolios")
    def api_cash_portfolios(batch_id: str, source_id: str, holdout: bool = False,
                            _user: str = Depends(require_login)):
        try:
            service = get_service()
            detail = service.detail(batch_id, source_id)
            if detail["run"]["state"] != "completed":
                raise Conflict("Cash portfolios require a completed folder")
            summary = detail["run"]["summary"]
            if holdout:
                if "holdout" not in summary:
                    raise ValueError("This folder has no holdout sample")
                summary = summary["holdout"]
            variants = [name for name, v in summary["variants"].items()
                        if v.get("account_model") == "independent-fixed-notional" and v["kind"] == "trades"]
            request = BatchRequest.model_validate(detail["request"])
            return {"variants": cash_portfolios(service.store, batch_id, source_id, variants, request, holdout=holdout)}
        except Exception as exc:
            return _failure(exc)

    @app.post("/api/experiments/runs/{batch_id}/folders/{source_id}/comparison", status_code=202)
    def api_start_comparison(batch_id: str, source_id: str, body: CompareRequest, session_id: RevisionId | None = None, _user: str = Depends(require_login)):
        try:
            return start_comparison(get_service(), batch_id, source_id, body.baseline_id, body.idempotency_key, session_id=session_id)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}/records")
    async def api_records(batch_id: str, source_id: str, kind: str = "signals",
                          after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
                          symbol: str | None = None, chronological: bool = False, _user: str = Depends(require_login)):
        try:
            if kind.removeprefix("holdout-") not in KINDS:
                raise ValueError("Unknown result table")
            await asyncio.to_thread(get_service().detail, batch_id, source_id)
            return await asyncio.to_thread(get_service().store.evidence, batch_id, source_id,
                                           kind, after=after, limit=limit, symbol=symbol, chronological=chronological)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}/chart")
    async def api_chart(batch_id: str, source_id: str, symbol: str,
                        record: int | None = Query(None, ge=1),
                        sample: Literal["training", "holdout"] = "training",
                        _user: str = Depends(require_login)):
        def build():
            import pandas as pd
            from analysis.chart_renderer import build_trade_viewer_payload

            service = get_service()
            detail = service.detail(batch_id, source_id)
            evidence = service.store.record(batch_id, source_id, record) if record else {}
            if evidence and evidence.get("symbol") != symbol:
                raise ValueError("Chart record belongs to a different symbol")
            saved_record = {**evidence, "cursor": record} if evidence else {}
            source = detail["source"]
            if source.get("native") and not source.get("revision"):
                saved = service.store.result(batch_id, source_id, symbol)
                chosen = sample
                if evidence:
                    chosen = "holdout" if evidence["record_kind"].startswith("holdout-") else "training"
                saved = saved.get("holdout", {}) if chosen == "holdout" else saved
                if not saved:
                    raise KeyError(f"No saved {chosen} result for {symbol}")
                digests = detail["provenance"].get("stream_digests", {}).get(symbol, {})
                four_hour = None
                for interval, digest in digests.items():
                    if interval not in saved["input_digests"]:
                        continue
                    stream = service.store.frozen_stream(batch_id, symbol, interval, expected_digest=digest)
                    if chosen == "training" and detail["request"].get("holdout_start"):
                        stream = stream.through(date.fromisoformat(saved["evidence"]["end_date"]),
                                                saved["evidence"]["session_tz"])
                    if stream.digest != saved["input_digests"][interval]:
                        raise ValueError(f"Saved chart input does not match frozen {interval} history for {symbol}")
                    if interval == "4h":
                        four_hour = stream
                is_trade = evidence.get("record_kind") in {"trades", "holdout-trades"}
                if is_trade and source_id == exp_056_rolling_z.SOURCE_ID and saved.get("custom_chart"):
                    chart = z_trade_chart(saved, evidence, four_hour)
                else:
                    chart = _native_chart(saved, show_all_fills=not evidence, variant=evidence.get("variant"))
                conditions = (trade_entry(source_id, saved, evidence) if is_trade else
                              {"event_evidence": evidence.get("evidence") or evidence.get("exit_trigger")})
                return {"custom_chart": chart, "coverage": saved["coverage"],
                        "study_label": source["native"]["label"], "replay_id": batch_id,
                        **conditions,
                        "record": saved_record}
            rows = service.store.chart(batch_id, symbol)
            if len(rows) < 2:
                raise ValueError("Not enough frozen bars to chart")
            frame = pd.DataFrame(rows)
            market = detail["request"]["market"]
            profile = get_market(market)
            frame.index = pd.to_datetime(frame.pop("date")).dt.tz_localize(profile.session_tz)
            payload = build_trade_viewer_payload(frame, symbol=symbol, market=market,
                                                session_tz=profile.session_tz, trendlines=False,
                                                action=None,
                                                entry=evidence.get("entry_price"),
                                                stop=None if evidence.get("trail_history") else evidence.get("stop_loss"),
                                                target=evidence.get("take_profit"),
                                                exit_price=evidence.get("exit_price"),
                                                exit_reason=evidence.get("exit_reason"),
                                                current=evidence.get("current"),
                                                entry_time=evidence.get("entry_date", evidence.get("date")),
                                                exit_time=evidence.get("exit_date"))
            candle_dates = {c["time"] for c in payload["candles"]}
            payload["markers"] = []
            trade_record = evidence.get("record_kind", "").removeprefix("holdout-") in {"trades", "positions"}

            def marker(day, label, color, shape="circle", position="aboveBar"):
                if day in candle_dates:
                    payload["markers"].append({"time": day, "text": label, "color": color,
                                               "shape": shape, "position": position,
                                               "kind": "trade" if trade_record else "event"})

            if trade_record:
                entry_side = evidence["action"]
                exit_side = "SELL" if entry_side == "BUY" else "BUY"
                setup, trigger = service.store.trade_decisions(batch_id, source_id, evidence)
                if setup.get("resistance") and detail["source"].get("policy_id") == "trade-dna-weekly-daily-v1":
                    payload["levels"].append({"price": setup["resistance"], "title": "Weekly resistance", "color": "#cf9755"})
                exit_reason = trigger.get("reason") or evidence.get("exit_reason", "")
                exit_label = {"resistance-stop": "Stop touched", "support-target": "Support target touched",
                              "setup-stop": "Setup stop touched", "setup-target": "Setup target touched"}.get(exit_reason,
                             "Scheduled exit" if exit_reason.startswith("hold-") else f"{exit_side} signal")
                if exit_reason.startswith("hold-") and not trigger and evidence.get("scheduled_exit"):
                    payload["exit_note"] = f"Exit scheduled for {evidence['scheduled_exit']}. No decision candle was recorded."
                for side, decision, fill, label in (
                    (entry_side, evidence.get("signal_date"), evidence.get("entry_date"), f"{entry_side} signal"),
                    (exit_side, trigger.get("date"), evidence.get("exit_date"), exit_label),
                ):
                    buy = side == "BUY"
                    marker(decision, label, "#e3a539", position="aboveBar" if buy else "belowBar")
                    marker(fill, f"Filled {side}", "#409ded" if buy else "#e57373",
                           "arrowUp" if buy else "arrowDown", "belowBar" if buy else "aboveBar")
                for leg in evidence.get("legs", [])[1:]:
                    marker(leg["signal_date"], "Add short signal", "#e3a539")
                    marker(leg["date"], "Filled additional short", "#e57373", "arrowDown")
                trail = [{"time": p["date"], "value": p["active_stop"]} for p in evidence.get("trail_history", [])
                         if p["date"] in candle_dates]
                if trail:
                    payload["segments"].append({"data": trail, "color":"#da895d", "label":"Active ATR stop","step":True})
            elif evidence:
                status = evidence.get("status", "observation")
                marker(evidence.get("date"), status.replace("-", " "), "#409ded" if status == "filled" else "#e3a539")
            payload["markers"].sort(key=lambda m: m["time"])
            payload["event_evidence"] = setup if trade_record else evidence.get("evidence") or evidence.get("exit_trigger")
            source = detail["source"]
            payload["segments"].extend(_study_price_lines(source, evidence, payload["event_evidence"], frame, candle_dates))
            label = source.get("tested_label") or source.get("scope")
            if source.get("policy_id") == "research-hold20-v3" and source.get("adapter_version") in {"experiments-v3", "experiments-v5"} and not source.get("revision"):
                label = f"Historical proxy · {label}"
            payload["study_label"] = label
            payload["replay_id"] = batch_id
            if saved_record:
                payload["record"] = saved_record
            return payload
        try:
            return await asyncio.to_thread(build)
        except Exception as exc:
            return _failure(exc)

    @app.get("/api/experiments/runs/{batch_id}/folders/{source_id}/export")
    async def api_export(batch_id: str, source_id: str, _user: str = Depends(require_login)):
        try:
            detail = await asyncio.to_thread(get_service().detail, batch_id, source_id)
            if detail["run"]["state"] in {"queued","processing"}:
                raise Conflict("Wait for this folder to finish before exporting its complete results")
        except Exception as exc:
            return _failure(exc)

        def lines():
            store = get_service().store
            yield json.dumps({"kind": "manifest", **detail}, allow_nan=False) + "\n"
            for row in store.quarantined(batch_id):
                yield json.dumps({"kind": "quarantine", **row}, allow_nan=False) + "\n"
            if detail["source"].get("native"):
                record_fields = KINDS | {"holdout"}
                for saved in store.results(batch_id, source_id):
                    for output in (saved, saved.get("holdout")):
                        if output:
                            result = {field: value for field, value in output.items() if field not in record_fields}
                            yield json.dumps({"kind": "custom-result", "implementation": "custom code", **result},
                                             allow_nan=False) + "\n"
            kinds = sorted(KINDS)
            if detail["request"].get("holdout_start"):
                kinds.extend(["holdout-" + kind for kind in sorted(KINDS)])
            for kind in kinds:
                after = 0
                while True:
                    page = store.evidence(batch_id, source_id, kind, after=after, limit=500)
                    for row in page["rows"]:
                        yield json.dumps({"kind": kind, **row}, allow_nan=False) + "\n"
                    if page["next"] is None:
                        break
                    after = page["next"]
        return StreamingResponse(lines(), media_type="application/x-ndjson",
                                 headers={"Content-Disposition": f'attachment; filename="experiment-{source_id}-{batch_id}.jsonl"'})
