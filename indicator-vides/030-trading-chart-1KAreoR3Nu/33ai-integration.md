# Integration plan: 50/100 EMA crossover with a LuxAlgo SuperTrend oscillator filter

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `18d89086c4e93d46de500ba09d790ae887f2e4144d0b91889e0f45ef1466fe66`.

## Experiment overview

The presenter combines two exponential averages with a color change in the LuxAlgo SuperTrend oscillator. A short is illustrated when the averages cross downward and the oscillator agrees, with an oscillator-based exit. The stated claim of 200 tests is not accompanied by the underlying trades or a reproducible performance report. The chart screenshots include a daily crypto chart, so the title's scalping and stock-trading framing should not be treated as proof of an intraday stock test.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to configure the stated method

1. Add two EMAs and set their lengths to 50 and 100 as instructed in the narration. Use a declared price source; close is visible in the settings dialog.
2. Search for the SuperTrend Oscillator from LuxAlgo. The sampled search screen highlights SuperTrend Oscillator [LUX]. Record the actual script version and settings before testing because similarly named scripts are different tools.
3. For the illustrated short, require the 50 to cross beneath the 100 and a bearish oscillator color transition. The source does not establish whether both events must happen on exactly the same bar or within a tolerance window.
4. The machine transcript, including a second isolated-audio transcription, renders the short exit as the histogram going above 33. The sampled chart does not establish a readable numerical threshold or unambiguously identify the plotted series. Treat 33 as an unconfirmed transcription, not a validated constant for implementation; obtain a clearly audible/legible exit rule before coding it.
5. The presenter suggests reversing the logic for longs, but does not fully state the mirrored numerical exit. Do not silently assert a negative threshold as a confirmed source rule.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Use analysis.rule_catalog EMA series for 50/100 crossings. The LuxAlgo SuperTrend oscillator is not the ordinary Supertrend line in [indicators/supertrend.py](../../indicators/supertrend.py); obtain its exact formula and agreement window before composing the gate.

**Indicators:** [analysis/rule_catalog.py](../../analysis/rule_catalog.py) and [analysis/rule_engine.py](../../analysis/rule_engine.py) supply typed indicator operands/comparisons; [analysis/indicator_engine.py](../../analysis/indicator_engine.py) supplies MACD, SMA, Wilder RSI and other series. Match formulas before reuse: rsi() is rolling-mean RSI, rsi_wilder() differs, and atr() uses span EMA rather than Wilder ATR. [indicators/_math.py](../../indicators/_math.py) has Wilder ATR/EMA/DEMA building blocks. Stateful sequences or missing formulas need a dedicated adapter rather than forced Builder conditions.

**Supertrend:** [indicators/_math.py](../../indicators/_math.py) supplies Wilder ATR and Supertrend bands, while [indicators/supertrend.py](../../indicators/supertrend.py) is one concrete preset. Match ATR seeding, price source, band ratchets and flip versus persistent state. An oscillator, confluence dashboard or proprietary gate needs its own verified formula.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Warm at least100 prior observations plus the cross comparison and chosen oscillator startup; test recursive seed stability rather than assume100 is fully converged.

Use the longest selected rolling/recursive dependency plus prior-value comparisons and confirmation delay. Treat indicator NaNs as not-ready; never backfill initial values from later bars. Keep each market/interval series independent.

Warm ATR, recursive bands and prior-state comparisons. Keep startup and maximum history cap explicit; a source’s unspecified defaults cannot be filled from another writeup without an assumption.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: Failure modes and evaluation

Crossovers lag and can alternate repeatedly in a range. Requiring two signals may reduce opportunities without improving expectancy. The stated oscillator exit does not cap loss during a gap or a prolonged adverse move. Test a causal closed-bar implementation on later data, using the actual script inputs and executable entry timing, with all losses and costs included. Compare the EMA rule with and without the oscillator and avoid labeling a daily-chart illustration as evidence of one-minute scalping performance.

**Indicators evidence:** Export feature values and each condition’s pass/fail reason. Test exact numeric fixtures, cross equality, recursive seeds and constant-price/zero-variance cases. Compare individual filters before the combined stack.

**Supertrend evidence:** Compare band values and first signal availability on deterministic prefixes, including whipsaws and gate rejection. Test source-specific settings independently from existing module defaults.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Ambiguities that matter

A sampled input dialog around 10s still shows the default length 9 during editing, while the narration explicitly asks for 50 and 100. It is a transitional UI frame, not evidence that 9 is a third required average. The oscillator length, multiplier, smoothing, precise color-state definition, full exit-series mapping, stop, sizing, and signal expiry remain unspecified. A reproducible implementation needs those choices or the actual frozen indicator code.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
