# Integration plan: Four-hour structure and imbalance with a 75% retracement limit

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `636553e3e20b7eeb5857abd8a0cae9f922d473fd230e756da37baf204b2bccfe`.

## Experiment overview

Simple Markets describes a swing method using the four-hour trend, a clear bullish structure break, remaining imbalance, and a deep Fibonacci retracement. The displayed template is entry 75, stop 100, target zero, with orientation chosen so the long stop is at the swing low and target at the swing high.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to use or reproduce it

1. Establish the H4 trend.
2. Require a clear break of structure in that direction.
3. Identify the imbalance left by the impulse.
4. Wait for retracement rather than chasing the expansion.
5. Anchor the Fibonacci to the impulse extremes, checking the actual prices: in the bullish template 100% is the low/invalidation and 0% the high/objective.
6. The proposed limit is the 75% retracement, with stop at the low and objective at the high. Ignoring costs and buffers, reward is 75% of the range against 25% risk, or 3R.
7. The caption suggests infrequent review rather than managing every five-minute fluctuation.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

For the bullish limit template, compute the 75% retracement from frozen impulse endpoints, with stop at the low and target at the high: nominal 3R before buffers/costs. Check actual prices to avoid reversed Fibonacci 0/100 orientation.

**Swings:** [patterns_v2/patterns/common.py](../../patterns_v2/patterns/common.py) exposes causal ZigZag pivots with separate pivot and confirmation indices; [core/rsi_divergence.py](../../core/rsi_divergence.py) demonstrates evidence carrying pivot/confirmation dates. Reuse these timing ideas only after matching the writeup’s own swing hierarchy. Add a dedicated structural event/zone ledger where the source calls for it.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Retain the full frozen impulse and enough prior H4 bars for trend/pivot confirmation; do not create an impulse endpoint at an unconfirmed future extreme.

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

### Writeup: Missing rules and limitations

Trend/pivot confirmation, minimum imbalance, exact swing anchors, order expiry, partial fills, cost allowance, size, and weekend/overnight policy remain open. The selected winner and claimed payouts are not independently verified. A default drawing-tool orientation may reverse 0 and 100, so verify the economic levels rather than copying the drag direction blindly.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
