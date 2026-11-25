# Mixed-batch verification

November 25, 2026. `registry.py` registers the six full source IDs and freezes checked native descriptors inside the existing batch manifest. `mixed_scan.py` uses a single bounded thread pool for sources in a mixed batch, and the coordinator commits in original universe and manifest order. The ordinary-only process path remains covered by its legacy determinism check.

- `.venv/bin/pytest -q core/test_independent_experiments.py` passed 26 checks for complete domain equality through the CLI, direct call and selected service run, with legacy numeric dispatch forbidden. Each saved retest works with both loaders disabled.
- A barrier placed in 048, 056 and 040 proved overlapping work on three distinct threads in the test process. The 449-folder manifest retained a blocked ordinary folder and called each custom program once for one symbol. One and six workers produced identical saved records, chart data and dataset/interval digests.
- The same tests check one custom program running concurrently across symbols, interval unavailability isolated to the affected symbol, a module failure retaining earlier evidence while siblings complete, cancellation fencing a late result, and retry idempotency.
- `.venv/bin/pytest -q core/test_independent_experiments.py core/test_experiments.py` passed 108 tests before adding the selected-source concurrency case. `.venv/bin/pytest -q web/test_experiments_api.py -k 'start_all_forms or native_ema_chart'` passed three TestClient cases, including reopening all six chart/record pairs in one batch with omitted and empty source IDs.
- `node web/test_experiments.cjs` passed the form path. The default submits one request with omitted IDs after applying a visible-list filter. The shortcut sends all six explicit IDs and shows an unavailable state when the catalog contains none.

## Dedicated worker verification

November 26, 2026. With 20 logical CPUs, a single-symbol all-folders test reached a barrier on six dedicated custom threads and nine ordinary threads in the same process. Every runnable folder saved the same results with one ordinary worker, including the custom charts. The dataset and stream digests matched. A selected custom program reused its thread across two symbols while the ordinary pool budget increased to 14. Both forms of the all-folders API request reported six custom and nine ordinary workers.
