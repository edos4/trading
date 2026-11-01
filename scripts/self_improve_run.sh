#!/usr/bin/env bash
# Arm runner for docs/self-improve-11_1.md (D2). Thin wrapper so the whole
# campaign is driven from one documented entry point:
#
#   scripts/self_improve_run.sh prepare  --arm A0L
#   scripts/self_improve_run.sh preflight --arm A0L
#   scripts/self_improve_run.sh launch   --arm A0L
#   scripts/self_improve_run.sh poll     --arm A0L
#   scripts/self_improve_run.sh collect  --arm A0L
#   scripts/self_improve_run.sh status   --arm A0L
#   scripts/self_improve_run.sh restore  --stamp <stamp from experiments/_operator_state>
#
# Every subcommand is idempotent; the guardrails live in the Python module
# (core/self_improve_campaign.py), not in this file.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi

exec "$PY" "$ROOT/scripts/self_improve_run.py" "$@"
