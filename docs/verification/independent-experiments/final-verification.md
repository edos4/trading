# Independent experiments verification handoff

November 26, 2026. The six native programs are admitted through the checked catalog and share the normal Experiments batch. The default batch includes all 449 folders. The `custom code` shortcut submits the six explicit IDs. Every program ran from its tracked JSON fixture in a clean checkout without `.env`, server state, source media or credentials.

The final engine digest is `621da9ea6d8d647e2dee456617482f5ab32e8b9d63329bf91577ccc9b9aa7ec0`. The verification changes cover the clean fixture import path, training-only coverage, the 110 partial-session display and 048 pre-window zone retention.

## Experiment checks

| Check | Result |
| --- | --- |
| `.venv/bin/pytest -q core/test_independent_experiments.py` | 30 passed. Includes full CLI/direct/selected/frozen parity, one- versus six-worker equality, holdout availability isolation, partial session charts, and carried FVG zones. |
| `.venv/bin/pytest -q core/test_experiments.py core/test_experiments_audit.py core/test_experiment_revision_replay.py core/test_experiment_coding_context.py core/test_experiment_comparisons.py web/test_experiments_api.py` | 148 passed. |
| `node web/test_experiments.cjs` | Passed the default and shortcut form flow, chart opening without a record, and legacy browser-state checks. |
| Archived source and capture integrity | All six videos and writeups matched the reviewed digests. The twelve fixture JPEGs decoded. Source frames and responsive checks are recorded in [406](406.md) and the [five indicator comparisons](indicators.md). |
| Configured history owner | One read-only service run on A for November 25–28, 2025 completed all six and saved all six charts. The evaluation window had 66 cash-session 15m bars, 15 complete 1h bars, two complete 4h bars and three daily references. The early close contributed no complete 4h bar. |

## Repository-wide check

`.venv/bin/pytest -q -m "not slow"` passed 5,039 tests with 155 skipped, 10 deselected and one failure. The only failure is `data/test_ensure_history.py::test_fetch_symbol_fill_all_upserts_entire_series`. Its fake connection lacks the cursor method used by `core/history_maintenance.py::merge_provider_rows`. The same test fails with the same exception in a temporary checkout of the planning commit `bcb74ee`. The repository rule protects `data/`, including this test. A corrected test double or an authorized replacement check is required to close the full-suite gate.

## Source limits

| ID | Verified output and remaining limits |
| --- | --- |
| 406 | Four independent long books. The course poster leaves interval and execution open. The implementation records its daily, close-seeded EMA, common warmup and next-open conventions. |
| 110 | The 25% and 2× demonstration is the default. The later 35% and 1.2× editor conflicts with its accompanying chat, and the earlier editor's wick subtraction conflicts with the geometric lower-wick length. The midpoint is priced. The stop, 2R distance and position rules remain unspecified. |
| 056 | Population Z, EMA3, momentum, preset alternatives and completed 1h/4h context. Automated pivots, divergence direction wording, trend persistence and priced exits remain unresolved. |
| 145 | Separate code and source pins for the same baseline, including separately confirmed divergence anchors and the signed table. Automatic pivot selection and trading rules remain unresolved. |
| 353 | Three EMA curves and strict alignment. The source viewer preserves the illustrated BUY callouts. New market data lacks a specified pullback trigger, tolerated penetration or exit. |
| 048 | 1h/4h formation, later 15m retests and inverse-zone observations. Displacement thresholds, sweep and structure anchors, rejection, freshness, trend, target selection and the stop buffer remain unspecified. The two observed stop references stay distinct. |

SPY had no rows in the checked owner tables. Fixture SPY covers that instrument in the acceptance runs. The production intraday reader is available on the US history owner. PH and remote routes report scoped interval availability.
