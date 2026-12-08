# Integration plan: Experiment 048 · Fair-value gap entries on 30m, 1h and 4h charts

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `06068ce4bfb5cab6f3d84d1f70df6f80b2ba226596908b5e6ddecfeb23f6617a`.

## Experiment overview

The lesson defines a three-candle fair-value gap, distinguishes bullish, bearish, and invalidated/inverse interpretations, and proposes waiting for a retracement instead of chasing the expansion. It favors a stronger move associated with a sweep and structure break, plus alignment with trend. The caption correctly qualifies that not every gap fills; the magnet analogy is not a certainty.

A separate 30m replay tests Trader Dale’s first-candle limit with stacked gaps, a minimum width and estimated volume at the entry level.

In the bearish example the third high lies below the first low and the return is a potential sell. At 1:07–1:15 a candle closes above the bearish zone, and the retest is labeled support. A wick entering the zone differs from a close through its far edge.

## Rules and inputs

4h and 1h formation streams, 15m timing stream, with each zone first known at the close of candle 3. Confirm 4h gaps on 1h and 1h gaps on 15m using the completed bars inside candle 2. Require confirmation before either entry. Preserve prior-window zones still relevant during the evaluation window. Without subsequent 15m coverage the return is unknown.

## Confirm the formation on the lower timeframe

