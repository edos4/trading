#!/usr/bin/env python
"""Arm runner for docs/self-improve-11_1.md — one arm, idempotent, guarded.

    scripts/self_improve_run.sh prepare   --arm A0L
    scripts/self_improve_run.sh preflight --arm A0L
    scripts/self_improve_run.sh launch    --arm A0L
    scripts/self_improve_run.sh poll      --arm A0L
    scripts/self_improve_run.sh collect   --arm A0L
    scripts/self_improve_run.sh status    --arm A0L
    scripts/self_improve_run.sh restore   --stamp <stamp>

All logic lives in ``core/self_improve_campaign.py`` so the step driver runs
exactly the same code path. Every subcommand is safe to repeat.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import self_improve_campaign as camp  # noqa: E402


def _print(payload: dict) -> None:
    print(json.dumps(payload, indent=2, default=str))


def cmd_prepare(args) -> int:
    configs = camp.write_default_configs()
    config = camp.ensure_universe_pin(camp.ensure_arm_config(args.arm), fetch=not args.no_fetch)
    (camp.CONFIG_DIR / f"{args.arm}.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8",
    )
    _print({
        "arm": args.arm,
        "configs": [str(path) for path in configs],
        "universe": config["universe"],
        "engine_hash": camp.engine_hash_now(),
        "git_head": camp.git_head(),
    })
    return 0


def cmd_preflight(args) -> int:
    config = camp.ensure_arm_config(args.arm)
    client = None
    if not args.no_api:
        try:
            client = camp.api_client()
        except Exception as exc:
            _print({"arm": args.arm, "ok": False,
                    "reason": f"web service client unavailable: {exc}"})
            return 2
    try:
        result = camp.preflight(config, client=client)
    finally:
        if client is not None:
            client.close()
    _print(result)
    return 0 if result.get("ok") else 2


def cmd_launch(args) -> int:
    config = camp.ensure_arm_config(args.arm)
    client = None
    if not args.no_api:
        try:
            client = camp.api_client()
        except Exception as exc:
            _print({"arm": args.arm, "ok": False,
                    "reason": f"web service client unavailable: {exc}"})
            return 2
    try:
        result = camp.launch(config, client=client, force=args.force)
    finally:
        if client is not None:
            client.close()
    _print(result)
    return 0 if result.get("ok") else 2


def cmd_poll(args) -> int:
    config = camp.ensure_arm_config(args.arm)
    client = camp.api_client()
    try:
        result = camp.poll(config, client=client)
    finally:
        client.close()
    _print(result)
    return 0


def cmd_collect(args) -> int:
    config = camp.ensure_arm_config(args.arm)
    client = camp.api_client()
    try:
        result = camp.collect(config, client=client, force=args.force)
    finally:
        client.close()
    _print({**result, "note": "report.json is written by the analyze step"})
    return 0 if result.get("artifacts") else 2


def cmd_status(args) -> int:
    request = camp.load_arm_request(args.arm) or {}
    _print({
        "arm": args.arm,
        "state": camp.load_state(),
        "request_started": request.get("started"),
        "last_change": request.get("last_change"),
        "stalled": request.get("stalled"),
        "artifacts": camp.artifacts_complete(args.arm),
        "ledger_entries": len(camp.ledger_entries()),
        "search_size_k": camp.search_size(),
    })
    return 0


def cmd_configs(args) -> int:
    _print({"configs": [str(path) for path in camp.write_default_configs()]})
    return 0


def cmd_variant(args) -> int:
    knobs = {}
    for item in args.knob or []:
        if "=" not in item:
            _print({"ok": False, "reason": f"--knob must be KEY=VALUE, got {item!r}"})
            return 2
        key, value = item.split("=", 1)
        knobs[key.strip()] = value.strip()
    config = camp.create_variant(
        args.arm,
        base=args.base,
        knobs=knobs,
        files=args.file or [],
        hypothesis=args.hypothesis or "",
        purpose=args.purpose or "",
        prediction=args.prediction or "",
        kill_rule=args.kill_rule or "",
    )
    _print({"arm": config["arm"], "base_arm": config.get("base_arm"),
            "knobs": config["knobs"], "files": config["files"],
            "config": str(camp.CONFIG_DIR / f"{config['arm']}.json")})
    return 0


def cmd_restore(args) -> int:
    if not args.stamp:
        _print({"ok": False,
                "reason": "--stamp is required (see experiments/_operator_state)"})
        return 2
    restored = camp.restore_operator_state(args.stamp)
    subprocess.run(["bash", str(ROOT / "restart.sh")], check=False)
    _print({"restored": restored})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=(
        "prepare", "preflight", "launch", "poll", "collect", "status", "configs",
        "variant", "restore",
    ))
    parser.add_argument("--arm", default="A0L")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-api", action="store_true",
                        help="offline: config/hash work only, no web service")
    parser.add_argument("--no-fetch", action="store_true",
                        help="never fetch a universe pin; fail if it is missing")
    parser.add_argument("--stamp", default=None)
    parser.add_argument("--base", default="A0L", help="variant: baseline arm")
    parser.add_argument("--knob", action="append", default=None,
                        help="variant: KEY=VALUE (repeatable)")
    parser.add_argument("--file", action="append", default=None,
                        help="variant: file the edit may touch (repeatable)")
    parser.add_argument("--hypothesis", default="", help="variant: hypothesis id/text")
    parser.add_argument("--purpose", default="", help="variant: what it isolates")
    parser.add_argument("--prediction", default="", help="variant: predicted sign")
    parser.add_argument("--kill-rule", dest="kill_rule", default="", help="variant: kill rule")
    args = parser.parse_args(argv)

    handlers = {
        "prepare": cmd_prepare,
        "preflight": cmd_preflight,
        "launch": cmd_launch,
        "poll": cmd_poll,
        "collect": cmd_collect,
        "status": cmd_status,
        "configs": cmd_configs,
        "variant": cmd_variant,
        "restore": cmd_restore,
    }
    try:
        return handlers[args.command](args)
    except Exception as exc:
        print(f"{args.command} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
