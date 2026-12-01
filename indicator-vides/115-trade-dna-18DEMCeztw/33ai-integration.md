# Integration plan: Candlestick anatomy, momentum, and confirmation at key levels

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `0e1880fba523195dc91d8d53596b277ac3b6aa2316c8bb0641b4c7323e053a3a`.

## Experiment overview

Trade DNA’s long class teaches candles through body size, wicks, location, and higher-timeframe context. Its most concrete execution example waits for a bearish engulfing candle at resistance, then sells with a stop above the level and an objective at the next support. Large portions repeat earlier explanations rather than adding new strategies.

**Proposed evaluation scope:** Start with a causal annotation or filter event study of the described condition. Measure all qualifying cases and compare a separately frozen entry model with and without that condition. A descriptive label or selected reference picture is not automatically an order.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to reproduce the illustrated method

1. Read OHLC correctly: on an up candle the body runs from open below to close above; on a down candle it runs from open above to close below. Upper and lower shadows extend to the high and low.
2. Compare body and wick size with neighboring candles. The source interprets expanding bodies and small wicks as stronger directional movement, shrinking bodies as slowing movement, and a long rejection wick as a possible warning.
3. Establish a relevant support/resistance zone or valid trendline before interpreting the candle. Avoid treating every random isolated shape as an entry.
4. Start with higher-timeframe context, with H4/daily mentioned as examples, then inspect a lower chart for the local reaction.
5. At the chosen level, allow breakout, rejection, or sideways movement as possible outcomes. Wait through indecision.
6. In the final short example, a substantial bearish engulfing candle confirms rejection after resistance consolidation. The source enters on that completed signal, places invalidation above resistance, and targets the next key level.

### Writeup: A reproducible additional study

Normalize body and wick sizes by recent range or volatility and freeze the threshold before testing. Choose support/resistance from information available before the approach; do not retrospectively draw levels only where price reversed. Test the source’s big-medium-small sequence separately from the final engulfing trigger. Keep trades with a nearby objective that cannot justify the planned risk as rejected candidates. A 1R, 2R, or 3R label alone does not determine expectancy; record frequency, win/loss size, costs, missed entries, and drawdown. The lesson’s risk-management advice is general and does not prescribe a personal risk fraction.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Create a source-specific adapter for the sequence in the Rules and inputs section, preserving the order in which each illustrated reference and confirmation becomes known. Store candidate, armed, confirmed, expired and invalidated events separately. [patterns/base_pattern.py](../../patterns/base_pattern.py) supplies signal/annotation structures, while [indicators/_signal.py](../../indicators/_signal.py) demonstrates latest-bar output; neither supplies the missing source rules. A recap or undisclosed indicator stays blocked until its actual generator and execution specification are available.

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

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Missing rules and interpretation limits

No body/wick threshold, support algorithm, fixed timeframe pair, exact engulfing containment rule, stop buffer, size, or expiry is established. Earlier claims that momentum always slows before a reversal, that wickless candles never pulled back, or that body size proves high volume are too strong. OHLC does not reveal the intrabar path, total traded volume, identities, or intentions. A wickless candle means open/close coincide with extremes; price may still have fluctuated between them.

### Writeup: Pattern categories and practical limits

The three categories named are engulfing patterns (bullish/bearish), star formations (morning/evening), and doji. The lesson names these families but does not fully specify every formation’s geometry or gaps. A tweezer-bottom failure on a lower chart is used to advocate higher-timeframe context, not to prove that all lower-timeframe signals are weaker. Color alone is not the wick interpretation, but it still encodes the relationship between open and close. The final insistence on waiting for confirmation is more restrictive than earlier statements that a long wick itself is confirmation; use one declared entry model rather than selecting whichever looks best afterward.

**Practical next step:** Agree one causal annotation/event definition and audit it against hand-labeled examples with future bars hidden. Only then attach a separately specified entry/exit baseline and test whether the condition adds value.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
