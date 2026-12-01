# Integration plan: Four structure-reading lessons: trend, valid pullback, swing legs, and an HTF-aligned shift

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `dd009ea357ee5cb2987a337bc67f151df3aab6596483e48f1c6ac50a62ccd821`.

## Experiment overview

Smart Risk develops a hierarchy for distinguishing an ongoing impulse from a real pullback and for using a lower-timeframe structure shift after a higher-timeframe zone is reached. Its key distinction is that candle color alone does not create a valid pullback.

**Proposed evaluation scope:** Start with a causal annotation or filter event study of the described condition. Measure all qualifying cases and compare a separately frozen entry model with and without that condition. A descriptive label or selected reference picture is not automatically an order.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to reproduce the illustrated method

1. Establish the higher-level HH/HL or LL/LH sequence and identify the protected recent swing.
2. In a bullish impulse, track the last bullish candle’s low. A later breach of that low establishes the illustrated pullback; a small red candle contained above it may remain part of the impulse. Candle color is not the decisive test. Mirror this for a bearish leg.
3. Separate impulse, corrective, and continuation phases; do not promote every small internal pivot to a major swing.
4. For the short execution example, locate a fresh/unmitigated higher-timeframe supply, FVG, breaker, or mitigation area during a bullish lower-timeframe retracement within a broader bearish context.
5. Require a close below the most recent relevant lower-timeframe pullback low. A wick alone is not the stated MSS confirmation.
6. The proposed sell-limit location is a bearish FVG, order block, or inverse FVG within the shift leg. The objective is nearby current-timeframe liquidity or a relevant higher-timeframe level.

### Writeup: How to study and implement the hierarchy

Replay the examples with future candles hidden. At each bar record the currently protected major swing, the last impulse candle reference, and any internal pullback. Delay a label until the source condition occurs; a visually obvious completed swing can be unknowable at its extreme. Then freeze which internal low is eligible for MSS and which entry area is chosen if several exist. Compare the structural filter and the entry model separately, retaining unfilled limits and failed shifts. A valid structure description supplies context, but the missing risk policy still prevents a complete executable strategy.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

**Swings:** [patterns_v2/patterns/common.py](../../patterns_v2/patterns/common.py) exposes causal ZigZag pivots with separate pivot and confirmation indices; [core/rsi_divergence.py](../../core/rsi_divergence.py) demonstrates evidence carrying pivot/confirmation dates. Reuse these timing ideas only after matching the writeup’s own swing hierarchy. Add a dedicated structural event/zone ledger where the source calls for it.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Retain prior structural levels and enough bars for right-side pivot confirmation. A level’s origin date and first-known date differ. Missing prior swings make the setup ineligible; do not pick future extrema to complete a pattern.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

**Swings evidence:** Log pivot origin and confirmation, protected-level updates and every failed or stale candidate. Change bars after a decision and assert identical prior levels/signals. Backdated chart labels must never become backdated fills.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Missing rules and interpretation limits

Pullback recognition may use a breach/wick, while the later MSS entry requires a close: these are separate tests. The source does not specify a numeric timeframe pair, a complete pivot algorithm, stop formula, size, order expiry, or tie-breaking among overlapping entry areas. Equal highs and internal sweeps need a consistent rule before automation.

**Practical next step:** Agree one causal annotation/event definition and audit it against hand-labeled examples with future bars hidden. Only then attach a separately specified entry/exit baseline and test whether the condition adds value.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
