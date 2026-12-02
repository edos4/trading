# Fair-value gaps: three-bar geometry, midpoint entries, and invalidation ambiguities

Source: [The Xau Cartel](https://www.facebook.com/share/v/1E25NS4grY/). Downloaded duration: 153.2 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The lesson defines a three-candle fair-value gap, distinguishes bullish, bearish, and invalidated/inverse interpretations, and proposes waiting for a retracement instead of chasing the expansion. It favors a stronger move associated with a sweep and structure break, plus alignment with trend. The caption correctly qualifies that not every gap fills; the magnet analogy is not a certainty.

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

## Custom code

The replay checks completed 1h and 4h triples independently. The outer wicks must be strictly separated and the middle candle must move in the gap direction and span the zone. Each timeframe has two books. One rests a limit at the midpoint. The other requires a completed 15m bar that touches the zone and closes back past the midpoint if reached, or past the near edge on a shallow touch. A confirmed rejection queues entry for the next eligible open.

Both books use the first visit. It can span several 15m candles while price stays in the zone. Once a candle closes back outside the near edge or a subsequent candle opens back outside it, the replay retires any unused entry. Missing 15m coverage between formation and entry prevents verification of freshness. Later touches and close-through inversions still appear on the chart.

On the first return the replay freezes the long target at the highest high of candle 3 and the subsequent 15m bars available by the return bar’s open. A higher wick on the return bar cannot move the target. The short research case mirrors this rule using lows and requires assumed borrow. The replay uses the detailed candle-1 stop with a 0.1% buffer and a 20-session holding limit. Displacement strength, sweep, structure break and trend remain discretionary, so the results cover a broader set of gaps than the video’s selected examples. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

## Local evidence and reproducibility

The recording marks the outer wicks at 0:29–0:34, the midpoint at 0:49–0:56, the bearish gap flipping to support at 1:07–1:15, and the swept low, structure break and untouched zone at 1:24–1:32. Compare the two entry labels at 1:46, the circled target high at 1:52 and the recap stop at 2:20. [Formation timeframes](frames/19-0100.27s.jpg) · [Entry alternatives](frames/20-0105.55s.jpg) · [Stop and target](frames/21-0110.83s.jpg)

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the complete saved transcript and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
