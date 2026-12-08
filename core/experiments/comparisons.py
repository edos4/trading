"""Compare named revisions on one completed batch's verified frozen inputs."""
from __future__ import annotations

from core.experiments.contracts import BatchRequest, RevisionReference
from core.experiments.service import ExperimentService, _engine_hash
from core.experiments.store import Conflict


_ACTIVE = {"queued", "loading", "processing"}
_METRICS = ("net_pnl", "max_drawdown_cash", "trade_count", "win_rate", "profit_factor", "fees", "open_count",
            "max_drawdown_pct", "gross_exposure", "net_exposure", "peak_committed_basis")
_PARTIAL = ("history_failed", "no_history", "no_in_range_bars", "insufficient_history")


def start_comparison(service: ExperimentService, candidate_id: str, source_id: str, baseline_id: str,
                     idempotency_key: str, *, background: bool = True, session_id: str | None = None) -> dict:
    candidate = service.detail(candidate_id, source_id)
    saved = candidate["source"].get("revision")
    if not saved or candidate["run"]["state"] != "completed":
        raise Conflict("Finish a revision backtest before replaying its baseline")
    workspace = service.store.workspace(source_id, session_id)
    if baseline_id != workspace.baseline_id:
        raise Conflict("The saved baseline changed. Reload the comparison before retrying.")
    baseline = service.store.revision(source_id, baseline_id)
    if baseline.bundle.format == "notes-only":
        raise ValueError("The saved baseline contains notes only")
    frozen = service.store.frozen_inputs(candidate_id)
    if frozen["progress"]["engine_sha256"] != _engine_hash():
        raise ValueError("The candidate used an earlier replay engine. Backtest the draft again before comparing.")
    if not frozen["progress"].get("effective_settings"):
        raise ValueError("The candidate batch did not record effective execution settings")
    reference = RevisionReference(source_id=source_id, revision_id=baseline_id, bundle_hash=baseline.bundle_hash)
    request = BatchRequest.model_validate({**candidate["request"], "source_ids": [source_id],
                                           "revision": reference.model_dump(), "history_batch_id": None, "idempotency_key": idempotency_key})
    source = service._freeze_revision(source_id, reference, request)
    source["frozen_inputs"] = {"batch_id": candidate_id, "dataset_sha256": frozen["progress"]["dataset_sha256"]}
    batch_id, created = service.store.create(request.model_dump(mode="json"), [source],
                                              comparison=(candidate_id, source_id, baseline_id))
    if created:
        service._launch(batch_id, background=background)
    return comparison_detail(service, candidate_id, source_id, session_id=session_id)


def _sample(summary: dict, name: str) -> dict:
    return (summary.get("holdout") or {}) if name == "holdout" else summary


def _run_info(detail: dict) -> dict:
    source, run = detail["source"], detail["run"]
    revision = source.get("revision") or {}
    return {"run_id": detail["batch_id"], "revision_id": revision.get("revision_id"),
            "bundle_hash": revision.get("bundle_hash"), "state": run["state"], "error": run["error"],
            "label": source.get("tested_label"), "assumptions": source.get("assumptions", []),
            "limitations": source.get("limitations", []),
            "failed_history": len(detail["provenance"].get("data_errors", []))}


def _basis_error(service: ExperimentService, candidate: dict, baseline: dict) -> str | None:
    a, b = candidate["provenance"], baseline["provenance"]
    if a.get("engine_sha256") != b.get("engine_sha256"):
        return "The two runs used different replay engines."
    # Data-only and Python are distinct contracts even where the book is the same.
    a_contract = candidate["source"]["revision"]["contract_version"]
    b_contract = baseline["source"]["revision"]["contract_version"]
    if a_contract != b_contract:
        return "The two runs used different evaluator contracts."
    if not a.get("effective_settings") or a["effective_settings"] != b.get("effective_settings"):
        return "The two runs have different effective execution settings."
    try:
        first, second = (service.store.frozen_inputs(detail["batch_id"]) for detail in (candidate, baseline))
    except ValueError as exc:
        return str(exc)
    if any(first[key] != second[key] for key in ("digests", "errors")) or a["symbols"] != b["symbols"]:
        return "The frozen datasets or missing-symbol records differ."
    return None


