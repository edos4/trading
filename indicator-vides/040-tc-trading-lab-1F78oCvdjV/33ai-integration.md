# Integration plan: An interview-style strategy-creation skill and hosted-strategy workflow

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `5b1acff50807ceb2a7db7f1dd37568f4ea891fff237a4514412202a11413e2da`.

## Experiment overview

The clip promotes an AlphaInsider Strategy Creator package. It describes an AI application asking questions to turn a user's trading idea into a hosted strategy, then observing or automating that strategy. This is a claimed product workflow rather than a supplied trading method. A visible prompt around 34s does supply a concrete SPY strategy example, although the clip supplies neither its completed implementation nor a full test report.

**Proposed evaluation scope:** Evaluate the particular setup or indicator sequence described here on a frozen historical universe. First produce causal features and candidate events; promote it to a trade simulation only after the unresolved entry, invalidation, exit and sizing decisions below have an explicit versioned specification. A daily-equity adaptation must be labeled when the source uses another interval or product.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: The workflow as described in the source

1. Obtain the Strategy Creator ZIP from the provider's documentation.
2. Add the package through the AI application's skill interface shown in the video. The exact account access, current menus, and installation support are not verified by this summary.
3. Start a conversation with the skill and describe the intended strategy.
4. Answer questions about the market, buy/sell conditions, and trading frequency. The caption says the process also iterates on testing.
5. The source claims the completed strategy is stored on AlphaInsider, where it can be observed and potentially connected to automation. These are product claims, not actions performed during this review.

### Writeup: How to make the interview useful

Additional implementation choices should produce a written specification containing the instrument universe, timeframe, session, indicator formulas and inputs, exact trigger, stop, target, position sizing, costs, concurrency policy, and exceptions. Ask the tool to distinguish unresolved questions from defaults it invents. Save the final specification and the exact generated code/version together. A system can be configured through conversation while still depending on hidden code and assumptions that need inspection.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

The visible SPY example is a concrete candidate: close above the prior 20-session high, next-open entry; close below the prior 10-session low or 2.5×ATR(14) trail, next-open exit; 0.5% equity risk, 100% exposure cap, long-only. Extend prior-window operands with a one-bar shift, specify ATR/trail updates and model finite equity risk. The pattern backtester’s independent fixed-notional accounting is not sufficient. Compare 2016–2025 with buy-and-hold SPY only where history covers it.

The future Experiments page would extend [web/app.py](../../web/app.py) and [web/templates/base.html](../../web/templates/base.html), using Paper’s [template](../../web/templates/paper.html) and `initPaper` in [web/static/app.js](../../web/static/app.js) for US/PH controls, status, tables and chart inspection. Add experiment selection, start/end dates, parameters, requirements, Start/Cancel and saved results. Use [web/static/backtest_runs.js](../../web/static/backtest_runs.js), [web/runs.py](../../web/runs.py) and [core/backtest_jobs.py](../../core/backtest_jobs.py) as lifecycle references: background execution, run IDs, polling/reconnect, loading/warm-up/session progress, cancellation, errors, interrupted runs and explicit retry.

Propose a versioned catalog and typed contracts in `core/experiments/`, source-specific adapters and `web/experiments.py` (new components, not existing APIs). Register this directory’s source ID/digest; requests freeze market, inclusive dates, parameters, universe/data hashes and execution policy. A proposed `/api/experiments/catalog` and `/api/experiments/runs[/{id}]` flow would validate requirements → load → warm up → replay → persist/poll results, with a run-specific cancel action. Missing specifications/data should produce explicit preflight blockers.

[core/backtest_service.py](../../core/backtest_service.py) offers frozen-input/artifact contracts but is currently coupled to pinned pattern versions; extend or wrap its lifecycle rather than assume an arbitrary-strategy plug-in API. [core/stream_backtest.py](../../core/stream_backtest.py) demonstrates a growing causal store, pending next-open fills, warm-up without orders and explicit end policy; [core/rule_backtest.py](../../core/rule_backtest.py) is a simpler rule-replay reference. Audit their detector, sizing and exit contracts before reuse. Keep experiment state separate from live Paper books and the immutable pattern registry. Paper’s DII/Kronos/Laya gates and loss/trailing/exposure policies apply only when explicitly selected as experimental assumptions. Durable run storage and history-owner routing are separate deployment concerns.

## Data handling

Load at least the prior20-session breakout window, the10-session exit window and the declared ATR14 seed before the first decision. Shift prior-range windows so the signal bar is excluded.

Use [docs/daily-bars-api.md](../../docs/daily-bars-api.md) and [data/history.py](../../data/history.py): snapshot `list_history_symbols(market=...)`, then `load_daily_bars(symbol, market=...)`. When `STOCKS_HISTORY_URL` is empty and the process owns history (`STOCKS_HISTORY_OWNER` or existing deployment/host detection), `local_history_backfill_enabled()` selects local PostgreSQL `stocks_history` through `data/db.py`. Otherwise the existing authenticated `data/history_client.py` uses the history HTTP API; `enable_ui_web_history()` supplies the remote default for a non-owner web process. Preserve that routing in workers, with existing credentials and no silent CSV/Yahoo/TradingView fallback.

