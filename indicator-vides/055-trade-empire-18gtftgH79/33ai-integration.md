# Integration plan: RSI double rejection: trendline location, a 50-line trigger, and higher-timeframe agreement

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `7a64ae80b53f24882db3b3e4c9e8d68d95ee9aa7d1c1821169e566b1a9108048`.

## Experiment overview

The tutorial replaces an unconditional 30/70 reversal interpretation with trend-following pullbacks. It combines rejection of a price trendline, rejection in a middle RSI band, a return across RSI 50, and agreement on one-hour/four-hour RSI. The worked chart is fifteen-minute. The author calls this double rejection because price location and momentum turn together.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: Configuration

Use RSI and disable its RSI-based moving-average overlay, as the speaker does. The source says to retain other defaults but does not explicitly pin every numerical input in the narration; save the actual period, source, smoothing, and platform/script version rather than assuming defaults never change. The decision frames are fifteen-minute for the example entry, with one-hour and four-hour context.

### Writeup: Four-rule short branch

1. In an established downtrend, draw a falling line through prior lower highs and wait for price to touch it during a rally.
2. Require a bearish candle showing rejection: the source accepts a strong downward body from the line or an upper-wick rejection.
3. Require RSI to have recovered into 50–60, turned down, and returned beneath 50.
4. Require both one-hour and four-hour RSI to be below 50. They need not be crossing 50 on the same bar.
5. Invalidate above the rejection candle's high and use the author's stated fixed objective of 1.5R. His illustrations of a later 6R excursion do not change that fixed-exit result.

### Writeup: Long branch and setup invalidation

For longs, the line joins higher lows; price touches it and produces a bullish rejection. RSI pulls into 40–50, turns upward, and crosses back above 50, while both higher-frame values are above 50. The stop is beneath the rejection candle's low and the stated objective remains 1.5R.

The short setup is rejected if a candle closes above its trendline or RSI closes above 60. The long setup is rejected after a close beneath its line or RSI beneath 40. The source permits a wick through the line when the closing reaction still satisfies the setup. It does not fully specify whether these invalidation conditions also force early exits after entry or only disqualify a candidate.

### Writeup: How to make it reproducible

Additional choices must define trendline construction, pivot delay, minimum touches, line tolerance, allowable time between RSI zone visit and crossing, candle geometry, stop buffer, order type, expiry, and size. Use only higher-timeframe values already observable at the entry timestamp. A retrospective one-hour/four-hour final close cannot approve an earlier fifteen-minute order inside that unfinished bar. If confirmation is based on a completed rejection candle, use an executable later-price convention rather than retroactively filling at the already-known close.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Model RSI recovery into 50–60 then below 50 for shorts, mirrored 40–50 then above 50 for longs, with trendline rejection and completed H1/H4 agreement. The stated target is 1.5R, not the later 6R excursion. Clarify whether setup invalidation also exits existing positions.

**Indicators:** [analysis/rule_catalog.py](../../analysis/rule_catalog.py) and [analysis/rule_engine.py](../../analysis/rule_engine.py) supply typed indicator operands/comparisons; [analysis/indicator_engine.py](../../analysis/indicator_engine.py) supplies MACD, SMA, Wilder RSI and other series. Match formulas before reuse: rsi() is rolling-mean RSI, rsi_wilder() differs, and atr() uses span EMA rather than Wilder ATR. [indicators/_math.py](../../indicators/_math.py) has Wilder ATR/EMA/DEMA building blocks. Stateful sequences or missing formulas need a dedicated adapter rather than forced Builder conditions.

**Lines:** [analysis/trendlines.py](../../analysis/trendlines.py) is a useful geometry/display reference, but its fitted anchors and tolerances need evaluation on each available prefix. Use frozen anchor/confirmation records for experiment decisions; do not feed an entire finished chart’s preferred line into an earlier signal.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Warm RSI and line-anchor history on the execution series and both completed H1/H4 series independently.

Use the longest selected rolling/recursive dependency plus prior-value comparisons and confirmation delay. Treat indicator NaNs as not-ready; never backfill initial values from later bars. Keep each market/interval series independent.

Load the full permitted formation/anchor window and confirmation bars before eligibility. Store line slope/intercept, tolerance and any later replacement as a new version; daily-to-intraday conversion cannot recover missing anchors.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: Failure modes and validation

A trendline can break, RSI can remain in a new regime, and a higher-frame filter can lag the reversal. RSI 50 describes its calculation's balance, not direct proof of who owns market inventory. Test all qualifying pullbacks, include invalid and expired cases, and compare price-only, RSI-only, and combined variants on later data with costs. The selected winning shorts are examples; the clip supplies no complete net-performance report, and no signal is guaranteed.

**Indicators evidence:** Export feature values and each condition’s pass/fail reason. Test exact numeric fixtures, cross equality, recursive seeds and constant-price/zero-variance cases. Compare individual filters before the combined stack.

**Lines evidence:** Show boundary equations and decision-time prices, false breaks, no-retests and invalidations. Test a future extreme that would refit the finished chart: it must leave earlier experiment lines unchanged.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

The writeup does not define a complete reproducible trading contract. Treat any missing executable detail in its procedure as unresolved; a familiar name or attractive historical display does not supply the omitted formula.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
