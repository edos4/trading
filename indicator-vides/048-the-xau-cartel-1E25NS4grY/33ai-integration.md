# Integration plan: Fair-value gaps: three-bar geometry, midpoint entries, and invalidation ambiguities

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `d61cfccc5178944227492fc7dcd88f9e945d4655570f24bb4b0300967813e9d0`.

## Experiment overview

The lesson defines a three-candle fair-value gap, distinguishes bullish, bearish, and invalidated/inverse interpretations, and proposes waiting for a retracement instead of chasing the expansion. It favors a stronger move associated with a sweep and structure break, plus alignment with trend. The caption correctly qualifies that not every gap fills; the magnet analogy is not a certainty.

In the bearish example the third high lies below the first low and the return is a potential sell. At 1:07–1:15 a candle closes above the bearish zone, and the retest is labeled support. A wick entering the zone differs from a close through its far edge.

## Rules and inputs

4h and 1h formation streams, 15m timing stream, with each zone first known at the close of candle 3. Preserve prior-window zones still relevant during the evaluation window. Without subsequent 15m coverage the return is unknown.

## Custom implementation

The replay checks completed 1h and 4h triples independently. The outer wicks must be strictly separated and the middle candle must move in the gap direction and span the zone. Each timeframe has two books. One rests a limit at the midpoint. The other requires a completed 15m bar that touches the zone and closes back past the midpoint if reached, or past the near edge on a shallow touch. A confirmed rejection queues entry for the next eligible open.

Both books use the first visit. It can span several 15m candles while price stays in the zone. Once a candle closes back outside the near edge or a subsequent candle opens back outside it, the replay retires any unused entry. Missing 15m coverage between formation and entry prevents verification of freshness. Later touches and close-through inversions still appear on the chart.

On the first return the replay freezes the long target at the highest high of candle 3 and the subsequent 15m bars available by the return bar’s open. A higher wick on the return bar cannot move the target. The short research case mirrors this rule using lows and requires assumed borrow. The replay uses the detailed candle-1 stop with a 0.1% buffer and a 20-session holding limit. Displacement strength, sweep, structure break and trend remain discretionary, so the results cover a broader set of gaps than the video’s selected examples. [Python implementation](../../core/independent_experiments/exp_048_fvg_retest.py)

## Data handling

Keep original zone bounds, the candle-3 availability time, the first return and any later invalidation. Test overlapping zones, no return, and touches before formation is complete. For a short, report borrowing eligibility. Compare a midpoint-limit fill and a rejection decision using the same bars and costs.

## Results and validation

Check strict separation (touching outer wicks produce no gap), timing after candle 3 becomes available, and a 15m return to the near edge that never reaches 50%. Keep midpoint fills, confirmed rejections and close-through invalidations distinct. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The video’s selective setup requires discretionary context. The replay models gap geometry. Below candle 1 and beyond the gap give different stops. The target uses the post-displacement leg through the last 15m bar available before the first return. The return candle cannot establish the target and fill the order from the same wick.
