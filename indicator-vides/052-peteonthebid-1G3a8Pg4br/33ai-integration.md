# Integration plan: Four volume-profile shapes as context, with the day's midpoint kept separate from the profile's center

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `75290d68c5d7065f89200c7095149069665812948d36246e8afef7655ec097a2`.

## Experiment overview

The speaker classifies a profile as D-shaped, P-shaped, b-shaped, or thin and associates those shapes with balance or directional movement. He explicitly says a profile cannot predict the next move or time an entry. A volume profile groups activity by price, so this is context analysis rather than a complete trading trigger.

**Proposed evaluation scope:** Start with a causal annotation or filter event study of the described condition. Measure all qualifying cases and compare a separately frozen entry model with and without that condition. A descriptive label or selected reference picture is not automatically an order.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to read the four shapes

1. A D-like distribution has much of its activity near the center and suggests a more balanced rotation; after a directional move it may also reflect a pause.
2. A P-like distribution concentrates activity higher in the range with a lower tail. The speaker adds a close above the day's price-range midpoint before accepting the bullish interpretation.
3. A b-like distribution concentrates activity lower with an upper tail. He adds a close beneath that midpoint before accepting the bearish interpretation.
4. A thin distribution spreads less accumulated activity across a faster price move. The speaker avoids fading that movement and notes possible rapid traversal of a low-volume area on a later return.

### Writeup: Configuration needed to reproduce a profile

The source does not give the instrument, session window, bin size, data granularity, volume measure, or an objective shape classifier. Additional research choices must specify all of those. The midpoint condition means (session high + session low)/2 under a declared session, not necessarily the point of control, VWAP, or center of a value area. These different prices must not be silently substituted for each other. Exact volume at price cannot be recovered from a daily OHLCV bar alone.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Classify D/P/b/d profile shapes only after defining volume-by-price bins and the observation window. Keep the day’s high/low midpoint separate from POC or a distribution center. A final profile is only available after that session.

**Volume-by-price:** Add a separately sourced volume-by-price/profile adapter only when this source actually requires it: freeze range/session, bin size, value-area algorithm and ties. [analysis/price_volume.py](../../analysis/price_volume.py) computes RVOL/OBV, not POC/VAH/VAL, footprints or resting order inventory. Daily OHLCV cannot identify exact volume traded at each price; a typical-price allocation proxy must be labeled and evaluated separately.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Require the complete frozen profile interval before start_date, or maintain developing snapshots with individual timestamps. Missing granular volume/profile inputs block the profile branch; do not synthesize them from daily high/low.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: How to evaluate it

Freeze a shape rule and profile settings, then test a separate entry system with and without the contextual condition on later dates. Include profiles that change classification intraday and distinguish descriptive accuracy from net trading returns. The lesson supplies no stop, target, position size, or exit rule. A trend can reverse even with a thin profile, and a balanced profile can break into a new trend; neither the never-fade preference nor a rotation expectation is guaranteed.

**Volume-by-price evidence:** Show profile range/bins, POC/VAH/VAL as known, touch/reclaim/acceptance events and failures. Test a profile that changes late: earlier decisions must retain the old levels.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Causal timing and interpretation limits

A completed day's profile and final high/low are unavailable earlier that day. A study using the final shape to justify an early-session entry would look ahead. Either use a completed prior-session profile or explicitly use a developing profile whose history is stored as it evolves. Shape does not prove participant identity, inventory, or future direction. The source's claim of one side being completely in control should be understood as a directional interpretation rather than direct order-book evidence.

**Practical next step:** Agree one causal annotation/event definition and audit it against hand-labeled examples with future bars hidden. Only then attach a separately specified entry/exit baseline and test whether the condition adds value.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
