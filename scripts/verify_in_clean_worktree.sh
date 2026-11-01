#!/usr/bin/env bash
# D9 — verify a change in a throwaway worktree, so failures inherited from the
# base ref are never mistaken for new ones (docs/self-improve-11_1.md §7.2.8).
#
#   scripts/verify_in_clean_worktree.sh            # baseline: main
#   scripts/verify_in_clean_worktree.sh origin/main
#   scripts/verify_in_clean_worktree.sh main -- -x -k paper
#
# Exit 0 when the working tree adds no failures on top of the baseline,
# 1 when it does, 2 when the run itself could not be completed.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE_REF="${1:-main}"
shift || true
EXTRA=()
if [[ "${1:-}" == "--" ]]; then
  shift
  EXTRA=("$@")
fi

PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "verify: $PY missing — create the venv first (python3 -m venv .venv)" >&2
  exit 2
fi

WORKTREE="$(mktemp -d "/tmp/verify-${BASE_REF//\//-}-XXXXXX")"
rmdir "$WORKTREE" 2>/dev/null || true
LOG_DIR="$(mktemp -d /tmp/verify-logs-XXXXXX)"

cleanup() {
  git -C "$ROOT" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  git -C "$ROOT" worktree prune >/dev/null 2>&1 || true
}
trap cleanup EXIT

run_suite() {
  local cwd="$1" out="$2"
  ( cd "$cwd" && env PYTHONPATH= "$PY" -m pytest -m "not slow" -q --tb=no \
      -p no:cacheprovider "${EXTRA[@]+"${EXTRA[@]}"}" ) >"$out" 2>&1
  return $?
}

echo "verify: baseline $BASE_REF in $WORKTREE"
if ! git -C "$ROOT" worktree add --detach "$WORKTREE" "$BASE_REF" >/dev/null 2>&1; then
  echo "verify: could not create a worktree at $BASE_REF" >&2
  exit 2
fi
run_suite "$WORKTREE" "$LOG_DIR/baseline.txt"
BASELINE_STATUS=$?

echo "verify: current working tree in $ROOT"
run_suite "$ROOT" "$LOG_DIR/current.txt"
CURRENT_STATUS=$?

failures() {
  grep -E '^FAILED ' "$1" 2>/dev/null | sed 's/ - .*$//' | sort -u
}

failures "$LOG_DIR/baseline.txt" >"$LOG_DIR/baseline.failures"
failures "$LOG_DIR/current.txt" >"$LOG_DIR/current.failures"
comm -13 "$LOG_DIR/baseline.failures" "$LOG_DIR/current.failures" >"$LOG_DIR/new.failures"
comm -23 "$LOG_DIR/baseline.failures" "$LOG_DIR/current.failures" >"$LOG_DIR/fixed.failures"

echo
echo "── inherited failures (also fail on $BASE_REF): $(wc -l <"$LOG_DIR/baseline.failures")"
sed 's/^/   /' "$LOG_DIR/baseline.failures"
echo "── fixed by this change: $(wc -l <"$LOG_DIR/fixed.failures")"
sed 's/^/   /' "$LOG_DIR/fixed.failures"
echo "── NEW failures (caused by this change): $(wc -l <"$LOG_DIR/new.failures")"
sed 's/^/   /' "$LOG_DIR/new.failures"
echo
echo "summary: baseline exit=$BASELINE_STATUS current exit=$CURRENT_STATUS"
echo "logs: $LOG_DIR"

if [[ -s "$LOG_DIR/new.failures" ]]; then
  echo "verify: FAILED — this change introduces $(wc -l <"$LOG_DIR/new.failures") new failure(s)" >&2
  exit 1
fi
if [[ "$CURRENT_STATUS" -ne 0 && "$BASELINE_STATUS" -ne 0 && ! -s "$LOG_DIR/fixed.failures" ]]; then
  echo "verify: no new failures; the suite was already red on $BASE_REF (inherited)" >&2
fi
if [[ "$CURRENT_STATUS" -eq 3 || "$BASELINE_STATUS" -eq 3 ]]; then
  echo "verify: pytest was interrupted" >&2
  exit 2
fi
echo "verify: OK — no new failures relative to $BASE_REF"
exit 0
