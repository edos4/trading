# Do the runnable experiments follow their writeups?

**24 November 2026 · repository revision `02e5bce`**

Of 449 archived folders, 22 have a runnable baseline under at least one combination of market and borrow settings. **Two implement the written trading rules, one implements a discretionary setup with added rules, and 19 trade simplified indicator signals.** The clearest discrepancy is 414. Its writeup explicitly warns against buying the crossover. The baseline buys at the next eligible open after that cross, even if price never retests the averages.

All 22 local `writeup.md` files match the SHA-256 digests in the shipped catalog and its review pins. The differences arise in the trading logic. This review covers the current built-in baselines associated with `indicator-vides`. User-edited revisions, runtime URL imports, historical runs and the 427 blocked baselines fall outside that population. [Catalog and pin checks](core/experiments/catalog.py) · [Page catalog endpoint](web/experiments.py) · [Batch selection](core/experiments/service.py)

## Remediation log

- Restored source-specific limitations in the active detail for all 19 simplified strategies. Each folder describes its material rule discrepancy alongside its execution assumptions. The findings below document the audited revision.

- Added a **Runnable · implements source rules** catalog filter for reviewed built-in baselines. It applies market and borrow eligibility and excludes edited revisions with unverified fidelity. The original Runnable filter still shows all eligible experiments.

- Corrected the audited family count to 14. Five pairs share a signal and holding policy across 19 folders.

- **414** now arms on the bullish crossover and buys only after a later bullish EMA-zone retest holds. A failed retest cancels the watch. The daily hold definition and 20-session exit are labeled assumptions. The new seed is versioned separately from historical crossover trades.

- **004** — Fresh close outside the EMA34 channel in the direction of its slope. Trade the first daily close above the high EMA with a rising close EMA, or below the low EMA with a falling close EMA. This chart-context lesson supplies no orders. Volume-at-price, volatility and sector comparisons are outside this channel experiment.

- **025** — Bullish EMA9/20 pullback and recovery above rolling VWAP. Use the EMA9–20 zone, a close back above EMA9, and a 20-session volume-weighted typical price. EMA50 is displayed as context. Daily OHLCV cannot reproduce session VWAP. The long trigger and holding period are research choices.

- **353** — Bullish pullback within established EMA20/50/100 alignment. Require alignment on consecutive closes, a low in the EMA20–50 zone and a green close above EMA20. Distinct pullbacks can trigger within one trend. The zone and confirmation quantify discretionary examples. Exits and sizing are experiment assumptions.

- **385 / 433** — Confirmed wick rejection at a five-session extreme. Require a dominant wick at least twice the body at a prior five-session extreme, then a next-bar close beyond the rejection candle in the indicated direction. The lessons teach descriptive wick readings. The ratios, context window, confirmation and exits are research choices.

- **110** — Inside open and midpoint visit followed by a later box-edge rejection. Freeze the preceding daily range. Require the next open inside it and a midpoint visit, then a hammer, shooting star or engulfing rejection at the original edge on the following day with 2x prior 20-day average volume. Spreading the sequence across sessions is a daily adaptation. Daily candles cannot establish the ordering of intraday visits.

- **394** — MACD cross with directional candle, volume and rolling VWAP confirmation. On the cross bar require a same-direction body spanning at least half the range, above-average volume against the prior 20 sessions and price on the indicated side of 20-session volume-weighted typical price. The cross establishes histogram direction. Rolling daily VWAP substitutes for the unspecified intraday anchor. Thresholds and exits are assumptions.

- **400** — Bullish reversal above SMA9 following volume at a local bottom. Use a five-session low on above-prior-20-session mean volume. Confirm a bullish hammer, engulfing body or three-candle morning star on its completed close above SMA9. The daily volume condition approximates an active session. Candle geometry, exits and size are research choices.

- **110 exits** now use the confirmed rejection extreme for risk and the frozen box midpoint for the objective. Replay rejects next-open gaps outside the setup and handles stop/target collisions conservatively.

- **048** — Bullish gap midpoint retest with recent-high objective. Freeze the newest bullish outer-wick gap and trailing 20-bar high at formation. Require a later midpoint touch and close above it. Use the first candle low as the stop. Daily close confirmation selects the midpoint alternative. The other illustrated stop, intraday rejection and discretionary sweep/trend grading are outside this adaptation.

- **184** — Directional gap midpoint revisit and recovery. Track the most recent outer-wick gap, enter after a later midpoint touch and directed close, and invalidate at the far gap edge. This independently specified entry, invalidation and expiry make the retracement concept testable. Candle gaps cannot verify resting orders.

## Baselines that implement the written trading rules

