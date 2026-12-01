# Integration plan: Fair-value gaps: three-bar geometry, midpoint entries, and invalidation ambiguities

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `be23d7d9abddee0705cb595e3255ed981cacc54c6f06b01bc6126c0a1e55c92f`.

## Experiment overview

The lesson defines a three-candle fair-value gap, distinguishes bullish, bearish, and invalidated/inverse interpretations, and proposes waiting for a retracement instead of chasing the expansion. It favors a stronger move associated with a sweep and structure break, plus alignment with trend. The caption correctly qualifies that not every gap fills; the magnet analogy is not a certainty.

In the bearish example the third high lies below the first low and the return is a potential sell. At 1:07–1:15 a candle closes above the bearish zone, and the retest is labeled support. A wick entering the zone differs from a close through its far edge.

## Rules and inputs

4h and 1h formation streams, 15m timing stream, with each zone first known at the close of candle 3. Preserve prior-window zones still relevant during the evaluation window. Without subsequent 15m coverage the return is unknown.

## Custom implementation

The 048 module forms zones independently on completed 4h and 1h bars. It requires strict outer-wick separation and a middle candle moving in the gap direction whose range spans the zone. It runs a midpoint-limit book and a 15m rejection book for each formation interval. A later rejection bar must overlap the zone and close back beyond the midpoint if reached, or beyond the near edge after a shallow touch. The replay places the stop 0.1% beyond candle 1’s extreme and freezes its target at the extreme of up to 20 formation bars ending at candle 3. This target can differ from the post-displacement high illustrated in the video. The replay caps holding at 20 sessions and records inverse zones as chart context. Its trade counts include geometric setups without the video’s discretionary sweep, structure, freshness or trend screening. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

## Data handling

Keep original zone bounds, the candle-3 availability time, the first return and any later invalidation. Test overlapping zones, no return, and touches before formation is complete. For a short, report borrowing eligibility. Compare a midpoint-limit fill and a rejection decision using the same bars and costs.

## Results and validation

Check strict separation (touching outer wicks produce no gap), timing after candle 3 becomes available, and a 15m return to the near edge that never reaches 50%. Keep midpoint fills, confirmed rejections and close-through invalidations distinct. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The video’s selective setup requires discretionary context. The replay models gap geometry. Below candle 1 and beyond the gap give different stops. A formation-time target also need not equal the swing high established by the time of the retest.
