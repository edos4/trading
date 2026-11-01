#!/usr/bin/env python
"""Campaign driver: advance exactly one step of docs/self-improve-11_1.md §9.5.

    .venv/bin/python scripts/self_improve_step.py            # one step, then exit
    .venv/bin/python scripts/self_improve_step.py --status   # state only

Resumable by construction: every step reads and writes
``experiments/campaign_state.json`` and the arm's own artifacts. The guardrails
— flat book, ledger override, pinned universe, declared knob set, approval gate,
no push — are enforced here in code (§9.6), not in a prompt.

Exit codes: 0 = step completed (advanced or waiting), 2 = campaign parked,
1 = unexpected error (counted; three in a row parks the campaign).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import self_improve_campaign as camp  # noqa: E402


class StepRefused(RuntimeError):
    """The step cannot proceed now; the next tick retries it."""


class StepParked(RuntimeError):
    """The step needs recovery. The driver repairs what it can, then continues."""


MAX_RECOVERY = 3          # step retries before an arm is skipped
MAX_API_RECOVERIES = 6    # infrastructure retries are never capped into a skip
BARS_RETRY_SECONDS = 1800


def _classify(reason: str) -> str:
    text = (reason or "").lower()
    if "stale" in text and "daily_bars" in text:
        return "db"
    if "stall" in text:
        return "stall"
    if "calibration gate failed" in text:
        return "calibration"
    if "commit refused" in text or "diff has not been reviewed" in text:
        return "change"
    if any(token in text for token in (
        "web service client unavailable", "connection", "connect",
        "timed out", "timeout", "401", "503",
    )):
        return "api"
    return "other"


def _skip_arm(state: dict, arm: str | None, reason: str, event: str) -> None:
    """Record the arm's outcome and move on — an arm must never stop the loop."""
    if arm:
        camp.record_ledger({"arm": arm, "event": event, "reason": reason})
        done = list(state.get("arms_done") or [])
        if arm not in done:
            done.append(arm)
        state["arms_done"] = done
    state["step"] = "next_arm"
    state["parked"] = None
    state["failures"] = 0
    state["recovery"] = None


