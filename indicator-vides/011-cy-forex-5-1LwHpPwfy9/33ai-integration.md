# Integration plan: Fair-value-gap selection and three distinct entry strategies

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `dd4dcce5982cab16554eb33e4edce924db95eb95766235fad19508bd5e65f9d4`.

## Experiment overview

This eleven-minute tutorial defines a three-bar gap, proposes five quality filters, and then describes inversion, Fibonacci-confluence, and higher/lower-timeframe confirmation variants. These are distinct strategy branches with different triggers; they should not be merged into one rule that claims whichever entry looked best afterward. The repeated profitability and high-win-rate assertions are unsupported by a complete dataset or trade ledger.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: Gap geometry and five selection filters

For a bullish example, compare the first bar's high with the third bar's low and box the interval when the former is lower. The bearish mirror compares the first bar's low with the third bar's high. A large middle candle alone is insufficient. This geometry does not prove that no trades occurred through the middle candle's range.

The proposed filters are: use a gap before its first retest; reject the original bullish interpretation after a close through its lower boundary, with the bearish mirror separately defined; prefer relatively larger gaps when several exist; prefer bullish candidates in the lower half of the selected advance and bearish candidates in the upper half of a decline; avoid a nearby opposing major reference; and favor a gap associated with a break of structure. The video calls this five filters because freshness and invalidation are discussed together.

To divide the selected move, the source visibly uses TradingView’s Gann Box drawing with price levels 0, 0.5, and 1 (the settings dialog is readable around 234s). The practical feature is the midpoint; the speech recognition renders the tool name inconsistently. The source gives no minimum gap size, near-level distance, or formal swing algorithm.

### Writeup: Baseline midpoint entry

After choosing a gap, calculate its midpoint and wait for a return there. The source places invalidation at a break of the gap. This is a location-based entry description; exact order type, buffer, and candle-close convention remain open. If a resting limit is selected, it must already exist before the touch. If a closing-bar confirmation is required, it cannot also be assumed filled retrospectively at an earlier touch.

### Writeup: Strategy 1: inversion after the original gap fails

1. Identify a gap whose original directional support/resistance interpretation has been broken.
2. Wait for a return toward that same area from the opposite side.
3. For the shown failed bullish gap, evaluate a short as the area is retested as resistance.
4. Put invalidation above the gap and use an objective twice the entry-to-stop distance.
5. The speaker treats the inversion as a one-use opportunity and discards repeatedly traversed versions. The exact definition of broken, retest confirmation, and maximum waiting time needs an independent rule.

### Writeup: Strategy 2: gap near a 61.8% retracement

1. Mark candidate gaps in a chosen advance.
2. Apply a Fibonacci retracement to that same swing and select the gap closest to the 61.8% level. The anchor direction and displayed percentage convention must be preserved; different chart tools can reverse the labels.
3. Wait for price to return to the selected gap. The bullish example requires the confirming candle to close within or above it.
4. Enter the long only under a declared executable timing convention, put invalidation beneath the gap, and set the stated objective at 2R.
5. Closest is not necessarily overlapping; the source supplies no distance tolerance or tie-break rule.

### Writeup: Strategy 3: higher-timeframe trend and lower-timeframe momentum

1. On the example four-hour chart, use a 200-period EMA to choose directional eligibility: above it favors bullish gaps and below it bearish gaps.
2. Select a fresh gap in the permitted direction and wait for a return.
3. Move to the example one-hour chart for MACD confirmation. The bearish example waits for a downward cross. The source does not fully specify MACD inputs or whether cross means the signal line or another plotted reference.
4. Use the gap's invalidation area for the stop and an objective of twice the risk.
5. The supplemental table shows these higher/lower pairs: weekly/daily, daily/four-hour, four-hour/one-hour, and one-hour/fifteen-minute. They are source examples, not proof that these combinations are optimal.

### Writeup: A reproducible research specification

Additional choices must settle indicator sources and warmup, pivot confirmation, gap size, freshness, partial touches, invalidation, nearby-level distance, entry timing, stop buffers, position size, session, and expiry. Keep separate states for fresh original gaps, failed gaps, and eligible inversion retests. Store when every higher-timeframe bar actually completed; do not use its final EMA, MACD, or structure inside earlier lower-timeframe bars. A selected swing high used for discount/premium must already be knowable when the decision is made.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Represent the baseline midpoint FVG entry, inversion after failure, 61.8% confluence and higher/lower-timeframe momentum as separate selectable variants. A third-bar gap cannot become available on the first or second candle. Keep each branch’s entry and invalidation distinct.

**Zones and gaps:** Propose a stateful zone/gap adapter with origin, first-known, active, touched, invalidated and expired timestamps. [patterns/011_breakout_retest.py](../../patterns/011_breakout_retest.py) offers a price-break/retest reference but does not implement a universal order-block/FVG specification. Freeze the writeup’s wick/body boundaries and trigger sequence before reuse.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Retain the zone-formation/impulse history before the chosen date range. A three-candle gap becomes known only after its third candle; a block validated by later displacement becomes available only after that validation. Missing formation history makes it unavailable.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: Failure modes and evaluation

A fresh or large gap can fail, price can leave without reaching its midpoint, and a momentum confirmation can arrive after favorable reward/risk has disappeared. A 2R target defines an intended payoff, not the probability of achieving it. Test each branch separately, compare each added filter against the same base rule, include losses and unfilled orders, and use later data with spread/slippage. The tutorial gives detailed hypotheses but no independently demonstrated universal success rate.

**Zones and gaps evidence:** Export original zone bounds, formation/availability, every return and invalidation. Test early touches before zone availability, overlapping zones, no-return moves and failed retests. Do not treat institutional-order narratives as OHLCV-observed facts.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

The writeup does not define a complete reproducible trading contract. Treat any missing executable detail in its procedure as unresolved; a familiar name or attractive historical display does not supply the omitted formula.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
