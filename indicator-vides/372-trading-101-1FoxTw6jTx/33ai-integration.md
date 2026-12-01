# Integration plan: Volume-profile context with a bullish structure break and supply-to-support retest

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `0013289562ef6afa53383af91c3daf48b904c8ead4f5e8e0e833e6e406d40978`.

## Experiment overview

Trading 101’s How To Spot A Real Reversal Using Volume Profile poster shows a downtrend, a descending line and a left-hand profile. A high-volume area coincides with an earlier supply region. Price breaks the descending line, rallies through that area and later retests it from above before the selected rise continues. The caption emphasizes waiting beyond the first line break: the earlier supply should be reclaimed and hold as support. It attributes the volume area to institutions, an identity claim the chart itself cannot establish.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to use or reproduce it

1. Fix the profile range before the reversal and mark the high-volume area and earlier supply band.
2. Track the lower highs/lows and the bullish line/structure break.
3. Under the caption’s sequence, wait for price to reclaim the relevant high-volume supply area rather than treating the diagonal break alone as entry.
4. Observe the return from above and whether the band holds as support.
5. Define the retest confirmation, invalidation and next objective independently; the poster’s continued rally is not an order policy.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

**Volume-by-price:** Add a separately sourced volume-by-price/profile adapter only when this source actually requires it: freeze range/session, bin size, value-area algorithm and ties. [analysis/price_volume.py](../../analysis/price_volume.py) computes RVOL/OBV, not POC/VAH/VAL, footprints or resting order inventory. Daily OHLCV cannot identify exact volume traded at each price; a typical-price allocation proxy must be labeled and evaluated separately.

**Swings:** [patterns_v2/patterns/common.py](../../patterns_v2/patterns/common.py) exposes causal ZigZag pivots with separate pivot and confirmation indices; [core/rsi_divergence.py](../../core/rsi_divergence.py) demonstrates evidence carrying pivot/confirmation dates. Reuse these timing ideas only after matching the writeup’s own swing hierarchy. Add a dedicated structural event/zone ledger where the source calls for it.

**Zones and gaps:** Propose a stateful zone/gap adapter with origin, first-known, active, touched, invalidated and expired timestamps. [patterns/011_breakout_retest.py](../../patterns/011_breakout_retest.py) offers a price-break/retest reference but does not implement a universal order-block/FVG specification. Freeze the writeup’s wick/body boundaries and trigger sequence before reuse.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Require the complete frozen profile interval before start_date, or maintain developing snapshots with individual timestamps. Missing granular volume/profile inputs block the profile branch; do not synthesize them from daily high/low.

Retain prior structural levels and enough bars for right-side pivot confirmation. A level’s origin date and first-known date differ. Missing prior swings make the setup ineligible; do not pick future extrema to complete a pattern.

Retain the zone-formation/impulse history before the chosen date range. A three-candle gap becomes known only after its third candle; a block validated by later displacement becomes available only after that validation. Missing formation history makes it unavailable.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

**Volume-by-price evidence:** Show profile range/bins, POC/VAH/VAL as known, touch/reclaim/acceptance events and failures. Test a profile that changes late: earlier decisions must retain the old levels.

**Swings evidence:** Log pivot origin and confirmation, protected-level updates and every failed or stale candidate. Change bars after a decision and assert identical prior levels/signals. Backdated chart labels must never become backdated fills.

**Zones and gaps evidence:** Export original zone bounds, formation/availability, every return and invalidation. Test early touches before zone availability, overlapping zones, no-return moves and failed retests. Do not treat institutional-order narratives as OHLCV-observed facts.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Missing rules and evidence limits

A high-volume node and the unique point of control are related concepts but are not interchangeable labels. Profile range, row size, volume feed, supply boundaries, timeframe and numerical entry/stop/target are absent. High historical traded volume does not prove current resting liquidity or institutional accumulation. The title’s real-reversal wording is a retrospective description of this chosen example; the source provides no test showing that the four stages distinguish genuine from failed reversals prospectively.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
