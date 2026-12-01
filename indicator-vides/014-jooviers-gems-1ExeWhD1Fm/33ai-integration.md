# Integration plan: Beginner day-trading orientation, Part 1: planning, psychology, and chart setup

Source: [writeup.md](writeup.md). Planning only: this document proposes future integrations and does not implement a tab, strategy or engine. Source snapshot SHA-256: `df211b17fc3b70c6eb1f78b96e38fa72effd5bde4ec9e5ab9892a48869c3f7ae`.

## Experiment overview



**Proposed evaluation scope:** Use this initially as a research-process or comparison protocol. A planning workflow, preference or motivational claim is not itself an OHLCV strategy. A run can evaluate a separately specified baseline only after its signals and risk rules are frozen; no psychological or product claim should become a price signal.

## Rules and inputs

**Evidence boundary:** The source interpretation below retains the writeup’s own wording, including its qualifications, corrections and explicitly added research examples. A numbered procedure can contain a proposed operational choice; it is not automatically a rule attributed to the video. No unstated timeframe, conventional default, mirrored trade or numerical stop/target becomes source-backed through inclusion here.

### Writeup: What this particular upload contains

The video is explicitly labeled Part 1 in its final frame. It introduces intraday trading, emphasizes habits and planning, and then distinguishes a charting platform from an execution platform. It ends as the speaker begins to explain candle anatomy. Although the introduction promises a preferred strategy, backtesting instruction, and a way to use other capital, this upload does not reach those sections. A complete file can therefore still be only the first part of a longer lesson; the missing material must not be invented.

### Writeup: The eight process themes

The speaker asks learners to follow a written plan, approach trading with consistent businesslike structure, set risk parameters, avoid making exits according to imagined spending, understand sample-size variation, wait patiently for eligible setups, practice historical review, and seek constructive peer feedback. These are process themes rather than a tested signal. The suggested daily practice duration is roughly half an hour to an hour; the video does not show a complete historical-testing protocol in this part.

### Writeup: How to apply the useful planning content

1. Write the intended market, session, setup definition, risk budget, and maximum activity before practice starts. The speaker identifies these planning fields but supplies no single completed strategy specification.
2. Keep a journal recording whether each simulated decision followed those rules. Separate a compliant loss from a rule-breaking decision that happened to make money.
3. Express the planned loss numerically rather than relying only on emotional comfort. The video's examples of dollar risk are illustrative, not a recommended size for the reader.
4. Review a sufficiently broad sample and track net outcomes, losses, and adverse excursions, not win rate alone.
5. If using peers for review, compare the same documented rules and evidence. A community or paid mentorship is not necessary to reproduce the planning exercise.

### Writeup: The demonstrated platform workflow

The speaker uses TradingView to inspect and annotate charts and refers to Tradovate for execution. The speech transcript misrenders the broker name in several places; do not use those transcribed spellings as links. He demonstrates opening the chart interface, clearing unwanted studies, and finding market-data subscription settings. He warns that the displayed feed can be delayed without the appropriate entitlement. This is a description of the video's workflow, not confirmation of current product menus, pricing, access, or a recommendation to buy a subscription. Before simulation, record the actual instrument and feed latency; historical replay and a delayed live display are different modes.

### Writeup: Corrections to claims in the lesson

The speaker's claim that choosing a risk amount makes trading effectively risk-free is incorrect. A planned stop does not guarantee its execution price, and leverage can magnify losses. The [CFTC's futures-market overview](https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/FuturesMarketBasics/index.htm) and [customer advisory on speculative social-media tips](https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/CustomerAdvisory_SocialMedia_Metals.html) provide independent context for those risks.

The sample-size analogy also needs care. Under a fixed independent 80% success model, the expected number of successes in ten trials is eight, but the realized number varies. A hundred or thousand trials likewise does not guarantee exactly 80 or 800 wins. Trading outcomes can be dependent and the process can change, so a larger sample does not by itself prove a stable edge. Finally, a high win rate can lose money when average losses and costs outweigh gains; expectancy needs the outcome sizes as well as their frequency.

**Experiment input contract (proposed):** timestamped open, high, low, close and volume, market/session identity, versioned source interpretation and all declared parameters. Additional datasets and source-specific dependencies below are mandatory only for the branch that needs them. A signal-only study can proceed once its event definition is complete; trade P&L additionally requires explicit entry/fill, invalidation, exit and sizing policies.

## Proposed integration

Create a source-specific adapter for the sequence in the Rules and inputs section, preserving the order in which each illustrated reference and confirmation becomes known. Store candidate, armed, confirmed, expired and invalidated events separately. [patterns/base_pattern.py](../../patterns/base_pattern.py) supplies signal/annotation structures, while [indicators/_signal.py](../../indicators/_signal.py) demonstrates latest-bar output; neither supplies the missing source rules. A recap or undisclosed indicator stays blocked until its actual generator and execution specification are available.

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

### Writeup: What remains missing and how to continue the study

No complete chart-pattern rule, indicator setup, entry trigger, stop formula, target, sizing policy, backtest procedure, or funded-account procedure is actually taught before the upload ends. A beginner can reproduce the planning worksheet and identify chart-data timing from this part, but cannot honestly reconstruct the promised full strategy. The final candle slide introduces a candle as one period with open, high, low, and close; a full lesson on its trading use is outside this part. Any later implementation should freeze a complete strategy separately and evaluate it causally with costs and later-period data. Personal income and teaching-history claims in the introduction are not verified by this review.

**Practical next step:** Choose a separately documented baseline strategy and measurable protocol before using daily data. Preserve this writeup as process context. Do not infer a profitable entry, psychological outcome or automated deployment permission from the lesson.

**Proposed assumptions, not source facts:** the experiment catalog/API paths, adapters, daily-stock adaptation, warm-up/seed conventions where unspecified, next-open execution convention, costs/slippage, sizing, finite-account policy, same-bar ordering and end-date handling are design proposals. Keep source-established values and unresolved alternatives in separate manifest fields. Claims of institutional activity, guaranteed moves, AI confidence or advertised profitability require independent evidence; OHLCV labels alone cannot establish them.
