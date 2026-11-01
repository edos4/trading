# Self-improve campaign — one step

You are the **driver** for `docs/self-improve-11_1.md` §9.5. Advance **exactly
one** step of the campaign, then stop. Do not run two steps, do not invent a
step, do not merge to `main`, and never `git push`.

## Do this

1. Run one step and read its JSON verdict:

   ```sh
   cd ~/codes/trading && .venv/bin/python scripts/self_improve_step.py
   ```

2. Report, in this order:
   - the step that ran and whether it advanced (`ok`, `advanced`, `next_step`);
   - for `poll`: `closed_count`, `sim_days`, `stalled`;
   - for `analyze`: calibration PASS/FAIL, `n`, `mean_r`, `ci95_r`,
     `net_mean_r`, `mde_r`, and whether the arm is **unresolved at this n**;
   - for `await_approval`: that it is waiting and where the proposal is;
   - for `commit`: the commit hash, or that nothing was committed.

3. If the verdict has `"recovery": "..."`, the driver repaired or retired the
   problem itself: report the action (`action`, `attempt`, `skipped_arm`). Do
   not intervene, do not retry, do not write `decision.json`.

4. If the verdict has `"retry": true`, say what was missing. The timer's next
   tick retries it; the driver retires an arm only after its recovery budget.

## Rules that are not yours to relax

- **One step per invocation.** The state file is the source of truth.
- **No strategy change without a human `decision.json`.** A `propose` step
  writes `experiments/<arm>/PROPOSAL.md`; a human writes
  `experiments/<arm>/decision.json` with `{"decision": "approve|reject"}`.
  Never write it yourself, even if the numbers look good.
- **Do not edit the knobs.** Code edits are dispatched to the `trading-coder`
  sub-agent, one file at a time, and only for the files the arm declares. Diff
  the result against §7.1, then record that you did before the commit step can
  run: `.venv/bin/python scripts/self_improve_step.py --review`. Without that
  marker the `commit` step refuses — a plausible extra edit is a 27B model's
  characteristic failure.
- **No attribution in commits.** No `Co-Authored-By`, no "generated with".
- **Quote the power statement.** Never present a small-sample result as a
  finding; §6.11's MDE travels with every number you report.
- If the analyzer fails calibration, the arm is **not** a result: report the
  residual and stop.

## Context you may need

- Arms, windows and the knob inventory: `docs/self-improve-11_1.md` §4 and §7.1.
- State machine: §9.5. Guardrails: §9.6. Termination: §12.
- Per-arm artifacts: `experiments/<arm>/` (export, signal census, report).
- The findings document (`docs/self-improve-findings.md`) is written by the
  `analyze` step; do not hand-edit the numbers in it.
