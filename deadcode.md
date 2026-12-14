# Dead Code Report

Analyzed on branch `kronos-3`. Tools: `vulture` 2.16 (unused functions/classes/methods/
attributes) and `pyflakes` 4.1 (unused imports/local names). Every candidate below was
re-verified by searching the whole project (all `.py`, `.js`, `.html`, `.md`) for a
reference outside its own definition. "0 external refs" means the symbol is defined but
never used anywhere else in the repository.

> Scope excludes `.venv*`, `.git`, `__pycache__`, `graphify-out`, and one-off `runs/`.
> `core/backtest_params.py` was skipped by vulture because its `#   type:` comment
> confuses vulture's parser; it is not dead.

---

## 1. Confirmed dead (0 references outside the definition)

### Functions
| Symbol | Location | Notes |
|---|---|---|
| `trade_level_annotations` | `analysis/chart_renderer.py:1354` | Docstring claims it is used for on-click chart render, but nothing calls it. |
| `compute_volume_metrics` | `analysis/price_volume.py:86` | Volume-gate helper with no callers. |
| `ab_metrics_from_result` | `analysis/price_volume.py:183` | A/B compare helper with no callers. |
| `claim_and_release` | `core/backtest_jobs.py:216` | Context manager never imported/used. |
| `submit_and_run` | `core/backtest_service.py:222` | Unused convenience wrapper around `submit()` + `execute()`. |
| `quarantine_closed_placeholders` | `core/history_maintenance.py:464` | No callers (maintenance never runs it). |
| `clear_pending` | `core/kronos_confirm.py:397` | No callers. |
| `predict_1w_return_batch` | `core/kronos_eval.py:321` | Batch predictor path unused. |
| `run_kronos_test` | `core/kronos_eval.py:693` | CLI test harness function never invoked. |
| `default_dataset_dir` | `core/kronos_finetune.py:70` | Trivial wrapper, no callers. |
| `load_patterns` | `core/pattern_jobs.py:43` | Worker uses a different loader path; this helper is unused. |
| `active_versions` | `core/pattern_loader.py:18` | No callers. |
| `describe_condition` | `core/rule_contracts.py:188` | `describe_operand` is used; this wrapper is not. |
| `_compact_unlocked` | `core/signal_log_store.py:88` | **Log compaction is never invoked**, so the signal log grows without the intended trim. |
| `max_ts` | `data/db.py:380` | No callers. |
| `any_earnings_in` | `data/edgar_client.py:224` | No callers. |
| `load_hourly_candles` | `data/history.py:285` | No callers. |
| `fetch_history_meta` | `data/history_client.py:192` | Remote client helper unused. |
| `latest_candle` | `data/ohlcv_store.py:185` | Convenience method unused. |
| `pattern_api_configured` | `data/pattern_client.py:39` | No production references. |
| `fetch_bundle` | `data/pattern_client.py:193` | No callers. |
| `as_series` | `data/tv_client.py:418` | No callers. |
| `fetch_top_symbols` | `data/tv_client.py:425` | The non-cached variant is unused; callers use `fetch_top_symbols_with_exchanges[_cached]`. |
| `_symbol_start` | `data/update_hourly.py:147` | Unused private helper. |
| `protective_stop` | `indicators/_signal.py:65` | No callers (do not confuse with `scanner._protective_stop`, which is used). |
| `skip_pattern_module` | `patterns/base_pattern.py:35` | Discovery filters modules inline elsewhere; this helper is unused. |
| `evaluate_channel` | `patterns/_channels.py:281` | Comment says "for tests / the Explorer", but nothing (not even tests) calls it. |
| `breakout_failed` | `patterns_v2/patterns/common.py:233` | No callers — the "failed breakout drops the signal" rule is never applied. |

### Classes / protocols
| Symbol | Location | Notes |
|---|---|---|
| `EditProvider` | `ai/providers/deepseek.py:81` | `Protocol` never imported or used (tests use `FakeEditProvider`). |
| `KronosRegimeGate` | `core/kronos_regime_gate.py:42` | Class never instantiated. Its method `check_short` (`:123`) is also unused; the module's `evaluate`/`universe_trend` functions remain used. |

### Methods / attributes
| Symbol | Location | Notes |
|---|---|---|
| `submit_from_values` | `core/pattern_editor_api.py:385` | `PatternEditor` is used, but this method is never called. |
| `job_status` | `core/pattern_editor_api.py:401` | Same — unused API method. |
| `execute_job` | `core/pattern_editor_api.py:418` | Same — unused API method. |
| `any_running` | `core/paper_books.py:1229` | No callers. |
| `is_bullish_candle` | `analysis/indicator_engine.py:172` | Unused candlestick helper. |
| `is_bearish_candle` | `analysis/indicator_engine.py:175` | Unused candlestick helper. |
| `body_size` | `analysis/indicator_engine.py:178` | Unused candlestick helper. |
| `wick_upper` | `analysis/indicator_engine.py:181` | Unused candlestick helper. |
| `wick_lower` | `analysis/indicator_engine.py:184` | Unused candlestick helper. |
| `_memo` (attribute) | `analysis/indicator_engine.py:35` | `self._memo = {}` is never read or written again. |

---

## 2. Effectively dead / test-only

| Symbol | Location | Notes |
|---|---|---|
| `history_api_configured` | `data/history_client.py:32` | Referenced only by a test that patches it (`data/test_history.py:256`); no production caller. |

---

## 3. Unused imports (production code)

Removing these is safe (pyflakes-verified, no re-export intent apparent).

