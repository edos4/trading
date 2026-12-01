# Integration plan: Anchored VWAP as a positioning filter

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `a0922cd1ad749e5d8c6c408d5eac975962207471728e722691d774a6df712f93`.

## Experiment overview

An anchored volume-weighted average price measures the average traded price, weighted by volume, starting at a deliberately chosen event. The lesson uses it to interpret positioning after a catalyst. Price above the average suggests that a representative buyer since the anchor has a favorable mark; price below suggests the opposite. This is an approximation to aggregate positioning, not a record of every participant's entry or proof that particular traders still hold inventory.

The presenter emphasizes choosing a trading direction with this information. Merely crossing the line is not presented as a complete entry system. Her event examples include company results, important announcements, central-bank decisions, and a pronounced selling climax. She also wants participation to support the interpretation and discusses resetting the anchor after an event that substantially changes positioning.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to reproduce the analysis

1. Open a chart with reliable price and traded-volume data. Identify an event that was already observable when the analysis would have been made.
2. Place the anchored VWAP drawing or indicator at that event's bar. Record the exact timestamp, timeframe, session selection, and price source so another person can reproduce it.
3. Observe how subsequent bars behave relative to the average. Record sustained holding above it, holding below it, and repeated crossings separately.
4. Compare participation around the event with the instrument's usual activity. The video asks for stronger participation but supplies no numerical relative-volume threshold.
5. Use the positioning interpretation to filter a separately defined setup. Choose that setup's entry confirmation, invalidation, and exit before trading; the clip does not specify them.
6. Re-anchor only after a new qualifying event. Keep the earlier anchor in the research record so a later favorable chart cannot silently replace the original decision.

### Writeup: Calculation and interpretation

An explicit implementation can calculate `AVWAP[t] = sum(price[i] * volume[i], i=anchor..t) / sum(volume[i], i=anchor..t)`. For bar data, typical price `(high + low + close) / 3` is one possible convention; the presenter does not specify a source, so this choice must be labeled as an implementation assumption. Trade-level and bar-level calculations can differ. The average is undefined before any qualifying volume exists.

Illustrative arithmetic: 100 units at 20 and 300 at 22 produce an average of 21.50. A later mark of 22 is above that average, but this alone does not establish whether buying at 22 offers an attractive outcome.

### Writeup: What the video leaves open

There is no fixed timeframe, objective event classifier, participation cutoff, stop distance, target, or holding period. The chart illustrations do not establish a measured success rate. A flat average crossed repeatedly can be a poor directional filter. Thin trading and missing volume can distort it; foreign-exchange tick counts and centralized exchange volume are different inputs.

### Writeup: Research and bot implementation notes

These are additional implementation suggestions. Save anchor selection at the time it becomes known, calculate from bars available then, and test the underlying setup with and without the filter on later data. Compare fixed anchor policies rather than selecting the best-looking anchor after the move. Include turnover, fees, slippage, and rejected setups. A filter can reduce trading frequency while also excluding profitable trades.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Add an event-anchored cumulative price-times-volume series, with the anchor publication/recognition time stored independently of its bar. IndicatorEngine.vwap is cumulative from the frame start; slicing the frame arbitrarily changes that anchor. Event dates and re-anchor eligibility must be supplied explicitly.

**Vwap:** [analysis/indicator_engine.py](../../analysis/indicator_engine.py) has cumulative typical-price VWAP from the supplied frame. For session or event-anchored use, add explicit reset/anchor state and verify the price/volume convention. This provides a feature, not an inferred entry/exit.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Load from the chosen observable anchor, even if before start_date; an incomplete anchor-to-start history invalidates the AVWAP rather than resetting it at the requested start.

Retain all available positive-volume bars since the valid anchor/reset, including pre-start data. Handle zero cumulative volume as undefined. A daily typical-price approximation differs from trade-level or intraday session VWAP.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

**Vwap evidence:** Log anchor/reset, cumulative volume and price distance. Test anchor changes, zero volume and missing anchor history; adding future volume must not alter earlier VWAP readings.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

The writeup does not define a complete reproducible trading contract. Treat any missing executable detail in its procedure as unresolved; a familiar name or attractive historical display does not supply the omitted formula.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
