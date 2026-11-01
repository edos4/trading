"""Campaign mechanics for docs/self-improve-11_1.md: arms, state, guardrails.

The plan's rule is that the safeguards live in scripts, not in a prompt. This
module holds them: a flat-book gate, a pinned universe, an arm's declared knob
set, a resumable state file, and the multiplicity ledger (§12.2) — the record
that makes "I searched k times" computable instead of remembered.

Nothing here writes to ``data/`` except the pinned universe-cache copy §4.3
allows; ledgers live under ``experiments/ledgers`` via
``TRADING_PAPER_LEDGER_DIR`` (core.paper_trader.account_path).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EXPERIMENTS = ROOT / "experiments"
CONFIG_DIR = EXPERIMENTS / "config"
STATE_PATH = EXPERIMENTS / "campaign_state.json"
LEDGER_PATH = EXPERIMENTS / "multiplicity_ledger.jsonl"
OPERATOR_STATE = EXPERIMENTS / "_operator_state"
BARS_DIR = EXPERIMENTS / "_bars"
LEDGER_DIR = EXPERIMENTS / "ledgers"
DRIVER_DIR = EXPERIMENTS / "_driver"

WINDOW = {"stream_start": "2025-11-03", "duration_days": 261}
LONG_WINDOW = {"stream_start": "2014-11-01", "duration_days": 3020}
STALL_MINUTES = 20
MAX_CONSECUTIVE_FAILURES = 3

STEPS = (
    "prepare",
    "preflight",
    "launch",
    "poll",
    "collect",
    "analyze",
    "propose",
    "await_approval",
    "commit",
    "next_arm",
    "report",
)

STOP_AFTER = {
    "prepare": "preflight",
    "preflight": "launch",
    "launch": "poll",
    "poll": "collect",
    "collect": "analyze",
    "analyze": "propose",
    "propose": "await_approval",
    "await_approval": "commit",
    "commit": "next_arm",
    "next_arm": "prepare",
    "report": "prepare",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def base_request(market: str, n_symbols: int, **overrides: Any) -> dict:
    request = {
        "market": market,
        "n_symbols": n_symbols,
        "extra_symbols": "",
        "use_stream": True,
        "stream_start": WINDOW["stream_start"],
        "duration_days": WINDOW["duration_days"],
        "patterns_v2": True,
        "pattern_only": False,
        "volume_gate": True,
        "collect_first": False,
        "indicators_only": False,
    }
    request.update(overrides)
    return request


ARM_REGISTRY: dict[str, dict[str, Any]] = {
    "A0": {
        "market": "us",
        "purpose": "production-equivalent baseline (shipped defaults)",
        "hypothesis": None,
        "request": base_request("us", 2000),
    },
    "A0L": {
        "market": "us",
        "purpose": "pattern + exit engine only (no confidence/regime gates)",
        "hypothesis": None,
        "request": base_request("us", 2000, pattern_only=True, volume_gate=False),
    },
    "A0-500": {
        "market": "us",
        "purpose": "concentration check: does the result survive fewer names?",
        "hypothesis": None,
        "request": base_request("us", 500),
    },
    "A0-7k": {
        "market": "us",
        "purpose": "universe sensitivity: cost of liquidity",
        "hypothesis": None,
        "request": base_request("us", 7900),
    },
    "A0-12y": {
        "market": "us",
        "purpose": "sample-size escalation + regime coverage (§12.1)",
        "hypothesis": None,
        "request": base_request(
            "us", 2000,
            stream_start=LONG_WINDOW["stream_start"],
            duration_days=LONG_WINDOW["duration_days"],
        ),
    },
    "PH-1y": {
        "market": "ph",
        "purpose": "separate PH book, separate currency; never pooled with US",
        "hypothesis": None,
        "request": base_request("ph", 244),
    },
}


# ── arm configuration ───────────────────────────────────────────────────────
def arm_dir(arm: str) -> Path:
    return EXPERIMENTS / arm


def _default_config(arm: str) -> dict:
    if arm not in ARM_REGISTRY:
        raise KeyError(f"unknown arm {arm!r}; known: {sorted(ARM_REGISTRY)}")
    entry = ARM_REGISTRY[arm]
    request = dict(entry["request"])
    market = str(request.get("market") or entry["market"])
    return {
        "arm": arm,
        "market": market,
        "purpose": entry["purpose"],
        "hypothesis": entry["hypothesis"],
        "request": request,
        # A variant declares the files it is allowed to touch and the exact
        # constants it changed (§7.1). A baseline declares none.
        "knobs": dict(entry.get("knobs") or {}),
        "files": list(entry.get("files") or []),
        "universe": {
            "pin": str(EXPERIMENTS / f"universe_{market}_{request['n_symbols']}.json"),
            "n_symbols": int(request["n_symbols"]),
            "sha256": None,
        },
        "ledger_override_required": True,
        "allow_operator_ledger": False,
    }


def ensure_arm_config(arm: str) -> dict:
    """Read ``experiments/config/<arm>.json``, writing the registry default once."""
    path = CONFIG_DIR / f"{arm}.json"
    if not path.exists():
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        config = _default_config(arm)
        path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        return config
    config = json.loads(path.read_text(encoding="utf-8"))
    config.setdefault("arm", arm)
    return config


def write_default_configs() -> list[Path]:
    paths = []
    for arm in ARM_REGISTRY:
        ensure_arm_config(arm)
        paths.append(CONFIG_DIR / f"{arm}.json")
    return paths


def create_variant(
    arm: str,
    *,
    base: str = "A0L",
    knobs: dict[str, Any] | None = None,
    files: list[str] | None = None,
    hypothesis: str = "",
    purpose: str = "",
    prediction: str = "",
    kill_rule: str = "",
) -> dict:
    """Register A1…An: one knob changed from a baseline, same window/universe."""
    if arm in ARM_REGISTRY:
        raise ValueError(f"{arm} is a baseline arm; variants need their own id")
    path = CONFIG_DIR / f"{arm}.json"
    if path.exists():
        raise ValueError(f"{path} already exists")
    base_config = ensure_arm_config(base)
    config = json.loads(json.dumps(base_config))
    config.update({
        "arm": arm,
        "base_arm": base,
        "purpose": purpose or f"one knob changed from {base}",
        "hypothesis": hypothesis,
        "prediction": prediction,
        "kill_rule": kill_rule,
        "knobs": dict(knobs or {}),
        "files": list(files or []),
    })
    # The universe stays the base arm's pin: a variant must not change the
    # population it is being compared on.
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return config


def config_sha256(config: dict) -> str:
    return hashlib.sha256(
        json.dumps(config, sort_keys=True, default=str).encode()
    ).hexdigest()


# ── state file (§9.5) ───────────────────────────────────────────────────────
def load_state() -> dict:
    if not STATE_PATH.exists():
        return new_state([arm for arm in ARM_REGISTRY])
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return new_state([arm for arm in ARM_REGISTRY])


def new_state(arms: list[str]) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "campaign": "self-improve-11_1",
        "arm": arms[0] if arms else None,
        "step": "prepare",
        "arms": list(arms),
        "arms_done": [],
        "pending_approval": None,
        "failures": 0,
        "parked": None,
        "started_at": now,
        "updated_at": now,
    }


def save_state(state: dict) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    EXPERIMENTS.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
    tmp.replace(STATE_PATH)


def advance(state: dict) -> dict:
    """Move to the next step (or the next arm after the last step)."""
    current = str(state.get("step") or "prepare")
    nxt = STOP_AFTER.get(current, "prepare")
    if nxt == "prepare":
        done = list(state.get("arms_done") or [])
        arm = state.get("arm")
        if arm and arm not in done:
            done.append(arm)
        state["arms_done"] = done
        remaining = [a for a in state.get("arms") or [] if a not in done]
        state["arm"] = remaining[0] if remaining else None
        state["step"] = "prepare" if remaining else "report"
        return state
    state["step"] = nxt
    return state


def park(state: dict, reason: str) -> dict:
    state["parked"] = {"at": _now(), "reason": reason}
    save_state(state)
    return state


def has_change(config: dict) -> bool:
    """A strategy change is declared by its knob files, not by its prose."""
    return bool(config.get("files") or config.get("knobs"))


def skip_inapplicable(state: dict) -> dict:
    """Baseline arms have nothing to propose or approve; do not wait on a human.

    The approval gate exists to keep a *strategy change* from being accepted by
    the machine that proposed it. An arm that changes no file cannot reach it,
    so propose/await_approval collapse into the commit step. Without this the
    campaign would stall after the first baseline arm — the opposite of
    automated.
    """
    arm = state.get("arm")
    if not arm or state.get("step") not in ("propose", "await_approval"):
        return state
    try:
        config = ensure_arm_config(str(arm))
    except KeyError:
        return state
    if not has_change(config):
        state["step"] = "commit"
        state.setdefault("skipped", []).append(
            {"at": _now(), "arm": arm, "step": "propose/await_approval",
             "reason": "baseline arm: no strategy change to approve"}
        )
    return state


# ── multiplicity ledger (§12.2) ─────────────────────────────────────────────
def record_ledger(entry: dict[str, Any]) -> None:
    EXPERIMENTS.mkdir(parents=True, exist_ok=True)
    payload = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        **entry,
    }
    with LEDGER_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, default=str) + "\n")


def ledger_entries() -> list[dict]:
    if not LEDGER_PATH.exists():
        return []
    rows = []
    for line in LEDGER_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def search_size() -> int:
    """k: every arm ever run, abandoned ones included."""
    return len({str(row.get("arm")) for row in ledger_entries() if row.get("arm")})


# ── provenance ──────────────────────────────────────────────────────────────
def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    # rstrip only: `git status --porcelain` lines start with the two status
    # columns, and stripping the first line's leading space shifts every path
    # by one character (" M docs/x" -> "M docs/x" -> slice gives "ocs/x").
    return result.stdout.rstrip("\n")


def git_head() -> str:
    try:
        return git("rev-parse", "HEAD")
    except Exception:
        return "unknown"


def git_dirty_paths() -> list[str]:
    try:
        out = git("status", "--porcelain")
    except Exception:
        return []
    paths = []
    for line in out.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path)
    return paths


def engine_hash_now() -> str:
    from core.pattern_provenance import engine_hash

    return engine_hash()


def file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def json_sha256(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


# ── web API ─────────────────────────────────────────────────────────────────
def api_client():
    """Authenticated client for the book-owning web service (§5.5)."""
    import httpx
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    user = os.environ.get("WEB_UI_USERNAME")
    password = os.environ.get("WEB_UI_PASSWORD")
    if not user or not password:
        raise RuntimeError("WEB_UI_USERNAME/WEB_UI_PASSWORD missing from .env")
    base = os.environ.get("SELF_IMPROVE_WEB_URL") or "http://localhost:8080"
    return httpx.Client(base_url=base, timeout=120.0, auth=(user, password))


def _book_payload(client, market: str) -> dict:
    response = client.get("/api/paper/status", params={"market": market})
    response.raise_for_status()
    return response.json()


def book_summary(client, market: str) -> dict:
    book = _book_payload(client, market)
    stats = book.get("scan_stats") or {}
    return {
        "market": market,
        "running": bool(book.get("running")),
        "status": book.get("status"),
        "closed_count": book.get("closed_count"),
        "open_count": book.get("open_count"),
        "sim_days": stats.get("sim_days"),
        "scan_in_progress": stats.get("scan_in_progress"),
        "ledger_path": book.get("ledger_path"),
        "ledger_override": book.get("ledger_override"),
        "stream_blocked_by": book.get("stream_blocked_by"),
        "settings": book.get("settings"),
        "error": book.get("error"),
    }


def flat_book_gate(client, market: str) -> dict:
    """§5.2: refuse to launch on a non-flat book or a held stream port."""
    summary = book_summary(client, market)
    problems = []
    if summary["running"]:
        problems.append(f"{market.upper()} book is running")
    if summary["open_count"]:
        problems.append(f"{market.upper()} has {summary['open_count']} open position(s)")
    ledger = summary.get("ledger_path")
    pending = 0
    if ledger:
        try:
            payload = json.loads(Path(ledger).read_text(encoding="utf-8"))
            pending = len(payload.get("pending_entries") or [])
            open_positions = sum(len(v or []) for v in (payload.get("positions") or {}).values())
            if open_positions:
                problems.append(f"{ledger} holds {open_positions} open position(s)")
        except (OSError, json.JSONDecodeError):
            pass
    if pending:
        problems.append(f"{market.upper()} has {pending} pending entr(y/ies)")
    if summary.get("stream_blocked_by"):
        problems.append(f"stream port is held by {summary['stream_blocked_by'].upper()}")
    return {
        "ok": not problems,
        "problems": problems,
        "summary": summary,
        "ledger_path": ledger,
        "ledger_override": bool(summary.get("ledger_override")),
    }


def start_arm(client, request: dict) -> dict:
    response = client.post("/api/paper/start", json=request)
    return {"status_code": response.status_code, "body": response.text}


def stop_book(client, market: str) -> dict:
    response = client.post("/api/paper/stop", json={"market": market})
    return {"status_code": response.status_code, "body": response.text}


def reset_book(client, market: str) -> dict:
    response = client.post("/api/paper/reset", json={"market": market})
    return {"status_code": response.status_code, "body": response.text}


def reset_logs(client, market: str) -> dict:
    response = client.post("/api/paper/reset-logs", json={"market": market})
    return {"status_code": response.status_code, "body": response.text}


def export_book(client, market: str) -> dict:
    response = client.get("/api/paper/export", params={"market": market})
    response.raise_for_status()
    return response.json()


# ── universe pinning (§4.3) ─────────────────────────────────────────────────
def ensure_universe_pin(config: dict, *, fetch: bool = True) -> dict:
    from data.tv_client import TVClient

    pin = Path(config["universe"]["pin"])
    if not pin.is_absolute():
        pin = ROOT / pin
    if not pin.exists():
        if not fetch:
            raise RuntimeError(f"pinned universe missing: {pin} (and fetching is disabled)")
        rows = TVClient.fetch_universe_cached(int(config["universe"]["n_symbols"]), config["market"])
        if not rows:
            raise RuntimeError("screener returned no symbols: cannot pin a universe")
        pin.parent.mkdir(parents=True, exist_ok=True)
        pin.write_text(json.dumps(rows), encoding="utf-8")
    digest = file_sha256(pin)
    config["universe"]["pin"] = str(pin.relative_to(ROOT)) if pin.is_relative_to(ROOT) else str(pin)
    config["universe"]["sha256"] = digest
    return config


def restore_universe(config: dict) -> Path:
    """Copy the pinned list over the screener cache with a fresh mtime."""
    from data.tv_client import TVClient

    pin = Path(config["universe"]["pin"])
    if not pin.is_absolute():
        pin = ROOT / pin
    target = ROOT / TVClient.universe_cache_path(
        int(config["universe"]["n_symbols"]), config["market"],
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pin, target)
    os.utime(target, None)
    return target


# ── operator state (§5.3) ───────────────────────────────────────────────────
def backup_operator_state(*, stamp: str | None = None) -> dict[str, str]:
    from core.market import get_market
    from core.paper_trader import account_path
    from core.signal_log_store import signal_log_path

    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    OPERATOR_STATE.mkdir(parents=True, exist_ok=True)
    saved: dict[str, str] = {}
    for market in ("us", "ph"):
        profile = get_market(market)
        if profile.paper_account_path.exists():
            target = OPERATOR_STATE / f"paper_account.{market}.{stamp}.json"
            shutil.copyfile(profile.paper_account_path, target)
            saved[f"ledger_{market}"] = str(target)
        log = signal_log_path(market)
        if log.exists():
            target = OPERATOR_STATE / f"paper_signals_{market}.{stamp}.jsonl"
            shutil.copyfile(log, target)
            saved[f"signals_{market}"] = str(target)
    # Also the live ledger the service is actually using, when it has moved.
    for market in ("us", "ph"):
        live = account_path(market)
        if live.exists() and live.resolve() != get_market(market).paper_account_path.resolve():
            target = OPERATOR_STATE / f"live_ledger.{market}.{stamp}.json"
            shutil.copyfile(live, target)
            saved[f"live_{market}"] = str(target)
    return saved


def restore_operator_state(stamp: str) -> dict[str, str]:
    from core.market import get_market

    restored: dict[str, str] = {}
    for market in ("us", "ph"):
        source = OPERATOR_STATE / f"paper_account.{market}.{stamp}.json"
        target = get_market(market).paper_account_path
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            restored[f"ledger_{market}"] = str(target)
    return restored


# ── signal census (§5.7) ────────────────────────────────────────────────────
def _pid_alive(pid: int | None, *, expect: str | None = None) -> bool:
    """Alive *and* still the process we think it is.

    ``os.kill(pid, 0)`` also succeeds for zombies and for a recycled pid, which
    would leave the census silently dead while the request record claims a
    follower. Inspect the process's own command line instead.
    """
    if not pid:
        return False
    try:
        raw = Path(f"/proc/{int(pid)}/cmdline").read_bytes()
    except (OSError, ValueError, TypeError):
        return False
    if not raw:
        return False
    cmdline = raw.replace(b"\0", b" ").decode("utf-8", "ignore")
    if "tail" not in cmdline or "-F" not in cmdline:
        return False
    return expect is None or expect in cmdline


def _census_unit(arm: str) -> str:
    return f"self-improve-census-{str(arm).lower().replace('_', '-')}"


def _unit_active(unit: str) -> bool:
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", unit],
            capture_output=True, text=True, timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def _unit_main_pid(unit: str) -> int | None:
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "show", "-p", "MainPID", "--value", unit],
            capture_output=True, text=True, timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    try:
        pid = int(proc.stdout.strip() or 0)
    except ValueError:
        return None
    return pid or None


def start_signal_follower(arm: str, market: str = "us") -> dict:
    """Stream the self-compacting signal log for the arm's whole lifetime.

    A follower tied to the launching shell dies with it, and the early
    rejections — the whole point of the census — are gone before the arm ends.
    Prefer a transient systemd unit (survives any shell, restarts are visible
    in the journal); fall back to a detached process where systemd is absent.
    """
    import shutil as _shutil

    from core.signal_log_store import signal_log_path

    source = signal_log_path(market)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.touch(exist_ok=True)
    target = arm_dir(arm) / "signals_stream.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)

    if _shutil.which("systemd-run") and _shutil.which("systemctl"):
        unit = _census_unit(arm)
        subprocess.run(
            ["systemctl", "--user", "reset-failed", unit],
            capture_output=True, text=True, timeout=15,
        )
        proc = subprocess.run(
            [
                "systemd-run", "--user", "--unit", unit, "--collect",
                f"--property=StandardOutput=append:{target}",
                "--property=StandardError=null",
                "tail", "-n", "+1", "-F", str(source),
            ],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        )
        if proc.returncode == 0:
            return {
                "pid": _unit_main_pid(unit),
                "unit": unit,
                "source": str(source),
                "target": str(target),
            }

    handle = target.open("a", encoding="utf-8")
    process = subprocess.Popen(
        ["tail", "-n", "+1", "-F", str(source)],
        cwd=str(ROOT),
        stdout=handle,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    handle.close()
    return {"pid": process.pid, "source": str(source), "target": str(target)}


def ensure_signal_follower(arm: str, market: str = "us") -> dict:
    """Reuse a live follower; restart it if it died (self-healing census)."""
    info = (load_arm_request(arm) or {}).get("signal_follower") or {}
    target = str(info.get("target") or "")
    if target and Path(target).exists():
        unit = info.get("unit")
        if unit and _unit_active(str(unit)):
            return {**info, "alive": True}
        if not unit and _pid_alive(info.get("pid"), expect=target):
            return {**info, "alive": True}
    fresh = start_signal_follower(arm, market)
    fresh["alive"] = True
    return fresh


# ── arm artifacts ───────────────────────────────────────────────────────────
def arm_request_path(arm: str) -> Path:
    return arm_dir(arm) / "request.json"


def load_arm_request(arm: str) -> dict | None:
    path = arm_request_path(arm)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_arm_request(arm: str, payload: dict) -> Path:
    path = arm_request_path(arm)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return path


def collect_artifacts(client, config: dict) -> dict:
    """Export trades, copy the signal census + ledger, hash everything."""
    from core.paper_trader import account_path

    arm = str(config["arm"])
    market = str(config["market"])
    directory = arm_dir(arm)
    directory.mkdir(parents=True, exist_ok=True)

    export = export_book(client, market)
    export_path = directory / "export.json"
    export_path.write_text(json.dumps(export, indent=2, default=str), encoding="utf-8")

    from core.signal_log_store import signal_log_path

    tail_path = directory / "signals_us.jsonl" if market == "us" else directory / "signals_ph.jsonl"
    log = signal_log_path(market)
    if log.exists():
        shutil.copyfile(log, tail_path)

    ledger_source = account_path(market)
    ledger_path = directory / f"ledger_{market}.json"
    if ledger_source.exists():
        shutil.copyfile(ledger_source, ledger_path)

    book = next((b for b in export.get("books") or [] if str(b.get("market")) == market), {})
    stats = book.get("scan_stats") or {}
    artifacts = {
        "arm": arm,
        "market": market,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "closed_count": book.get("closed_count"),
        "sim_days": stats.get("sim_days"),
        "engine_hashes": sorted({
            str((row.get("resolved_rules") or {}).get("engine_sha256"))
            for row in (book.get("closed_trades") or [])
            if (row.get("resolved_rules") or {}).get("engine_sha256")
        }),
        "hashes": {
            name: file_sha256(path)
            for name, path in (
                ("export.json", export_path),
                ("signals_stream.jsonl", directory / "signals_stream.jsonl"),
                ("ledger.json", ledger_path),
            )
        },
        "universe_sha256": (config.get("universe") or {}).get("sha256"),
        "engine_hash_now": engine_hash_now(),
        "git_head": git_head(),
        "request_sha256": config_sha256(config),
    }
    (directory / "artifacts.json").write_text(
        json.dumps(artifacts, indent=2, default=str), encoding="utf-8",
    )
    return artifacts


def artifacts_complete(arm: str) -> dict:
    """D5: an arm is done when its export, census, report and request all exist."""
    directory = arm_dir(arm)
    required = ("export.json", "signals_stream.jsonl", "report.json", "request.json")
    missing = [name for name in required if not (directory / name).exists()]
    return {"complete": not missing, "missing": missing}


def collected_complete(arm: str) -> dict:
    """What the *collect* step produces; the report arrives in the analyze step."""
    directory = arm_dir(arm)
    required = ("export.json", "signals_stream.jsonl", "request.json")
    missing = [name for name in required if not (directory / name).exists()]
    return {"complete": not missing, "missing": missing}


# ── stall detector (§9.5) ───────────────────────────────────────────────────
WEB_UNIT_ENV = "SELF_IMPROVE_WEB_UNIT"


def restart_web_service(*, wait_seconds: int = 90) -> dict:
    """Bring the book-owning service back without a human.

    A dead web service stops every arm (no status, no start), so the driver
    repairs the one dependency it can: the unit. Bounded wait, recorded reason.
    """
    unit = os.environ.get(WEB_UNIT_ENV, "trading-web.service")
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "restart", unit],
            capture_output=True, text=True, timeout=120,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"unit": unit, "restarted": False, "reason": str(exc)}
    if proc.returncode != 0:
        return {"unit": unit, "restarted": False,
                "reason": (proc.stderr or proc.stdout).strip()[:300]}
    import httpx

    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        try:
            if httpx.get("http://127.0.0.1:8080/health", timeout=2.0).status_code == 200:
                return {"unit": unit, "restarted": True, "healthy": True}
        except Exception:
            time.sleep(1.0)
    return {"unit": unit, "restarted": True, "healthy": False}


def update_bars(*, timeout: int = 3600) -> dict:
    """Refresh daily bars when the freshness gate refuses the window (§5.4)."""
    python = ROOT / ".venv" / "bin" / "python"
    if not python.exists():
        return {"updated": False, "reason": "venv python missing"}
    try:
        proc = subprocess.run(
            [str(python), "main.py", "--update-db"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"updated": False, "reason": f"update-db exceeded {timeout}s"}
    return {
        "updated": proc.returncode == 0,
        "returncode": proc.returncode,
        "tail": (proc.stdout or "").strip().splitlines()[-1:] or [""],
    }


def release_stream_port() -> dict:
    """Kill whatever holds the paper stream port (stall abort, §9.6)."""
    try:
        from config import settings

        port = int(settings.papertrade_stream_port)
    except Exception:
        return {"port": None, "released": False, "reason": "port unknown"}
    try:
        proc = subprocess.run(
            ["fuser", "-k", f"{port}/tcp"],
            capture_output=True, text=True, timeout=10,
        )
        return {"port": port, "released": proc.returncode == 0,
                "stderr": proc.stderr.strip()}
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"port": port, "released": False, "reason": str(exc)}


def progress_signature(summary: dict) -> str:
    return f"{summary.get('closed_count')}:{summary.get('sim_days')}"


def is_stalled(
    last_change_at: datetime | None,
    now: datetime | None = None,
    *,
    minutes: int = STALL_MINUTES,
) -> bool:
    if last_change_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now - last_change_at > timedelta(minutes=minutes)


# ── commit guardrail (§9.6) ─────────────────────────────────────────────────
def reviewed_path(arm: str) -> Path:
    return arm_dir(arm) / "reviewed.json"


def record_review(arm: str, files: list[str], *, by: str = "driver") -> Path:
    """The driver diffs a coder edit against §7.1 and records that it did."""
    path = reviewed_path(arm)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "arm": arm,
        "at": _now(),
        "by": by,
        "files": files,
        "diff": git("diff", "--", *files) if files else "",
    }, indent=2), encoding="utf-8")
    return path


def commit_scope_problem(config: dict, *, allow_paths: list[str] | None = None) -> list[str]:
    """Files the coder/driver must never sweep into an arm commit."""
    declared = {str(path) for path in (config.get("files") or [])}
    declared |= {str(path) for path in (allow_paths or [])}
    offenders = []
    for path in git_dirty_paths():
        normalised = path.replace("\\", "/")
        if normalised.startswith("docs/self-improve"):
            continue
        if normalised.startswith("experiments/"):  # gitignored; defensive
            continue
        if normalised in declared:
            continue
        offenders.append(normalised)
    return offenders


# ── one-arm orchestration (shared by the runner and the step driver) ────────
def request_for(config: dict) -> dict:
    request = dict(config["request"])
    request.setdefault("market", config["market"])
    return request


def preflight(config: dict, *, client=None, check_db: bool = True) -> dict:
    """§5.2/§5.3/§5.4/§5.5: backups, flat book, ledger override, fresh bars."""
    arm = str(config["arm"])
    market = str(config["market"])
    result: dict = {"arm": arm, "at": _now(), "backups": backup_operator_state()}
    if check_db:
        try:
            import contextlib
            import io

            from data.check import run_check

            # run_check prints a full table; the tick log is line-delimited
            # JSON, so keep its chatter out of it.
            report = io.StringIO()
            with contextlib.redirect_stdout(report):
                rc = run_check(market=market)
            result["db_check"] = {"market": market, "returncode": rc}
            if rc != 0:
                result.update(
                    ok=False,
                    reason=(
                        f"daily_bars for {market} is stale (--check-db exit {rc}); "
                        "run main.py --update-db before starting an arm"
                    ),
                )
                return result
        except Exception as exc:
            # A missing DB is not a stale DB: record it, let the flat-book gate
            # and the launch decide. The analyzer reports missing bars too.
            result["db_check"] = {"market": market, "error": f"{type(exc).__name__}: {exc}"}
    if client is not None:
        gate = flat_book_gate(client, market)
        result["flat_book_gate"] = gate
        if not gate["ok"]:
            result.update(ok=False, reason="; ".join(gate["problems"]))
            return result
        override = bool(gate.get("ledger_override"))
        result["ledger_override"] = override
        if not override and not config.get("allow_operator_ledger"):
            result.update(
                ok=False,
                reason=(
                    "the web service is writing the operator's ledger; restart it with "
                    "TRADING_PAPER_LEDGER_DIR=experiments/ledgers (U0), or set "
                    "allow_operator_ledger=true to accept the §5.3 backup risk"
                ),
            )
            return result
    result["ok"] = True
    path = arm_dir(arm) / "preflight.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


def launch(config: dict, *, client=None, force: bool = False) -> dict:
    """§5.6/§5.8: pin the universe, reset the arm ledger, start the census, POST."""
    arm = str(config["arm"])
    market = str(config["market"])
    existing = load_arm_request(arm)
    if existing and existing.get("started") and not force:
        return {"arm": arm, "ok": True, "already_started": existing.get("started")}

    reset = None
    if client is not None and config.get("reset_before_launch", True):
        # A previous arm's book must not leak into this one. Reset is only safe
        # because the ledger is the arm's own (U0); the operator's book is
        # never reset without explicit consent, and preflight refuses that.
        summary = book_summary(client, market)
        if summary.get("ledger_override") or config.get("allow_operator_ledger"):
            reset = reset_book(client, market)
        else:
            return {"arm": arm, "ok": False,
                    "reason": "refusing to reset a ledger that is not the arm's own"}

    pin_target = restore_universe(config)
    follower = start_signal_follower(arm, market)
    request = request_for(config)
    started_at = _now()
    payload = {
        "arm": arm,
        "started": started_at,
        "request": request,
        "config": config,
        "config_sha256": config_sha256(config),
        "universe": config["universe"],
        "universe_cache": str(pin_target),
        "signal_follower": follower,
        "reset": reset,
        "engine_hash": engine_hash_now(),
        "git_head": git_head(),
    }
    if client is not None:
        reset_logs(client, market)
        response = start_arm(client, request)
        payload["response"] = response
        if response["status_code"] != 200:
            save_arm_request(arm, payload)
            return {"arm": arm, "ok": False, "response": response}
    save_arm_request(arm, payload)
    record_ledger({
        "arm": arm,
        "event": "launched",
        "hypothesis": config.get("hypothesis"),
        "knobs": config.get("knobs") or {},
        "files": config.get("files") or [],
        "request_sha256": payload["config_sha256"],
        "engine_hash": payload["engine_hash"],
        "started": started_at,
    })
    return {"arm": arm, "ok": True, "started": started_at,
            "response": payload.get("response")}


def poll(config: dict, *, client) -> dict:
    """§9.5 poll: non-blocking, records progress, declares a stall."""
    arm = str(config["arm"])
    market = str(config["market"])
    request = load_arm_request(arm) or {}
    # The census must outlive every shell that starts it: re-attach if it died.
    follower = ensure_signal_follower(arm, market)
    if follower != (request.get("signal_follower") or {}):
        request["signal_follower"] = follower
    summary = book_summary(client, market)
    signature = progress_signature(summary)
    history = request.setdefault("progress", [])
    last = history[-1] if history else None
    changed = last is None or last.get("signature") != signature
    entry = {
        "at": _now(), "signature": signature,
        **{key: summary.get(key) for key in (
            "running", "status", "closed_count", "open_count", "sim_days",
            "scan_in_progress", "error")},
    }
    history.append(entry)
    if changed or not request.get("last_change"):
        request["last_change"] = entry["at"]
    stalled_since = datetime.fromisoformat(request["last_change"]) if request.get("last_change") else None
    request["stalled"] = is_stalled(stalled_since)
    request["done"] = (not summary["running"]) and not summary.get("error")
    if request["stalled"]:
        # §9.6: abort the arm and free the stream port, so the next attempt is
        # not blocked by a half-dead replay server.
        request["stream_release"] = release_stream_port()
    save_arm_request(arm, request)
    if request["stalled"]:
        (arm_dir(arm) / "STALLED.txt").write_text(
            f"No closed_count/sim_days movement for {STALL_MINUTES} minutes.\n"
            "Check: stream server alive (ss -ltnp | grep 8765), web service status, "
            "and whether new sessions are being scanned.\n"
            + json.dumps(summary, indent=2, default=str),
            encoding="utf-8",
        )
    return {"arm": arm, "summary": summary, "stalled": bool(request["stalled"]),
            "done": bool(request["done"])}


def collect(config: dict, *, client, force: bool = False) -> dict:
    arm = str(config["arm"])
    market = str(config["market"])
    if collected_complete(arm)["complete"] and not force:
        return {"arm": arm, "already_collected": True,
                "artifacts_complete": True}
    stop = stop_book(client, market)
    artifacts = collect_artifacts(client, config)
    request = load_arm_request(arm) or {}
    request["collected"] = artifacts["collected_at"]
    request["artifacts"] = artifacts
    request["stop_response"] = stop
    save_arm_request(arm, request)
    return {"arm": arm, "artifacts": artifacts,
            "missing": artifacts_complete(arm)["missing"]}


def analyze_arm(config: dict, *, allow_db: bool = True) -> dict:
    """Run §6 over the collected artifacts and write report.json + report.md."""
    from core.self_improve_analysis import build_report, write_report
    from core.self_improve_bars import BarsProvider

    arm = str(config["arm"])
    market = str(config["market"])
    directory = arm_dir(arm)
    export_path = directory / "export.json"
    if not export_path.exists():
        raise RuntimeError(f"{export_path} missing: run the collect step first")
    export = json.loads(export_path.read_text(encoding="utf-8"))

    provider = BarsProvider(BARS_DIR, market=market, allow_db=allow_db)
    book = next(
        (b for b in export.get("books") or [] if str(b.get("market")) == market), None,
    )
    if book is None:
        raise RuntimeError(f"export has no {market} book")
    for row in book.get("closed_trades") or []:
        provider.persist(str(row.get("symbol") or "").upper())

    signals = []
    stream_path = directory / "signals_stream.jsonl"
    if stream_path.exists():
        for line in stream_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                signals.append(row)

    report = build_report(
        export, arm=arm, market=market, provider=provider, signals=signals,
    )
    paths = write_report(report, directory)
    record_ledger({
        "arm": arm,
        "event": "analyzed",
        "hypothesis": config.get("hypothesis"),
        "calibration_passed": bool(report["calibration"]["passed"]),
        "n": (report.get("metrics") or {}).get("n"),
        "mean_r": (report.get("metrics") or {}).get("mean_r"),
        "mde_r": (report.get("power") or {}).get("mde_r"),
        "report": paths["json"],
    })
    return {"report": report, "paths": paths,
            "ok": bool(report["calibration"]["passed"])}


def propose(config: dict, report: dict) -> Path:
    """§9.6 approval gate: hypothesis, diff, predicted sign, kill rule."""
    arm = str(config["arm"])
    metrics = report.get("metrics") or {}
    power = report.get("power") or {}
    gate = report.get("calibration") or {}
    lines = [
        f"# {arm} — proposal",
        "",
        f"- hypothesis: {config.get('hypothesis') or 'none (baseline arm)'}",
        f"- purpose: {config.get('purpose') or '—'}",
        f"- knob files: {', '.join(config.get('files') or []) or 'none'}",
        f"- knobs: `{json.dumps(config.get('knobs') or {})}`",
        "",
        "## Evidence",
        "",
        f"- calibration: {'PASS' if gate.get('passed') else 'FAIL'} "
        f"(residual {gate.get('residual')})",
        f"- n={metrics.get('n')} meanR={metrics.get('mean_r')} "
        f"CI={metrics.get('ci95_r')} netMeanR={metrics.get('net_mean_r')} "
        f"MDE={power.get('mde_r')}",
        f"- attribution: {(report.get('attribution') or {}).get('statement')}",
        f"- gate economics: {(report.get('gates') or {}).get('verdict')}",
        "",
        "## Decision (human)",
        "",
        "Write `experiments/" + arm + "/decision.json` with "
        '`{"decision": "approve" | "reject", "by": "<you>", "note": "..."}`.',
        "The driver never self-approves a strategy change and never pushes.",
        "",
        "## Predicted sign and kill rule",
        "",
        f"{config.get('prediction') or 'State the predicted sign before the arm runs.'}",
        f"Kill rule: {config.get('kill_rule') or 'fail holdout or split-half ⇒ rejected'}",
    ]
    path = arm_dir(arm) / "PROPOSAL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_decision(arm: str) -> dict | None:
    path = arm_dir(arm) / "decision.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    decision = str(payload.get("decision") or "").strip().lower()
    return payload if decision in ("approve", "reject") else None


# ── findings document (§7.2.7, D6/D8) ───────────────────────────────────────
FINDINGS_PATH = ROOT / "docs" / "self-improve-findings.md"


def findings_marker(arm: str, digest: str) -> str:
    return f"<!-- arm:{arm}:{digest[:12]} -->"


def append_findings(arm: str, report: dict, *, body: str | None = None) -> Path:
    """Append one arm's numbers so the decision log lives in the repo."""
    from core.self_improve_analysis import render_markdown

    FINDINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = FINDINGS_PATH.read_text(encoding="utf-8") if FINDINGS_PATH.exists() else (
        "# Self-improve findings\n\n"
        "Per-arm record for docs/self-improve-11_1.md. A rejected arm is a result.\n"
    )
    digest = json_sha256({"arm": arm, "calibration": report.get("calibration"),
                          "metrics": report.get("metrics")})
    marker = findings_marker(arm, digest)
    if marker in text:
        return FINDINGS_PATH
    section = body or render_markdown(report)
    FINDINGS_PATH.write_text(
        text.rstrip() + f"\n\n{marker}\n\n" + section.strip() + "\n",
        encoding="utf-8",
    )
    return FINDINGS_PATH


