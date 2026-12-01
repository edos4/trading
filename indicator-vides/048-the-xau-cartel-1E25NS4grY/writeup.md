# Fair-value gaps: three-bar geometry, midpoint entries, and invalidation ambiguities

Source: [The Xau Cartel](https://www.facebook.com/share/v/1E25NS4grY/). Downloaded duration: 153.2 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The lesson defines a three-candle fair-value gap, distinguishes bullish, bearish, and invalidated/inverse interpretations, and proposes waiting for a retracement instead of chasing the expansion. It favors a stronger move associated with a sweep and structure break, plus alignment with trend. The caption correctly qualifies that not every gap fills; the magnet analogy is not a certainty.

In the bearish example the third high lies below the first low and the return is a potential sell. At 1:07–1:15 a candle closes above the bearish zone, and the retest is labeled support. A wick entering the zone differs from a close through its far edge.

## How to identify and use the demonstrated bullish case

1. Label three consecutive completed bars. A bullish wick gap exists when the first bar's high is below the third bar's low; mark that interval. The middle bar's movement traverses the area, so this is an outer-bar overlap condition rather than proof that nothing traded there.
2. Examine whether the expansion is meaningful relative to context and whether the source's sweep/structure/trend conditions have been met. Numerical strength thresholds are not supplied.
3. At 1:40 the three labels specify 4h or 1h to find the gap and 15m for entry timing. The clip gives no requirement for simultaneous gaps on both higher timeframes.
4. Wait for a return to the area. The chart labels two alternatives, a resting limit at the 50% midpoint or entry after a fifteen-minute rejection. These are alternative execution conventions, not equivalent fills.
5. The long diagram targets the swing high made after displacement and before the return. This high is visible by entry time. Define the actual stop and execution timing before testing.

## Two corrections and an unresolved stop rule

The narration suggests that only buyers traded during the gap. Every executed trade has both a buyer and seller; candle geometry cannot establish that counterparties were absent. It can describe rapid movement without showing all orders.

The detailed entry section says to place the stop beneath the first candle, while the recap says beyond the gap. Those are not necessarily the same price: the first candle's low can lie well below the gap's lower boundary at its high. Preserve the difference as an unresolved choice instead of quietly selecting whichever produces the better result.

## Additional rules and evaluation

Testing the quality filters requires definitions of displacement, sweeps, structure, freshness and trend. Testing an order also requires fill, buffer, sizing and exit policies. A close through the gap may invalidate the original direction, but an inverse trade still requires its own trigger. Price may never revisit the midpoint, fill the entire area and continue against the setup, or reach the intended target before an executable entry. Test every eligible gap using only information available after the third bar completes. Compare midpoint-limit and confirmed-rejection branches separately on later data, including unfilled orders and costs. Confluence with an order block is another condition to test, not proof that the setup must work.

The quality diagram marks a swept low followed by displacement through the last high. It calls the qualifying zone fresh and with the trend. The example supplies neither a minimum body or gap size nor a mechanical algorithm for the sweep, structure break or trend.

## Custom code

The 048 module forms zones independently on completed 4h and 1h bars. It requires strict outer-wick separation and a middle candle moving in the gap direction whose range spans the zone. It runs a midpoint-limit book and a 15m rejection book for each formation interval. A later rejection bar must overlap the zone and close back beyond the midpoint if reached, or beyond the near edge after a shallow touch. The replay places the stop 0.1% beyond candle 1’s extreme and freezes its target at the extreme of up to 20 formation bars ending at candle 3. This target can differ from the post-displacement high illustrated in the video. The replay caps holding at 20 sessions and records inverse zones as chart context. Its trade counts include geometric setups without the video’s discretionary sweep, structure, freshness or trend screening. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

## Local evidence and reproducibility

0:18–0:38 labels the three candles and outer wicks. 0:49–0:56 labels the 50% midpoint (consequent encroachment). 1:07–1:15 shows the close through bearish resistance and its retest as support. 1:24–1:34 shows the sweep, structure break and freshness. Read the [formation and timing labels](frames/19-0100.27s.jpg), [bracket](frames/21-0110.83s.jpg) and the recap at 2:20 together.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the complete saved transcript and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