| File | Unused import |
|---|---|
| `core/pattern_edit_service.py:14` | `datetime.datetime`, `datetime.timezone` |
| `core/pattern_edit_service.py:24` | `core.pattern_edit_store.Conflict` |
| `core/pattern_edit_store.py:16` | `core.pattern_editor_db.MigrationRequired` |
| `core/scanner.py:37` | `pandas as pd` |
| `core/history_maintenance.py:21` | `core.kronos_weekly.exclusive_lock` |
| `core/task_store.py:15` | `core.task_db.TaskMigrationRequired` |
| `core/pattern_bootstrap_parity.py:51` | `patterns._dedup` |
| `data/tv_studies.py:23` | `utils.logger.log` |
| `data/tv_client.py:615` | `core.market.get_market`, `core.market.ohlcv_cache_key` |
| `patterns/base_pattern.py:26` | `utils.logger.log` |
| `patterns/009_flag_pattern.py:5` | `pandas as pd` |
| `web/kronos.py:14` | `core.kronos_process.KronosBusy`, `KronosError`, `KronosUnavailable` |
| `web/app.py:21` | `fastapi.responses.Response` |
| `web/experiments.py:11` | `fastapi.HTTPException` |
| `web/auth.py:13` | `secrets` |
| `web/jobs.py:13-15` | `core.market.get_market`, `core.paper_books.paper_books`, `data.tv_client.TVClient` |
| `scripts/kronos_campaign.py:28` | `os` |
| `scripts/build_barcache.py:21` | `pathlib.Path` |
| `scripts/kronos_finetune.py:70` | `torch` |
| `scripts/setup_editor_db.py:79` | `core.pattern_editor_db.DatabaseUnavailable` |
| `scripts/experiment_media.py:213` | `yt_dlp`, `faster_whisper`, `PIL`, `numpy`, `av` |

Additionally, pyflakes reports ~35 unused imports inside `test_*.py` files (not listed
individually; `core/test_experiments_audit.py` alone has 12).

---

## 4. Unused local variables / parameters (minor)

| File | Item |
|---|---|
| `patterns/_rationale.py:475` | local `rs_close` assigned but never used |
| `scripts/kronos_forecast_plot.py:153` | local `n` assigned but never used |
| `core/scanner.py:71` | `cooldown_bars` parameter unused in `describe_cooldown_rejection` |
| `patterns_v2/patterns/inv_head_shoulders.py:63` | `shoulder_pct` parameter unused in `detect` |
| `scripts/experiment_media.py:61` | `handlers`, `preferences` parameters unused in override |
| `scripts/kronos_universe_plot.py:123` | `if tag == "finetuned" or True:` — always-true condition |

---

## 5. Latent bugs surfaced during the scan (not dead code, but worth fixing)

| File:line | Issue |
|---|---|
| `utils/trade_export.py:146` | Return annotation uses `Optional[...]` but `Optional` is never imported (`from __future__ import annotations` hides it at runtime; `typing.get_type_hints()` would raise). |
| `core/test_market.py:238` | `demo()` calls `test_engine_kwargs_ph_overlay()`, which is not defined → `NameError` if `demo()` is run. |
| `core/backtester.py:431` | f-string with no placeholders (pyflakes). |
| `patterns/_rationale.py:547` | f-string with no placeholders (pyflakes). |
| `scripts/kronos_await_ready.py:56` | f-string with no placeholders (pyflakes). |

---

## 6. Verified NOT dead (false positives excluded)

These were flagged by vulture but are used through dynamic mechanisms — do **not** delete:

- **FastAPI route handlers** in `web/*.py` (`api_*`, `*_page`, `deploy_endpoint`, etc.) —
  registered via `@app.get/@app.post/@router.*` decorators.
- **Pydantic field/model validators** in `config.py`, `core/experiments/contracts.py`,
  `core/independent_experiments/contracts.py`, `core/pattern_editor_contracts.py`,
  `core/rule_contracts.py` (`_clamp_*`, `_normalize_*`, `validate_*`, `_limits`,
  `supported_combination`, `price_points`, `usable_edit`, etc.) — invoked implicitly by
  Pydantic via `@field_validator` / `@model_validator`.
- **`model_config`** assignments — consumed by Pydantic.
- **Pattern / indicator classes** — loaded by discovery:
  `patterns/_rationale.py` builders use `@_builder(...)`; `indicators/discover()`
  imports every non-underscore module and collects `BaseIndicator` subclasses; the
  `patterns/0xx_*.py` classes are auto-discovered by the scanner. This covers
  `DemaSupertrendIndicator`, `GaussianChannelIndicator`, `OttIndicator`,
  `SupertrendAiIndicator`, `UtBotDemaIndicator`, `VolGatedSupertrendIndicator`,
  `FlagPattern`, `BreakoutRetestPattern`, and the `_rationale` helpers.
- **Pytest hooks/fixtures** in `conftest.py` (`pytest_configure`,
  `pytest_collection_modifyitems`, `local_*`, `isolated_*`).
- **`indicators/__init__.__getattr__`** — lazy-import hook.
- **`scripts/experiment_video_analyzer.py:_base_cmd`** — overrides a base-class method
  (`CommandCodeLLM`), so it is used by inheritance even though nothing calls it directly.
- **CLI/standalone scripts** under `scripts/` and `check_stocks_data_latest.py` —
  runnable entry points referenced from docs/deploy, not library modules.

---

## 7. Suggested cleanup

1. Delete the confirmed-dead functions/classes/methods in section 1.
2. Fix `_compact_unlocked`: either wire it into `append_signal_log`/`reset_signal_log`
   or remove it and acknowledge the log grows unbounded.
3. Re-check `breakout_failed` in `patterns_v2/patterns/common.py` — if the failed-breakout
   rule is meant to be active, it is currently never called (functional gap, not just
   dead code).
4. Remove the unused production imports in section 3.
5. Fix the `Optional` import in `utils/trade_export.py` and the missing test function
   reference in `core/test_market.py`.
