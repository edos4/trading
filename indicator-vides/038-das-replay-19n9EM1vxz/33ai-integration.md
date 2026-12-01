# Integration plan: An AI-to-replay strategy-development workflow, with replay distinguished from forward testing

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `a4efc6322414bb4deea202c48a8ea9bab92427e38d4a37ed688b70ce044cceb0`.

## Experiment overview

The clip describes connecting an AI application to a replay-data service through MCP, requesting a strategy, editing the generated script, and testing it in replay. Its advertised speed improvement is not a performance benchmark or evidence that the resulting strategy works. The video does not include a complete installable server configuration or order-executing strategy. Around 20s it does show a Pine v6 indicator called Momentum Cross: `fast = ta.ema(close, 9)`, `slow = ta.ema(close, 20)`, buy markers on `ta.crossover(fast, slow)` and sell markers on `ta.crossunder(fast, slow)`. It plots averages and shapes; it contains no strategy orders, protective exits, or sizing.

**Proposed evaluation scope:** Use this initially as a research-process or comparison protocol. A planning workflow, preference or motivational claim is not itself an OHLCV strategy. A run can evaluate a separately specified baseline only after its signals and risk rules are frozen; no psychological or product claim should become a price signal.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: The four steps shown

1. Connect the specific DAS Replay MCP service to the AI application. The claimed data scope includes multiple asset classes and fine-grained data, but the source does not establish the endpoint, authentication, account entitlement, or exact schema.
2. Ask the application to create a momentum strategy using that connection. A reproducible prompt must additionally specify universe, timeframe, trigger, risk policy, costs, and evaluation dates; the caption's short request leaves these open.
3. Inspect the resulting Pine Script in the editor shown by the video, modify it if needed, and run it in the service's supported chart environment. The claimed editor compatibility was not tested here.
4. Replay the strategy bar by bar or event by event and inspect fills and decisions. That can reveal causal or execution mistakes that a favorable summary metric conceals.

### Writeup: A necessary terminology correction

Historical replay remains historical testing even if the user advances time manually. Forward testing uses observations that arrive after the rules are frozen, such as a subsequent paper-trading period. The clip blends those terms. A replay engine can be useful without making replay equivalent to an untouched future sample, and order-flow detail does not automatically remove selection bias.

### Writeup: How to make the workflow reproducible

Additional implementation steps: save the full prompt, generated code, code revision, data version, timezone, indicator warmup, and execution assumptions. Require the script to use information available at each simulated decision. A rule based on a completed close should become eligible only under an executable later-price convention. Keep training/tuning data separate from later evaluation and retain every tested revision rather than reporting only the best one.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Borrow versioned requests, frozen datasets and replay evidence from the existing backtest service. A historical replay remains historical research; preserve prompt/code revisions and untouched holdouts. No external replay MCP connection or deployment follows from this plan.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Determine warm-up from the longest declared indicator, reference range and formation window, plus prior-value comparisons and pivot confirmation delays. Retain pre-start zone/anchor state when required. If the source leaves these windows open, finalize them before declaring a minimum; insufficient history produces a per-symbol not-ready reason, not fabricated values.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

For the initial incomplete-specification state, report the missing dependencies and any captured configuration/signal evidence; trading metrics remain unavailable. Product slogans, floating P&L, dashboards and selected chart rectangles are not validated performance.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: What is not supplied or authorized by this clip

No server installation, third-party credential use, strategy deployment, broker connection, or trade is performed as part of this video review. The actual signal rules, stop, target, position size, and full test output are absent. The useful result is a development checklist; a conversational interface and fast code generation do not establish realistic execution or positive expectancy.

**Practical next step:** Choose a separately documented baseline strategy and measurable protocol before using daily data. Preserve this writeup as process context. Do not infer a profitable entry, psychological outcome or automated deployment permission from the lesson.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
