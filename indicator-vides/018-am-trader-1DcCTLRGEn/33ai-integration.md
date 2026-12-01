# Integration plan: Trend-and-pullback scalping with candle confirmation and a fifteen-minute context check

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `2f07825bceef1465de0d322dbbb5a5962bbe074cfbee972a095929c39c5e78f9`.

## Experiment overview

The tutorial combines swing-based trend interpretation, support/resistance role reversal, a candle signal at a pullback, and higher-timeframe agreement. It is framed through stories about Dow, Wyckoff, and Homma. Those historical attributions, purported quotations, extraordinary wealth claims, universal applicability, and numerical edge claims are not established by the chart examples. The actionable content is the observable sequence described below, not the historical authority used to promote it.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: Trend and location framework

The speaker classifies higher highs/higher lows as an uptrend, lower highs/lower lows as a downtrend, and overlapping horizontal movement as a range. The intended entries follow a retracement within a trend. A resistance break followed by a return to that area supplies a potential long location; a support break followed by a recovery toward it supplies a potential short location. Ranges are generally excluded from the basic scalping branch.

The tutorial also describes accumulation, markup, distribution, markdown, springs, and upthrusts as context. Those labels can describe a completed history, but identifying them before the outcome requires explicit rules. A low-side excursion is not known to be the final spring merely because a later rally occurred. Claims about which participant caused a candle cannot be proved from OHLC alone.

### Writeup: The four candle families discussed

A hammer-style candle has a relatively small upper-positioned body and a long lower shadow; the source uses it as a possible support rejection. A shooting-star-style candle has the opposite geometry and is used around resistance. A doji has an open and close close together and is discussed as a pause whose meaning depends on location. An engulfing pattern compares the body of the newer candle with the prior candle's body; the bullish and bearish versions are paired with support and resistance respectively.

The source supplies no wick/body ratios, doji tolerance, minimum candle size, or engulfing edge convention. Those must be implementation choices. The spoken Japanese names and historical stories are not necessary to define the geometry.

### Writeup: The final stated workflow

1. Begin on the one-minute chart and identify a clean trend, an impulse, and a retracement to a meaningful level. The introduction also mentions five-minute use, but the final worked process uses one minute.
2. Wait for the selected candle signal at that location.
3. Check whether the planned entry, invalidation, and objective offer at least 2R; otherwise the stated filter rejects the trade.
4. Inspect the fifteen-minute chart for structural/contextual agreement. If it contradicts the one-minute idea, the speaker stays out.
5. Return to the one-minute chart and execute under a declared timing rule, with invalidation beyond the relevant support or resistance.
6. The worked short uses a doji at resistance in USD/JPY; the worked long uses a bullish engulfing-style candle at support in NZD/USD. These are examples from the source, not current market instructions.

### Writeup: How to make a causal implementation

Define pivot lookback and confirmation delay, level width, break-close conditions, retracement eligibility, candle geometry, higher-timeframe alignment, maximum wait, order type, stop buffer, position size, and exit policy. Store the level and signal timestamps. A close-based confirmation can make a trade eligible after the close, but cannot establish an already-executed fill at that close without a separate executable order model. Never widen a stop or choose another historical level after seeing the outcome while claiming the original plan remained fixed.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Preserve trend-following pullback and reversal branches, the fifteen-minute context and the source’s distinct candle families. Candle classification is reusable OHLC arithmetic; the full session/confirmation hierarchy requires a stateful adapter.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

**Source interval constraint:** This writeup includes intraday/tick or hourly branches. Select any source-supported daily branch explicitly; the following constraint applies to the finer-interval branches. Daily OHLCV cannot reconstruct its internal ordering, session windows or lower-frame confirmation. The owner has local hourly loaders but the history API has no hourly route, and hourly bars cannot recover one-/five-/fifteen-minute or tick data. A faithful branch remains blocked until a suitable historical source and remote access contract exist. Any added daily-bar equity adaptation needs a separate identity and explicit changed rules; do not present it as the original experiment.

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: Failure modes and validation

One-minute patterns are vulnerable to spread and execution noise; apparent support can fail, trend classification can lag a reversal, and higher/lower frames can disagree for long periods. Candle labels do not reveal a certain next move. Test each candle branch separately against the same location rule, then assess the contribution of the fifteen-minute filter on later data. Include all losses, missed fills, costs, and changes in regime. The source's statements about a 65% edge or eliminating most poor trades are claims without a supplied statistical study. Its statement that chart analysis makes news irrelevant should not be taken as evidence that event-driven gaps or execution risk disappear.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Important ambiguities in the examples

The earlier doji explanation says to wait for the following candle to resolve uncertainty, while the final short enters at the doji's close. Those are different triggers. A reproducible version must select one and retain that choice.

The source also describes a 2R minimum while using a higher-timeframe resistance area as a long objective. If that level offers less than the required ratio at the actual fill, the trade should fail the declared filter rather than be silently relabeled 2R. A prior resistance target also does not guarantee profit if price reverses before reaching it.

The fifteen-minute context must be available before entry. Using the final outcome of a fifteen-minute candle to approve a one-minute entry that occurred earlier inside it would look ahead. An explicit completed-higher-bar policy is an added implementation choice that avoids that timing mistake.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
