# Experiment 048 · Fair-value gap entries on 30m, 1h and 4h charts

## What it does

Experiment 048 compares five ways to enter on a pullback to a fair-value gap. [The Xau Cartel](https://www.facebook.com/share/v/1E25NS4grY/) shows a midpoint limit and a 15m rejection. [Trader Dale](https://www.youtube.com/watch?v=qsJ6Eymf_5Q) waits for price to reach the edge set by the first candle. All five replays use 15m bars to track returns and fills.

| Formation | Entry | Required setup |
| --- | --- | --- |
| 30m | Candle 1 high for a buy or low for a sell | Minimum gap width and estimated volume concentration at the limit. Nearby gaps can form one zone. |
| 1h | 50% limit | 15m confirmation, liquidity sweep and structure break |
| 1h | 15m rejection, then next eligible open | Same as the 1h limit |
| 4h | 50% limit | 1h confirmation, liquidity sweep and structure break |
| 4h | 15m rejection, then next eligible open | Same as the 4h limit |

For a bullish gap from 100 to 104, a pullback to 102 reaches the midpoint. Dale’s limit at 100 stays unfilled. If price then closes above 104, the Dale replay retires that level, even if a later pullback reaches 100. Each replay applies its own formation and quality checks before considering an entry.

## The Xau Cartel’s 1h and 4h setups

The original 153.2-second lesson favors a strong move after a liquidity sweep and a break of structure, aligned with the trend. A gap can remain unfilled. The lesson illustrates the setups without establishing their profitability.

In the bearish example the third high lies below the first low and the return is a potential sell. At 1:07–1:15 a candle closes above the bearish zone, and the retest is labeled support. A wick entering the zone differs from a close through its far edge.

## How to identify and use the demonstrated bullish case

1. Label three consecutive completed bars. A bullish wick gap exists when the first bar's high is below the third bar's low; mark that interval. The middle bar's movement traverses the area, so this is an outer-bar overlap condition rather than proof that nothing traded there.
2. Examine whether the expansion is meaningful relative to context and whether the source's sweep/structure/trend conditions have been met. Numerical strength thresholds are not supplied.
3. At 1:40 the three labels specify 4h or 1h to find the gap and 15m for entry timing. The clip gives no requirement for simultaneous gaps on both higher timeframes.
4. Wait for the first return to a fresh gap. At 1:31 the chart defines fresh as “NOT TOUCHED YET.” At 1:46 it shows a resting limit at 50% and a separate 15m rejection candle. The pullback enters the zone before that candle wicks to the midpoint and closes back above it. The two entries can occur at different times and prices.
5. The long diagram targets the swing high made after displacement and before the return. This high is visible by entry time. Define the actual stop and execution timing before testing.

## Two corrections and an unresolved stop rule

The narration suggests that only buyers traded during the gap. Every executed trade has both a buyer and seller; candle geometry cannot establish that counterparties were absent. It can describe rapid movement without showing all orders.

The detailed entry section says to place the stop beneath the first candle, while the recap says beyond the gap. Those are not necessarily the same price: the first candle's low can lie well below the gap's lower boundary at its high. Preserve the difference as an unresolved choice instead of quietly selecting whichever produces the better result.

## Additional rules and evaluation

At 1:58–2:09 the lesson illustrates three mistakes. Taking every small gap in chop ignores displacement. An order at the far edge can miss a reversal from the midpoint. Buying after a close below a bullish gap ignores its failure and the potential for that zone to act as resistance. An inverse trade would need its own entry trigger. The earlier order-block overlay illustrates optional confluence.

The quality diagram marks a swept low followed by displacement through the last high. The zone is untouched and the move follows the trend. The example gives no minimum body or gap size, swing-selection algorithm, or trend formula. Evaluate the two entry alternatives separately, including unfilled orders and costs.

## Confirm the formation on the lower timeframe

VasilyTrader adds a check at the time of formation. Open the same zone on the lower timeframe and inspect how price originally moved through it. The GBPUSD and EURUSD hourly examples are rejected because their 15m charts show repeated trading across the zone. The USDJPY and EURGBP 4h examples show a rapid move on the 1h chart with relatively little activity inside the zone. The guide also suggests 4h confirmation for a daily gap. Experiment 048 uses the Xau Cartel lesson's 4h and 1h formations. [TradingView guide](https://www.tradingview.com/chart/XAUUSD/f8wEZrIm-Easy-Way-to-Identify-and-Confirm-Fair-Value-Gap-FVG-Explained/) · [Author's illustrated article](https://www.vasilytrader.com/post/easy-way-to-confirm-identify-fair-value-gap-valid-invalid-fvg-explained-forex-smc)

The guide gives visual criteria. The replay uses these explicit OHLC rules for both directions:

- Check the four completed candles inside the middle formation candle: 1h candles for a 4h candidate and 15m candles for a 1h candidate. All four must be contiguous, span candle 2 exactly and be available by publication of candle 3.
- Require candle 2's real body to span at least half its high–low range. Require one lower-timeframe body moving in the gap direction to cover more than half of the zone's price width.
- Clip the four lower-timeframe high–low ranges to the zone. Reject the candidate if the portion covered by two or more ranges exceeds half the zone's width. Count each price segment once, regardless of how many ranges cover it.

These thresholds are research assumptions. OHLC measures price spans and repeated candle overlap as proxies for activity. Actual trades at individual prices require finer data. Each formation records its confirmation status and inputs. Rejected candidates and candidates with missing or late data remain visible for review. Only confirmed candidates can generate midpoint-limit or 15m rejection entries. The later 15m return is a separate entry-timing step.

## How the 1h and 4h entries execute

The Xau Cartel replay checks completed 1h and 4h triples independently. The outer wicks must be strictly separated and the middle candle must move in the gap direction and span the zone. Each timeframe has two entry methods. Both require lower-timeframe confirmation and a liquidity sweep followed by a break of structure. One rests a limit at the midpoint. The other requires a completed 15m bar that touches the zone and closes back past the midpoint if reached, or past the near edge on a shallow touch. A confirmed rejection queues entry for the next eligible open.

Both methods use the first visit. It can span several 15m candles while price stays in the zone. Once a candle closes back outside the near edge or a subsequent candle opens back outside it, the replay retires any unused entry. Missing 15m coverage between formation and entry prevents verification of freshness. Later touches and close-through inversions still appear on the chart.

On the first return the replay freezes the long target at the highest high of candle 3 and the subsequent 15m bars available by the return bar’s open. A higher wick on the return bar cannot move the target. The short research case mirrors this rule using lows and requires assumed borrow. All five replays place the strategy stop 0.1% beyond candle 1 and use a 20-session holding limit. The shared execution engine caps stop distance at 3% of the entry fill when that gives a tighter stop. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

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

## Local evidence for The Xau Cartel lesson

The recording marks the outer wicks at 0:29–0:34, the midpoint at 0:49–0:56, the bearish gap flipping to support at 1:07–1:15, and the swept low, structure break and untouched zone at 1:24–1:32. Compare the two entry labels at 1:46, the circled target high at 1:52 and the recap stop at 2:20. [Formation timeframes](frames/19-0100.27s.jpg) · [Entry alternatives](frames/20-0105.55s.jpg) · [Stop and target](frames/21-0110.83s.jpg)

The local review used the full recording, chronological frames, the page caption, the saved transcript and the Python implementation. The Trader Dale section links to his separate YouTube video and published transcript.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