def refresh_findings(arm: str, report: dict, *, body: str | None = None) -> Path:
    """Replace one arm's section in place after a re-analysis.

    Appending a second section would leave two contradictory records; the
    newest analysis wins, and everything after the section (later arms,
    digests) is preserved.
    """
    from core.self_improve_analysis import render_markdown

    if not FINDINGS_PATH.exists():
        return append_findings(arm, report, body=body)
    text = FINDINGS_PATH.read_text(encoding="utf-8")
    start = text.find(f"<!-- arm:{arm}:")
    if start == -1:
        return append_findings(arm, report, body=body)
    nxt = text.find("<!--", start + 1)
    end = nxt if nxt != -1 else len(text)
    digest = json_sha256({"arm": arm, "calibration": report.get("calibration"),
                          "metrics": report.get("metrics")})
    section = (
        f"{findings_marker(arm, digest)}\n\n"
        + (body or render_markdown(report)).strip()
        + "\n\n"
    )
    FINDINGS_PATH.write_text(text[:start] + section + text[end:], encoding="utf-8")
    return FINDINGS_PATH


def append_termination(state: dict, *, reason: str = "") -> Path:
    """§12: k, what was found, and every question the sample cannot settle."""
    entries = ledger_entries()
    analyzed = [row for row in entries if row.get("event") == "analyzed"]
    lines = [
        "\n\n## Termination record (§12)",
        "",
        f"- stopped at: {_now()}",
        f"- reason: {reason or state.get('parked') or 'all arms complete'}",
        f"- arms run: {', '.join(state.get('arms_done') or []) or 'none'}",
        f"- search size k (multiplicity ledger): {search_size()}",
        f"- analyzed arms: {len(analyzed)}",
        "",
        "| arm | calibration | n | mean R | MDE | hypothesis |",
        "|---|---|---|---|---|---|",
    ]
    for row in analyzed:
        lines.append(
            f"| {row.get('arm')} | {'PASS' if row.get('calibration_passed') else 'FAIL'} "
            f"| {row.get('n')} | {row.get('mean_r')} | {row.get('mde_r')} "
            f"| {row.get('hypothesis') or '—'} |"
        )
    lines += [
        "",
        "Unresolved list: every hypothesis whose required n exceeds the sample it "
        "received is listed here rather than shipped as a change.",
        "",
    ]
    FINDINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FINDINGS_PATH.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return FINDINGS_PATH