| Writeup | What matches | Conditions on the comparison |
| --- | --- | --- |
| [040 · SPY breakout](indicator-vides/040-tc-trading-lab-1F78oCvdjV/writeup.md) | Long SPY on a close above the preceding 20 sessions’ highs. Exit on a close below the preceding 10 sessions’ lows or a breach of the 2.5 × ATR(14) trail. Signal fills use the next open. Sizing uses 0.5% equity risk subject to available cash, with a buy-and-hold SPY control. | This reproduces the visible SPY example. The adapter chooses Wilder ATR and trails completed closes. The writeup calls for 2016–2025 with costs. Dates and costs come from the run request, so other settings answer a different historical question. |
| [406 · Four EMA panels](indicator-vides/406-qwerty-pi-research-1HHCmscLAJ/writeup.md) | The 10/50, 8/21 and 20/50 panels buy the upward cross and sell the downward cross. The fourth buys on a 10/50 upward cross **or** a close above EMA100, and sells on a 10/50 downward cross. Each panel runs separately, long only. | The rule match covers signals. Daily closes, a common warmup across panels, fixed notional and next-open fills make the poster executable. The poster leaves execution timing and sizing open. |

[Signal implementation](core/experiments/adapters.py) · [Warmup, position sizing, fills, trail and control](core/experiments/replay.py)

## One source-shaped adaptation

[115 · Trade DNA](indicator-vides/115-trade-dna-18DEMCeztw/writeup.md) preserves the lesson’s sequence of consolidation at resistance, bearish engulfing confirmation, a short with a stop above resistance, and a target at the next support. The adapter selects confirmed weekly swings, requires two overlapping daily candles near resistance and compares the engulfing body to the prior 20-body average. It adds a 0.1% stop buffer and a minimum 1R reward-to-risk test, then seeks a next-open fill. Those choices determine which examples qualify and where they exit. The catalog identifies it as an adaptation. It is runnable only for US equities with assumed borrow. [Setup and level selection](core/experiments/trade_dna.py) · [Bracket execution](core/experiments/replay.py)

## The 19 research-trade baselines

Every row below uses fixed notional, enters at the next eligible open, and schedules an exit after 20 exchange sessions. The timed exit is an experiment assumption in all 19. Where the writeup supplies a target or an invalidation, the scheduled exit changes what the reported P&L measures. The 19 folders share 14 signal families. Linked pairs below execute the same signal and holding policy. [Family registry and signal calculations](core/experiments/adapters.py) · [Order replay and exit scheduling](core/experiments/replay.py)

