# Integration plan: Choosing tools for trend, participation, volatility, and sector context

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `5e1721b05248ebafdeb816312d8f5e964438f2e6e88c1e7b114c3e0f4a185219`.

## Experiment overview

The presenter favors tools that describe market context. She chooses moving averages for trend, volume-at-price profiles for participation by price, volatility ranges for movement context, and sector analysis for understanding an index's drivers. She is less interested in MACD crossover signals, isolated volume spikes as directional evidence, and a put/call measure that she considers mismatched to the index being analyzed.

The most concrete configuration is a trio of 34-period exponential averages: one calculated from bar highs, one from closes, and one from lows. The remainder of the tools are discussed conceptually without reproducible numerical settings.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: How to build a research chart from the lesson

1. Add three EMAs with length 34 and sources high, close, and low. Keep the timeframe constant when comparing their shape. This creates a channel around the price series.
2. Observe channel slope and price location as trend context. The video does not give an angle threshold, crossover entry, stop, or exit rule, so do not silently introduce one as the speaker's method.
3. Add a volume profile for an explicitly chosen period. Note where trading was concentrated and where participation was sparse. A profile bins volume by price; a conventional volume histogram bins it by time. They answer different questions.
4. Add a measure of typical movement only after defining its calculation and window. The speaker endorses volatility ranges but does not specify ATR length, standard-deviation bands, or a particular proprietary formula.
5. Compare the instrument's sector or industry with the broader index. Identify which components matter to the chosen benchmark and whether leadership is concentrated or broad.
6. Use that context to evaluate a separately written trade plan. Nothing in the clip defines a standalone executable signal.

### Writeup: Why the distinctions matter

A volume spike shows unusual activity but does not by itself say whether future returns will be positive or negative. A volume profile adds location, but neither type of display proves who is buying or selling. Likewise, EMA smoothing removes detail and introduces lag; the clip's preference for those averages is not evidence that lag disappears.

For the put/call discussion, the presenter argues that a broad aggregate may not describe the most influential stocks in a concentrated benchmark. The practical question is whether the options measure covers the same instruments, period, and weighting as the hypothesis. The clip does not calculate a corrected ratio or provide a dataset. Its approximate statement about a small group dominating the S&P should be understood as commentary, not a verified current component-weight table.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Calculate the three EMA(34) lines from high, close and low separately. Test channel context, profile context, volatility and sector filters independently. A profile or sector component has extra data requirements; the moving-average channel alone is not an entry policy.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Seed all three EMA34 series using the declared initialization and enough pre-start bars to test seed stability; profile/sector histories need their own windows.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: How to evaluate it

As an additional research step, test each contextual feature separately against the same frozen base strategy. Compare later-period net results and trade counts before stacking features. Correlated indicators can duplicate the same trend information. A persuasive tool comparison needs measured outcomes rather than a count of attractive chart examples.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Implementation details left unspecified

The timeframe, EMA initialization, profile anchor and bin size, volatility formula, sector-ranking horizon, trade trigger, position sizing, stop, and target are all open. An EMA implementation can use `EMA[t] = alpha * source[t] + (1-alpha) * EMA[t-1]` with `alpha = 2/35`; declare the initialization and warmup. Profile calculations require sufficiently detailed volume information, and a daily OHLCV bar alone does not reveal the exact volume traded at each price.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