Snapshot each market’s available symbols, optionally narrowed by explicit tickers; current membership/delistings and corporate-action adjustments are unverified. PH keys use `.PS` through `core.market.ph_history_symbol`. Use `core.market.get_market` for separate USD/PHP reporting, New York/Manila session calendars and PH long-only eligibility. Report unsupported short branches explicitly; do not invent a long mirror. Freeze costs and use tick/lot helpers with the historical `as_of` date where relevant.

Validate start ≤ end; filter inclusively by market-session `date`/`bar_date`, retaining `ts` identity. The facade offers exclusive `after_ts` and newest-N `limit`, with no end-date bound. Fetch enough pre-start history (or all history), then filter locally; newest-N can omit an old interval entirely and bulk’s 2,000-bar cap is not historical pagination. Pre-start bars only warm features/state. Sort/validate completed, finite OHLCV and conflicting/duplicate sessions; preserve missing sessions and zero/missing-volume status. Higher-frame context must use completed calendar periods.

`None` from `load_daily_bars` means failure; `[]` means no bars. Preserve this distinction before candle/frame conversion and report insufficient warm-up separately. Symbol enumeration currently collapses remote errors to `[]`: propose an explicit failure status before treating an empty universe as success. Bulk helpers can return partial maps after chunk failure; reconcile every requested symbol, retry missing keys and bound concurrency/cancellation. Surface auth/transport/503 errors without exposing credentials. No history ingestion or repair is part of an experiment run.

## Results and validation

### Writeup: Testing and automation boundaries

Repeatedly changing a strategy until a historical result looks satisfactory can overfit that result. Freeze the rules before evaluating later data, include all tested variants in the research record, and compare simulated with actual paper fills. A historical backtest, a live market-data display, paper trading, and real order submission are different stages. The source does not establish hosting permissions, execution controls, fees, data entitlements, or a broker integration, so no automatic-trading setup can be reconstructed from the clip alone.

Freeze interpretation, parameters and execution before testing. Expose only completed decision bars and prior data to the adapter; close-generated signals fill no earlier than the next tradable open. Limit/stop orders become eligible only after their conditions are known. Preserve pivot confirmation, external publication and higher-frame availability times. Test prefix invariance by changing/removing future bars and requiring unchanged earlier features, signals and orders. Use raw market prices for fills, keeping synthetic Heikin-Ashi/regression prices as features.

For fully specified trades, report candidate/accepted/rejected/expired/unfilled counts, trade and signal/fill timestamps, rule/level evidence, fees/slippage, net expectancy/R where defined, win rate, profit factor, realized/unrealized P&L, marked-to-market equity, exposure, turnover and drawdown by market. Compare a frozen baseline with identical dates/universe/costs; label independent-notional versus finite-capital accounting. Without entry/exit rules, report event coverage and predeclared forward-return/MAE/MFE horizons or forecast calibration, leaving trading P&L unavailable. Outcome windows never enter features and are censored at end_date with incomplete horizons reported.

Use fixtures alongside [core/test_stream_backtest.py](../../core/test_stream_backtest.py), [core/test_rule_backtest.py](../../core/test_rule_backtest.py), [core/test_backtest_service.py](../../core/test_backtest_service.py) and [web/test_paper_api.py](../../web/test_paper_api.py): source positives/near-misses, date boundaries, warm-up without orders, missing/invalid data, owner/remote parity, `.PS` and market isolation, enumeration/auth/partial-bulk failures, progress/cancel/retry and valid no-signal runs. Declare gap-through-stop and conservative same-bar stop/target ordering; daily OHLC cannot reveal intrabar order. Freeze end-date treatment (mark open positions or labeled liquidation), with last-bar orders unfilled if no later eligible bar exists. Use untouched later holdouts and retain all trials, failures and costs.

## Gaps and assumptions

### Writeup: Visible SPY strategy example and remaining gaps

The prompt shown around 34s asks for a long entry after SPY closes above the highest high of the previous 20 trading sessions, filled at the next session’s open. It asks to exit after a close below the previous 10-session low or a trailing stop of 2.5 × ATR(14), also filled next open. It specifies 0.5% equity risk per trade, a 100% exposure cap, no leverage or shorts, and a 2016–2025 backtest with transaction costs against buy-and-hold SPY. It also requests forward testing, daily scheduling, duplicate-order protection, and error recovery. These are displayed requirements, not demonstrated results.

Before integration, define ATR smoothing, the trailing-stop high-water reference and update timing, initial-stop sizing, adjusted-price policy, exit-condition priority, and opening-gap handling. In particular, the prompt’s next-open exit is not an intrabar resting protective stop. The clip supplies no completed order-routing behavior, deployment configuration, or independently demonstrated benefit over other development workflows. Downloading an unknown package, connecting accounts, or starting real trades is outside this review. The reproducible takeaway is a requirements-interview process; any use of the named product requires checking its own current documentation and implementation.

**Practical next step:** Write and approve a small explicit research specification resolving the source gaps above, then validate numeric/event fixtures and a short causal replay before a full historical run. Missing rules should block the faithful trading mode; a labeled feature/event study may be the practical first milestone.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