| Writeup | Entry the baseline actually trades | Material difference from the writeup |
| --- | --- | --- |
| [004 · EMA34 channel](indicator-vides/004-raghee-horner-1FUnggm7Ez/writeup.md) | Go long or short when the close-based EMA34 slope turns positive or negative. | All three high/close/low EMAs are measured. The lesson uses slope and price location for context alongside participation, volatility and sector information. It supplies no slope-turn order. |
| [025 · VWAP and EMA layout](indicator-vides/025-momentum-19mHhkb8Zp/writeup.md) | Trade either direction of the EMA9/20 cross. | The writeup describes an upward bias while 9 is above 20 and looking for pullbacks. VWAP, pullback confirmation and the role of EMA50 do not gate entry. The short branch is added. |
| [048 · Gap midpoint](indicator-vides/048-the-xau-cartel-1E25NS4grY/writeup.md) and [184 · Gap retracement](indicator-vides/184-lewis-kelly-trades-1CP1uvS3Aq/writeup.md) | Trade in the gap direction as soon as a three-bar outer-wick gap forms. | 048 waits for a return to the gap and offers midpoint entry or 15-minute rejection, with a recent high as the illustrated objective and conflicting stop descriptions. The adapter records the midpoint but never waits for it. In 184, the writeup adds the numerical geometry and explicitly leaves entry and invalidation open. |
| [056 · Rolling Z-score](indicator-vides/056-trade-empire-19ovVRNftK/writeup.md) and [145 · Z-score trend](indicator-vides/145-trade-empire-1NmDLGezkV/writeup.md) | Fade a fresh smoothed Z beyond ±2, or buy a fresh move above +1 in a separate book. | The baseline uses the 50-bar score and three-period smoothing. It omits momentum-column confirmation, persistence for trend qualification, divergence and higher-timeframe context. The reversion branch drops the described Z-based stop near ±2.5 and first objective at zero. |
| [110 · Prior-day box](indicator-vides/110-luxalgo-1GkW5e6otC/writeup.md) | Buy a fresh daily close above the prior high or short a fresh close below the prior low. | The source requires an open inside the box, a midpoint visit, then a directed candle/volume setup at the edge. A daily breakout can trigger without that sequence and can point the other way from the illustrated edge rejection. |
| [120 · Trendline tutorial](indicator-vides/120-trading-chart-19zDRs1Ced/writeup.md) and [167 · Repost](indicator-vides/167-cryptology-1FQHTLNwzH/writeup.md) | Trade any stochastic 5/3/3 K/D cross. | The bounce requires a trendline touch and an oscillator crossing **out of an extreme band**. The separate breakout requires changed swing structure and a close through the trendline. Neither method’s structural stop or 2R target runs. A K/D cross in midrange can trigger either baseline. |
| [258 · Incomplete DEMA lesson](indicator-vides/258-trading-lab-1525X9Ay4NY/writeup.md) and [311 · DEMA and Supertrend](indicator-vides/311-trading-chart-1CT6fJxDGC/writeup.md) | Trade a close crossing DEMA200 in either direction. | Both preserve the DEMA period and omit Supertrend. 258 ends before the settings and orders are established. 311 refers to plotted signals and a stop at the signal location. Neither writeup specifies a price/DEMA crossing entry. |
| [353 · Three-EMA pullbacks](indicator-vides/353-nemo-fx-pro-1W8y63Jqeg/writeup.md) | Buy when EMA20 > EMA50 > EMA100 first becomes true. | The writeup illustrates pullbacks during alignment. A fresh alignment may trigger before any pullback, and later pullbacks during uninterrupted alignment produce no fresh signal. |
| [368 · Indicator rankings](indicator-vides/368-nicholas-crown-1EtWyrDVy3/writeup.md) | Trade SMA50/200 crosses and fresh prior-20-session range breaks in separate books. | The periods and tools match. The writeup presents the prior-range closing break as a possible study and asks readers to supply entries, exits and risk. The two books do not evaluate the full indicator ranking. |
| [385 · Candle anatomy](indicator-vides/385-marketsbyaj-1GJFsbzUt6/writeup.md) and [433 · Control wicks](indicator-vides/433-ghulam-fareed-trading-acedemy-1dSMm91uMf/writeup.md) | Trade the new candle direction when successive non-doji candles change color. | Both lessons describe wick rejection and context. The adapter measures wicks for evidence, but wick length, wick direction and location have no effect on orders. Even a pair of wickless candles can trigger. |
| [394 · VWAP and MACD](indicator-vides/394-anand-i-sebi-reg-ra-1ECYw5Hs61/writeup.md) | Trade MACD(12,26) crossing its EMA9 signal. | The writeup combines that cross and histogram direction with price relative to VWAP and strong directional candles with volume. The adapter can buy below VWAP or on weak volume. |
| [400 · Reversal candles above SMA9](indicator-vides/400-forex-trading-pipshere-com-1CDNuDfM4c/writeup.md) | Buy a close crossing above SMA9 or short a cross below. | The source illustrates bullish reversal candles above the average, with bottom-area volume and an active session. Those conditions are omitted, and the short entry adds a direction absent from the writeup. |
| [414 · Cross, retest and hold](indicator-vides/414-bullsmeet-19WbUd99zf/writeup.md) | Buy the bullish EMA9/21 crossover. | The writeup treats the cross as the cue to start watching. It requires a return to the EMA region and evidence that it holds. The executable rule skips both steps. |
| [431 · EMA and structure breaks](indicator-vides/431-finshala-with-priya-19dV3R5Xtc/writeup.md) | Trade EMA50/200 crosses in both directions. | The illustrated short uses bearish structure breaks, the cross as confirmation, later pullbacks for entries, and additions until an opposing structure break. The baseline enters on the cross, adds a long branch and suppresses additions while held. |

## What “runnable” means on the page

The archive count changes with the controls. US with assumed borrow exposes all 22, US with shorts excluded exposes 21, and PH exposes 20. For the remaining two-sided adapters, a folder can be ready while individual short signals are ineligible. The page shows the tested trigger and the “20-session research trade” label. The catalog also flags all 19 proxies and 115 with `source_strategy_implemented=False`. The ready filter checks availability, market and required borrow. It does not check source fidelity. [UI filter and labels](web/static/experiments.js) · [Catalog metadata](core/experiments/adapters.py)

One detail makes the differences harder to see on the page. The registry retains the original component-specific limitations for historical studies, then replaces the active limitations for all 19 proxies with the same statement about assumed entry and timed exit. For example, 414’s current detail names the trade it executes but loses the specific explanation that the source waits for a retest. [Registry update](core/experiments/adapters.py) · [Detail rendering](web/static/experiments.js)

**Verification.** Compared each ready native adapter and its replay policy against the linked local writeup. Ran 36 focused existing tests covering catalog membership, signal timing, next-open fills, SPY risk and trailing exits, research holding periods, controls and Trade DNA brackets. All 36 passed. These tests confirm execution behavior. The source-fidelity findings come from the rule comparisons above. No historical batch was submitted. [Adapter tests](core/test_experiments.py) · [Replay audit tests](core/test_experiments_audit.py) · [Trade DNA tests](core/test_trade_dna.py)