def comparison_detail(service: ExperimentService, candidate_id: str, source_id: str, *,
                      session_id: str | None = None) -> dict:
    candidate = service.detail(candidate_id, source_id)
    if not candidate["source"].get("revision"):
        raise ValueError("Select a saved revision backtest to compare strategies")
    workspace = service.store.workspace(source_id, session_id)
    selected = service.store.revision(source_id, workspace.baseline_id)
    pair = service.store.latest_comparison(candidate_id, source_id)
    baseline = service.detail(pair["baseline_batch"], source_id) if pair else None
    note, state = None, "ready"
    can_start = candidate["run"]["state"] == "completed" and selected.bundle.format != "notes-only"
    if not baseline:
        state = "unavailable"
        if candidate["run"]["state"] != "completed":
            note = "Finish the candidate backtest to compare revisions."
        elif selected.bundle.format == "notes-only":
            note = "The saved baseline contains notes only."
        else:
            note = "Replay the saved baseline on this candidate's frozen inputs."
    elif baseline["run"]["state"] in _ACTIVE:
        state, note, can_start = "waiting", "Replaying the saved baseline.", False
    elif baseline["run"]["state"] != "completed":
        state, note = "unavailable", baseline["run"]["error"] or "The saved baseline could not be evaluated."
    elif note := _basis_error(service, candidate, baseline):
        state = "incomparable"
    samples = []
    for name in (["training", "holdout"] if candidate["request"].get("holdout_start") else ["training"]):
        a = _sample(candidate["run"].get("summary") or {}, name)
        b = _sample((baseline["run"].get("summary") or {}) if baseline else {}, name)
        av, bv = a.get("variants", {}), b.get("variants", {})
        a_coverage, b_coverage = a.get("coverage", {}), b.get("coverage", {})
        a_symbols, b_symbols = {}, {}
        if state == "ready":
            a_symbols = service.store.variant_coverage(candidate_id, source_id, holdout=name == "holdout")
            b_symbols = service.store.variant_coverage(baseline["batch_id"], source_id, holdout=name == "holdout")
        rows = []
        for variant in sorted(av.keys() | bv.keys()):
            first, second = av.get(variant), bv.get(variant)
            delta, reason = None, note
            if first is None or second is None:
                reason = "No matching candidate variant." if first is None else "No matching baseline variant."
            elif state == "ready":
                if first["account_model"] != second["account_model"]:
                    reason = "Accounting basis differs."
                elif a_coverage != b_coverage or not a_symbols.get(variant) or a_symbols.get(variant) != b_symbols.get(variant):
                    reason = "Evaluated symbol coverage differs."
                else:
                    delta = {key: first[key] - second[key] for key in _METRICS
                             if first.get(key) is not None and second.get(key) is not None}
            def metrics(value):
                return {key: value.get(key) for key in (*_METRICS, "account_model")} if value else None
            rows.append({"name": variant, "candidate": metrics(first), "baseline": metrics(second), "delta": delta, "reason": reason})
        samples.append({"name": name, "currency": a.get("currency") or b.get("currency"), "variants": rows,
                        "candidate_coverage": a_coverage, "baseline_coverage": b_coverage,
                        "partial": any((a_coverage.get(key, 0) or b_coverage.get(key, 0)) for key in _PARTIAL)
                        or bool(candidate["provenance"].get("data_errors"))})
    return {"state": state, "message": note, "source_id": source_id, "can_start": can_start,
            "selected_baseline_id": selected.revision_id,
            "selected_baseline_name": service.store.checkpoints(source_id).get(selected.revision_id),
            "candidate": _run_info(candidate), "baseline": _run_info(baseline) if baseline else None, "samples": samples}
