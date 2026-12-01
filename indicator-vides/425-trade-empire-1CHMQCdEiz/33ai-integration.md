# Integration plan: Consolidation Range with Signals: breakout and range-fade branches

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `198d02ea08e12b98065366f61691d83fa02deb8a0a30403994c15051e1c29848`.

## Experiment overview

TradeEmpire demonstrates Consolidation Range with Signals by Zeiierman on an hourly GBPJPY example. The indicator is described as detecting weak-trend consolidation through ADX and volatility measures involving standard deviation, variance and ATR. The lesson offers two distinct execution branches: a breakout after a mature range, and a rejection/fade from a range boundary. These should not be merged into one rule that simultaneously buys a breakout and fades it.

The baseline uses Volatility mode, range period 14, multiplier 1.8 and a five-bar cooldown. SL/TP display is enabled with TP multipliers 1, 2 and 3.5 and SL multiplier 0.8. Additional narrated inputs are ADX threshold 25, smoothing 14, standard-deviation multiplier 0.8, variance 0.7 and ATR 0.9. The formula underlying the SL/TP multipliers is not explained, so they are not automatically 1 R, 2 R, 3.5 R and 0.8 R.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to use or reproduce it

1. Identify the exact Zeiierman script/revision and reproduce the stated baseline on the same type of data before evaluating alternatives. Save all actual inputs, including the selected detection mode.
2. Breakout branch: wait for a range lasting roughly 8–10 bars, seek supporting volume, require a candle to CLOSE outside it and enter at the NEXT candle’s open according to the narration. Use the plotted stop/target levels only after confirming their calculation and availability.
3. Fade branch: at the boundary, look for the stated rejection evidence—doji, wick or a volume spike without follow-through. The lesson prefers ADX below 20 here, places the stop just outside the boundary and aims toward the middle or opposite side. Define a precise pattern/trigger before testing.
4. The lesson suggests hourly/four-hour range agreement as confluence; determine what is known before the four-hour bar completes.
5. Keep alternative presets separate: forex period 20/multiplier 2.2; crypto 10/2.5 with Volatility mode only and TP 3 multiplier 5; gold 25/1.5 with both detection methods mentioned. Log each as a distinct candidate rather than tuning per outcome.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Split mature-range breakout and boundary fade. Preserve baseline period14/multiplier1.8/cooldown5, breakout close then NEXT OPEN, and fade ADX<20 as distinct rules. Resolve narrated versus panel SL/TP/crypto settings and unknown multiplier units before using plotted brackets.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Warm range14/ADX14/ATR/variance calculations plus the8–10-bar maturity and5-bar cooldown; the actual script’s recursive startup must be verified before fixing a number.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Missing rules and evidence limits

The video does not disclose full formulas, whether range boundaries freeze, repaint behavior, data warmup, the base unit behind every TP/SL multiplier, partial allocations, a volume threshold or account risk fraction. A close outside a range and next-open execution can produce gaps/slippage different from the colored drawing. The fade branch’s just-outside stop also needs a numerical buffer.

Claims of prop-firm bans or nearly guaranteed moves when timeframes agree are unsupported promotional assertions. The script’s selected chart history is not a complete net-performance sample. Test breakout and fade branches independently across persistent trends, false breaks and consolidations that never mature, including costs, same-bar target/stop ordering and canceled entries.

There are visible/narrated settings conflicts. At 325.38 s the crypto panel still shows period 10 with multiplier 2.2, while the narration says 2.5. TP2 and TP3 checkboxes are unchecked in the reviewed target panels despite the claim that all three targets are calculated/displayed. The extra 337 s frame shows TP3 value 5 with its checkbox off, and SL value 1 rather than the narrated baseline 0.8. Confirm the intended final configuration instead of silently choosing one representation.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
