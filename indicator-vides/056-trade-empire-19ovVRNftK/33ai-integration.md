# Integration plan: Rolling Z-score: three applications, explicit settings, and limits of the probability claims

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `e2a4d7c550fd400dbc55c4e39494b96819dccdf72943da50ab07c29ea6190dc5`.

## Experiment overview

The source demonstrates Rolling Z-Score Trend by QuantAlgo on a four-hour EUR/USD chart. The Pine indicator plots a smoothed standardized close and momentum columns in a separate pane. The lesson applies these readings to mean reversion, divergence, and trend strength. [QuantAlgo’s TradingView indicator](https://www.tradingview.com/script/rbeErVR5-Rolling-Z-Score-Trend-QuantAlgo/)

## Rules and inputs

The lesson opens on 4h EUR/USD. The batch runs the 50-bar, EMA 3, ±2 baseline on the selected US equity. Standalone runs also accept the major-FX, crypto, gold and SPY/QQQ presets. Use the spoken FX threshold of ±1.8. At 5:09 the recording shows 3 being entered in the threshold field while the speaker discusses smoothing.

## Custom implementation

Three independent books trade on completed 4h readings. A reversion entry qualifies when Z lies strictly between the selected extreme and the adverse boundary and momentum opposes the extension. The first qualifying close triggers the signal. On the long example, the rounded table values imply the previous close already qualified. The replay sets that boundary to `max(2.5, extreme + 0.5)` in absolute Z units and exits the full position on reaching or passing zero or the adverse boundary. Trend requires three consecutive scores above +1 with positive momentum and exits at or below +1. Fills use subsequent eligible opens, the configured execution costs and a 20-session cap. The pane plots 3× momentum. The table and decisions use the unscaled first difference. [Python implementation](../../core/independent_experiments/exp_056_rolling_z.py)

## Data handling

Retain the zero fallback during warm-up and evaluate trades only once the lookback is populated. Warm each timeframe separately. An hourly alignment observation references the most recent completed 4h score available at its decision time. Preserve that exact 4h bar for chart inspection even when it precedes the sample. Divergence observations compare corresponding price and Z anchors and record optional weaker momentum. Automatically detected pivots wait for the right-hand bar to close.

## Results and validation

Compare a populated flat window (raw Z = 0) with a single spike after a flat history. A first change in smoothed Z of +3.5 gives a table momentum of +3.5 and a column of +10.5. Check the pictured Z/momentum pairs (+2.07/+0.03, +2.06/−0.06, −2.14/+0.09) and the same-sign 4h/1h pair (+1.35/+2.43) against the baseline. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The highlighted +1.35/+2.43 pair shows matching sign only at the ±2 baseline. The video supplies neither an empirical reversal probability nor a pivot algorithm or trend exit.