def recover(state: dict) -> dict:
    """Repair, retry, or skip — automatically. No human unpark exists in this path.

    Infrastructure failures are retried indefinitely (never converted into a
    skipped arm). Defects retry a bounded number of times, then the arm is
    recorded as failed and the campaign continues with the next one.
    """
    arm = state.get("arm")
    step = state.get("step")
    reason = str((state.get("parked") or {}).get("reason") or "")
    kind = _classify(reason)
    rec = state.get("recovery") or {}
    if (rec.get("arm"), rec.get("step"), rec.get("kind")) != (arm, step, kind):
        rec = {"arm": arm, "step": step, "kind": kind, "attempts": 0, "actions": []}
    rec["attempts"] = int(rec.get("attempts") or 0) + 1
    state["recovery"] = rec
    outcome: dict = {"step": step, "arm": arm, "at": _now(), "recovery": kind,
                     "attempt": rec["attempts"], "reason": reason}

    if kind == "calibration":
        _skip_arm(state, arm, reason, "failed_calibration")
        camp.save_state(state)
        return {**outcome, "ok": True, "advanced": True, "skipped_arm": arm,
                "action": "arm recorded as failed calibration"}

    if kind == "change":
        _skip_arm(state, arm, reason, "change_rejected")
        camp.save_state(state)
        return {**outcome, "ok": True, "advanced": True, "skipped_arm": arm,
                "action": "strategy change rejected and recorded"}

    if kind == "stall":
        action = {"release": camp.release_stream_port()}
        try:
            client = camp.api_client()
            try:
                action["stop"] = camp.stop_book(client, str(state.get("market") or "us"))
            finally:
                client.close()
        except Exception as exc:
            action["stop_error"] = f"{type(exc).__name__}: {exc}"
        state["step"] = "collect"
        state["parked"] = None
        state["failures"] = 0
        rec["actions"].append(action)
        camp.save_state(state)
        return {**outcome, "ok": True, "advanced": False, "next_step": "collect",
                "action": "stalled arm aborted and queued for collection"}

    if kind == "api":
        if rec["attempts"] <= MAX_API_RECOVERIES:
            action = camp.restart_web_service()
            rec["actions"].append(action)
            if action.get("healthy"):
                state["parked"] = None
                state["failures"] = 0
            camp.save_state(state)
            return {**outcome, "ok": bool(action.get("healthy")),
                    "advanced": False, "action": "web service restarted",
                    "restarted": action.get("restarted"),
                    "healthy": action.get("healthy")}
        # Past the restart budget: keep retrying, but say so once per attempt.
        camp.save_state(state)
        return {**outcome, "ok": False, "advanced": False,
                "action": "web service still unreachable; retrying"}

    if kind == "db":
        retry_after = state.get("bars_retry_after")
        now = _now()
        if retry_after and retry_after > now:
            camp.save_state(state)
            return {**outcome, "ok": False, "advanced": False,
                    "action": "waiting for the next bars update window",
                    "retry_after": retry_after}
        action = camp.update_bars()
        rec["actions"].append(action)
        if action.get("updated"):
            state["parked"] = None
            state["failures"] = 0
            state.pop("bars_retry_after", None)
        else:
            state["bars_retry_after"] = (
                datetime.now(timezone.utc) + timedelta(seconds=BARS_RETRY_SECONDS)
            ).isoformat()
        camp.save_state(state)
        return {**outcome, "ok": bool(action.get("updated")), "advanced": False,
                "action": "daily bars refreshed" if action.get("updated")
                else "daily bars update failed; will retry"}

    if rec["attempts"] > MAX_RECOVERY:
        _skip_arm(state, arm, reason, "arm_skipped")
        camp.save_state(state)
        return {**outcome, "ok": True, "advanced": True, "skipped_arm": arm,
                "action": "arm skipped after repeated failures"}
    state["parked"] = None
    state["failures"] = 0
    camp.save_state(state)
    return {**outcome, "ok": True, "advanced": False,
            "action": "retrying the same step"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_report(arm: str) -> dict:
    path = camp.arm_dir(arm) / "report.json"
    if not path.exists():
        raise StepRefused(f"{path} missing: run the analyze step first")
    return json.loads(path.read_text(encoding="utf-8"))


def _arm_config(state: dict) -> dict:
    arm = state.get("arm")
    if not arm:
        raise StepParked("no arm left in the queue")
    return camp.ensure_arm_config(str(arm))


# ── steps ───────────────────────────────────────────────────────────────────
def step_prepare(state: dict) -> dict:
    config = _arm_config(state)
    config = camp.ensure_universe_pin(config, fetch=True)
    (camp.CONFIG_DIR / f"{config['arm']}.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8",
    )
    state["prepared"] = {
        "at": _now(),
        "engine_hash": camp.engine_hash_now(),
        "git_head": camp.git_head(),
        "universe": config["universe"],
        "request": config["request"],
        "config_sha256": camp.config_sha256(config),
    }
    return {"advanced": True, "detail": state["prepared"]}


def step_preflight(state: dict) -> dict:
    config = _arm_config(state)
    try:
        client = camp.api_client()
    except Exception as exc:
        raise StepRefused(f"web service client unavailable: {exc}") from exc
    try:
        result = camp.preflight(config, client=client)
    finally:
        client.close()
    if not result.get("ok"):
        raise StepRefused(str(result.get("reason") or "preflight failed"))
    state["preflight"] = result
    return {"advanced": True, "detail": {key: result.get(key) for key in
                                         ("ok", "ledger_override", "backups")}}


def step_launch(state: dict) -> dict:
    config = _arm_config(state)
    try:
        client = camp.api_client()
    except Exception as exc:
        raise StepRefused(f"web service client unavailable: {exc}") from exc
    try:
        result = camp.launch(config, client=client)
    finally:
        client.close()
    if not result.get("ok"):
        raise StepRefused(f"start refused: {result.get('response')}")
    state["launched"] = result
    return {"advanced": True, "detail": result}


def step_poll(state: dict) -> dict:
    config = _arm_config(state)
    try:
        client = camp.api_client()
    except Exception as exc:
        raise StepRefused(f"web service client unavailable: {exc}") from exc
    try:
        result = camp.poll(config, client=client)
    finally:
        client.close()
    if result.get("stalled"):
        raise StepParked(
            "arm stalled: no closed_count/sim_days movement for "
            f"{camp.STALL_MINUTES} minutes — see experiments/"
            f"{config['arm']}/STALLED.txt"
        )
    if not result.get("done"):
        return {"advanced": False, "detail": result}
    return {"advanced": True, "detail": result}


def step_collect(state: dict) -> dict:
    config = _arm_config(state)
    try:
        client = camp.api_client()
    except Exception as exc:
        raise StepRefused(f"web service client unavailable: {exc}") from exc
    try:
        result = camp.collect(config, client=client)
    finally:
        client.close()
    if result.get("missing"):
        raise StepRefused(f"artifacts incomplete: {result['missing']}")
    state["collected"] = result.get("artifacts")
    return {"advanced": True, "detail": {
        "closed_count": (result.get("artifacts") or {}).get("closed_count"),
        "sim_days": (result.get("artifacts") or {}).get("sim_days"),
    }}


def step_analyze(state: dict) -> dict:
    config = _arm_config(state)
    try:
        result = camp.analyze_arm(config)
    except Exception as exc:
        raise StepRefused(f"analyzer failed: {type(exc).__name__}: {exc}") from exc
    report = result["report"]
    camp.append_findings(str(config["arm"]), report)
    if not result["ok"]:
        raise StepParked(
            f"calibration gate failed for {config['arm']}: "
            f"{report['calibration'].get('reason')} — findings withheld (§6.0)"
        )
    state["analysis"] = {
        "at": _now(),
        "n": (report.get("metrics") or {}).get("n"),
        "mean_r": (report.get("metrics") or {}).get("mean_r"),
        "mde_r": (report.get("power") or {}).get("mde_r"),
        "report": result["paths"]["json"],
    }
    return {"advanced": True, "detail": state["analysis"]}


def step_propose(state: dict) -> dict:
    config = _arm_config(state)
    report = _load_report(str(config["arm"]))
    path = camp.propose(config, report)
    state["pending_approval"] = {
        "at": _now(),
        "arm": config["arm"],
        "proposal": str(path),
        "decision": None,
    }
    return {"advanced": True, "detail": {"proposal": str(path)}}


def step_await_approval(state: dict) -> dict:
    config = _arm_config(state)
    decision = camp.read_decision(str(config["arm"]))
    if decision is None:
        return {
            "advanced": False,
            "detail": {
                "waiting_for": f"experiments/{config['arm']}/decision.json",
                "proposal": (state.get("pending_approval") or {}).get("proposal"),
            },
        }
    pending = state.get("pending_approval") or {}
    pending["decision"] = decision
    state["pending_approval"] = pending
    camp.record_ledger({
        "arm": config["arm"],
        "event": "decision",
        "hypothesis": config.get("hypothesis"),
        "decision": decision.get("decision"),
        "by": decision.get("by"),
        "note": decision.get("note"),
    })
    return {"advanced": True, "detail": decision}


def step_commit(state: dict) -> dict:
    config = _arm_config(state)
    arm = str(config["arm"])
    decision = camp.read_decision(arm) or {}
    approved = str(decision.get("decision") or "") == "approve"
    declared = [str(path) for path in (config.get("files") or [])]
    findings = "docs/self-improve-findings.md"

    if not approved:
        # Baseline arms change no strategy file, but their numbers must reach
        # the record (D6). This commit is path-scoped to the record: unrelated
        # work in the tree is never staged, so it cannot leak into it.
        dirty = set(camp.git_dirty_paths())
        if findings not in dirty:
            camp.record_ledger({"arm": arm, "event": "no_change",
                                "hypothesis": config.get("hypothesis"),
                                "decision": decision.get("decision") or "none",
                                "untouched": sorted(dirty)})
            return {"advanced": True,
                    "detail": {"committed": False, "reason": "no approved change",
                               "untouched": sorted(dirty)}}
        camp.git("add", "--", findings)
        camp.git("commit", "-m", f"chore(self-improve): record {arm} results")
        head = camp.git("rev-parse", "HEAD")
        untouched = sorted(dirty - {findings})
        camp.record_ledger({"arm": arm, "event": "committed", "commit": head,
                            "files": [findings], "knobs": {},
                            "untouched": untouched})
        return {"advanced": True,
                "detail": {"committed": True, "commit": head, "files": [findings],
                           "kind": "record-only", "untouched": untouched}}

    offenders = camp.commit_scope_problem(
        config, allow_paths=["docs/self-improve-findings.md"],
    )
    if offenders:
        raise StepParked(
            "commit refused: working tree holds files outside the arm's declared "
            f"knob set: {offenders}"
        )
    touched = [path for path in declared if (camp.ROOT / path).exists()]
    if not touched:
        raise StepParked(f"approved change names no existing file: {declared}")
    if declared and not camp.reviewed_path(arm).exists():
        raise StepParked(
            "commit refused: the coder's diff has not been reviewed against §7.1 "
            f"(write {camp.reviewed_path(arm)} after diffing). A 27B coder will "
            "produce a plausible edit nobody asked for."
        )

    camp.git("add", "--", *touched, "docs/self-improve-findings.md")
    staged = camp.git("diff", "--cached", "--name-only").splitlines()
    if not staged:
        return {"advanced": True, "detail": {"committed": False, "reason": "nothing staged"}}
    summary = config.get("hypothesis") or arm
    knobs = ", ".join(f"{key}={value}" for key, value in (config.get("knobs") or {}).items())
    message = (
        f"feat({arm.lower()}): {summary}\n\n"
        f"Arm {arm}. Knobs: {knobs or 'none recorded'}.\n"
        f"Evidence and the accept/reject record: docs/self-improve-findings.md.\n"
    )
    camp.git("commit", "-m", message)
    head = camp.git("rev-parse", "HEAD")
    camp.record_ledger({"arm": arm, "event": "committed", "commit": head,
                        "files": staged, "knobs": config.get("knobs") or {}})
    return {"advanced": True, "detail": {"committed": True, "commit": head,
                                         "files": staged}}


def step_next_arm(state: dict) -> dict:
    done = list(state.get("arms_done") or [])
    arm = state.get("arm")
    if arm and arm not in done:
        done.append(arm)
    remaining = [a for a in (state.get("arms") or []) if a not in done]
    return {"advanced": True,
            "detail": {"arms_done": done,
                       "next_arm": remaining[0] if remaining else None}}


def step_report(state: dict) -> dict:
    path = camp.append_termination(
        state,
        reason="all arms complete" if not state.get("parked") else None,
    )
    state["finished"] = True
    return {"advanced": False, "detail": {"findings": str(path)}}


HANDLERS = {
    "prepare": step_prepare,
    "preflight": step_preflight,
    "launch": step_launch,
    "poll": step_poll,
    "collect": step_collect,
    "analyze": step_analyze,
    "propose": step_propose,
    "await_approval": step_await_approval,
    "commit": step_commit,
    "next_arm": step_next_arm,
    "report": step_report,
}


def run_once() -> dict:
    state = camp.load_state()
    if state.get("finished"):
        return {"finished": True, "state": state}
    if state.get("parked"):
        # No human unpark in the automated path: repair, retry, or skip (§9.6
        # is a safety gate, not a stopping condition). The recovery budget keeps
        # a broken arm from spinning while never letting it stop the campaign.
        return recover(state)
    step = str(state.get("step") or "prepare")
    handler = HANDLERS[step]
    outcome: dict = {"step": step, "arm": state.get("arm"), "at": _now()}
    try:
        result = handler(state)
        state["failures"] = 0
        state["last_error"] = None
        outcome.update(ok=True, advanced=result["advanced"], detail=result["detail"])
        if result["advanced"]:
            camp.advance(state)
            camp.skip_inapplicable(state)
        camp.save_state(state)
        outcome["next_step"] = state.get("step")
        outcome["next_arm"] = state.get("arm")
        if state.get("finished"):
            outcome["finished"] = True
        return outcome
    except StepParked as exc:
        state["failures"] = int(state.get("failures") or 0) + 1
        camp.park(state, str(exc))
        outcome.update(ok=False, parked=True, reason=str(exc), next_step=state.get("step"))
        return outcome
    except StepRefused as exc:
        state["failures"] = int(state.get("failures") or 0) + 1
        state["last_error"] = str(exc)
        if state["failures"] >= camp.MAX_CONSECUTIVE_FAILURES:
            camp.park(state, f"3 consecutive failures; last: {exc}")
            outcome.update(ok=False, parked=True, reason=str(exc))
        else:
            camp.save_state(state)
            outcome.update(ok=False, retry=True, reason=str(exc),
                           failures=state["failures"])
        return outcome
    except Exception as exc:
        state["failures"] = int(state.get("failures") or 0) + 1
        state["last_error"] = f"{type(exc).__name__}: {exc}"
        if state["failures"] >= camp.MAX_CONSECUTIVE_FAILURES:
            camp.park(state, f"3 consecutive failures; last: {state['last_error']}")
            outcome.update(ok=False, parked=True, reason=state["last_error"])
        else:
            camp.save_state(state)
            outcome.update(ok=False, error=state["last_error"])
        return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true", help="print state and exit")
    parser.add_argument("--digest", action="store_true",
                        help="append today's digest to the findings document and exit")
    parser.add_argument("--review", action="store_true",
                        help="record that the driver diffed the coder's edit against §7.1")
    parser.add_argument("--step", default=None,
                        help="run one named step regardless of the state machine")
    parser.add_argument("--unpark", action="store_true",
                        help="clear a parked campaign after fixing its cause")
    args = parser.parse_args(argv)

    if args.status:
        print(json.dumps(camp.load_state(), indent=2, default=str))
        return 0

    if args.unpark:
        state = camp.load_state()
        previous = state.get("parked")
        state["parked"] = None
        state["failures"] = 0
        camp.save_state(state)
        print(json.dumps({"unparked": previous, "step": state.get("step"),
                          "arm": state.get("arm")}, indent=2, default=str))
        return 0

    if args.digest:
        state = camp.load_state()
        path = camp.append_digest(state)
        print(json.dumps({"digest": str(path), "state": state}, indent=2, default=str))
        return 0

    if args.review:
        state = camp.load_state()
        arm = str(state.get("arm") or "")
        config = camp.ensure_arm_config(arm) if arm else {}
        files = [str(path) for path in (config.get("files") or [])]
        path = camp.record_review(arm, files)
        print(json.dumps({"reviewed": str(path), "files": files}, indent=2))
        return 0

    if args.step:
        state = camp.load_state()
        state["step"] = args.step
        camp.save_state(state)

    outcome = run_once()
    # One JSON object per line, so a tick log is machine-readable end to end.
    print(json.dumps(outcome, separators=(",", ":"), default=str))
    if outcome.get("parked") or outcome.get("finished"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