def append_digest(state: dict, *, open_questions: list[str] | None = None) -> Path:
    """§9.7 daily digest: today's numbers and the questions still open."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    marker = f"<!-- digest:{day} -->"
    FINDINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = FINDINGS_PATH.read_text(encoding="utf-8") if FINDINGS_PATH.exists() else ""
    if marker in text:
        return FINDINGS_PATH
    entries = ledger_entries()
    analyzed = [row for row in entries if row.get("event") == "analyzed"]
    lines = [
        "",
        marker,
        f"### Digest {day}",
        "",
        f"- arm: {state.get('arm') or 'none'} | step: {state.get('step')} | "
        f"parked: {(state.get('parked') or {}).get('reason') or 'no'}",
        f"- arms done: {', '.join(state.get('arms_done') or []) or 'none'} | "
        f"search size k: {search_size()}",
        "",
    ]
    if analyzed:
        lines += ["| arm | n | mean R | MDE | hypothesis |", "|---|---|---|---|---|"]
        for row in analyzed:
            lines.append(
                f"| {row.get('arm')} | {row.get('n')} | {row.get('mean_r')} "
                f"| {row.get('mde_r')} | {row.get('hypothesis') or '—'} |"
            )
        lines.append("")
    pending = state.get("pending_approval")
    if pending:
        lines.append(f"- waiting on a human decision: {pending.get('proposal')}")
    for question in open_questions or []:
        lines.append(f"- open: {question}")
    if not open_questions:
        lines.append("- open: (name the question the next arm answers)")
    lines.append("")
    with FINDINGS_PATH.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return FINDINGS_PATH