VasilyTrader adds a check at the time of formation. Open the same zone on the lower timeframe and inspect how price originally moved through it. The GBPUSD and EURUSD hourly examples are rejected because their 15m charts show repeated trading across the zone. The USDJPY and EURGBP 4h examples show a rapid move on the 1h chart with relatively little activity inside the zone. The guide also suggests 4h confirmation for a daily gap. Experiment 048 uses the Xau Cartel lesson's 4h and 1h formations. [TradingView guide](https://www.tradingview.com/chart/XAUUSD/f8wEZrIm-Easy-Way-to-Identify-and-Confirm-Fair-Value-Gap-FVG-Explained/) · [Author's illustrated article](https://www.vasilytrader.com/post/easy-way-to-confirm-identify-fair-value-gap-valid-invalid-fvg-explained-forex-smc)

The guide gives visual criteria. The replay uses these explicit OHLC rules for both directions:

- Check the four completed candles inside the middle formation candle: 1h candles for a 4h candidate and 15m candles for a 1h candidate. All four must be contiguous, span candle 2 exactly and be available by publication of candle 3.
- Require candle 2's real body to span at least half its high–low range. Require one lower-timeframe body moving in the gap direction to cover more than half of the zone's price width.
- Clip the four lower-timeframe high–low ranges to the zone. Reject the candidate if the portion covered by two or more ranges exceeds half the zone's width. Count each price segment once, regardless of how many ranges cover it.

These thresholds are research assumptions. OHLC measures price spans and repeated candle overlap as proxies for activity. Actual trades at individual prices require finer data. Each formation records its confirmation status and inputs. Rejected candidates and candidates with missing or late data remain visible for review. Only confirmed candidates can generate midpoint-limit or 15m rejection entries. The later 15m return is a separate entry-timing step.

## Custom implementation

The Xau Cartel replay checks completed 1h and 4h triples independently. The outer wicks must be strictly separated and the middle candle must move in the gap direction and span the zone. Each timeframe has two entry methods. Both require lower-timeframe confirmation and a liquidity sweep followed by a break of structure. One rests a limit at the midpoint. The other requires a completed 15m bar that touches the zone and closes back past the midpoint if reached, or past the near edge on a shallow touch. A confirmed rejection queues entry for the next eligible open.

Both methods use the first visit. It can span several 15m candles while price stays in the zone. Once a candle closes back outside the near edge or a subsequent candle opens back outside it, the replay retires any unused entry. Missing 15m coverage between formation and entry prevents verification of freshness. Later touches and close-through inversions still appear on the chart.

On the first return the replay freezes the long target at the highest high of candle 3 and the subsequent 15m bars available by the return bar’s open. A higher wick on the return bar cannot move the target. The short research case mirrors this rule using lows and requires assumed borrow. The replay uses the detailed candle-1 stop with a 0.1% buffer and a 20-session holding limit. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

## Required sweep and structure break for the 1h and 4h setups

The Xau Cartel replay evaluates four setups. For 1h gaps confirmed on 15m and 4h gaps confirmed on 1h, test the 50% limit and the 15m rejection separately. Gaps without a sweep and structure break remain visible as observations only.

Use the latest strict swing high and low from up to 20 consecutive formation candles before candle 1. A swing high must exceed the highs of its immediate neighbors, and a swing low must undercut their lows. Its right neighbor must be complete and available when candle 1 opens. For a bullish setup, candle 1 must wick below the swing low and close back above it. Candle 2 must close above the swing high after candle 1 has closed at or below it. For a bearish setup, candle 1 must wick above the swing high and close back below it, and candle 2 must close below the swing low after candle 1 has closed at or above it.

The 20-candle window, pivot definition, and assignment of the two events to candles 1 and 2 are replay assumptions. Formation and trade evidence record the swing prices, when the swings became known, and the sweep and break timestamps. The video illustrates trend alignment. A separate trend filter still needs a defined rule and evaluation.

## Trader Dale’s 30-minute pullback

[Fair Value Gaps: What Works and What Doesn’t](https://www.youtube.com/watch?v=qsJ6Eymf_5Q) and [Trader Dale’s transcript](https://www.trader-dale.com/how-to-trade-fair-value-gaps-step-by-step-17th-apr-26/) describe a different entry. At [2:19](https://www.youtube.com/watch?v=qsJ6Eymf_5Q&t=139s) Dale buys at candle 1’s high or sells at its low. He favors wider gaps, treats nearby gaps as one move from the first level, and looks for heavy volume there. In the [30-minute examples](https://www.youtube.com/watch?v=qsJ6Eymf_5Q&t=522s), a reaction short of the level can exhaust the opportunity.

The fifth replay, `fvg-30m-dale-limit`, tests this approach independently of the four sweep and structure-break setups. It uses these research assumptions to turn the visual examples into rules.

- Pair complete 15m bars from the session open. Three adjacent 30m candles must have strictly separated outer wicks. Candle colors, lower-timeframe displacement confirmation and swing breaks do not gate this replay.
- Group successive same-direction gaps when the new near edge extends the move and the next origin is within one previous gap width of the prior near edge. Keep the original limit. For example, bullish gaps from 100 to 104 and 105 to 108 produce one 100–108 zone with a buy limit at 100. The enlarged zone becomes usable only after its last candle is available.
- Require a total width at least as large as the mean range of the 26 consecutive 15m bars ending with the original candle 1. Split their full price range into 20 equal bins and distribute each bar’s volume uniformly over its high–low range. At a bin boundary use the bin below a buy or above a sell. Require at least 1.5 times average bin volume at the limit. This estimates a volume cluster from OHLCV. The input lacks actual volume by price.
- Track the first visit on 15m bars. Retire a level when fully tested, when price visits the zone and closes or subsequently opens back outside its near edge, or when missing bars prevent checking freshness. A turn entirely outside the zone does not count. Chart labels mark filtered gaps. The 15m overlay ends when the level retires.
- Reuse 048’s candle-1 stop buffer, pre-return target, holding limit and shared execution rules. These exits and the numerical filters are replay choices. Dale gives no numerical cutoffs for gap size, proximity or volume concentration.

## Data handling

Keep original zone bounds, the candle-3 availability time, the first return and any later invalidation. Test overlapping zones, no return, and touches before formation is complete. For a short, report borrowing eligibility. Compare a midpoint-limit fill and a rejection decision using the same bars and costs.

## Results and validation

Check strict separation (touching outer wicks produce no gap), timing after candle 3 becomes available, and a 15m return to the near edge that never reaches 50%. Keep midpoint fills, confirmed rejections and close-through invalidations distinct. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The video’s selective setup requires discretionary context. The replay models gap geometry and uses OHLC thresholds for lower-timeframe confirmation. Below candle 1 and beyond the gap give different stops. The target uses the post-displacement leg through the last 15m bar available before the first return. The return candle cannot establish the target and fill the order from the same wick.
