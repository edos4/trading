# Integration plan: Rolling Z-Score Trend: mean reversion, divergence, and trend qualification

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `1b1f2f8b67a3091718d21d9b257321a6064f66a8753e670476700d55d48fb808`.

## Experiment overview

The lesson uses Rolling Z-Score Trend [QuantAlgo] on four-hour EUR/USD. It standardizes the current close against a rolling mean and standard deviation, then uses momentum columns. Its mean-reversion, divergence, and trend-following applications are separate hypotheses and should not be mixed after an outcome is known.

## Rules and inputs

Use the 145 module, its own preset and frozen OHLCV. Align completed 4h and 1h bars by availability. The source uses 4h EUR/USD. The local chart uses the selected US instrument.

## Custom implementation

The independent 145 Python module plots **unscaled** momentum columns. The same raw first difference drives its table and decisions. Thus a +0.6 change in smoothed Z produces a +0.6 column in 145 and a +1.8 column in 056. Each module evaluates reversion and trend on completed 4h bars. In 145, a fresh reversion enters strictly between the selected extreme and max(2.5, extreme + 0.5) in absolute Z units when momentum turns against the extension. Zero or the adverse boundary on a completed bar triggers the exit. The long trend book requires three successive Z readings above +1 with positive momentum on all three and exits at Z ≤ +1. The 20-session cap is a replay choice. Divergence (supplied anchors or one-neighbor confirmed price pivots) and same-direction 1h/4h extremes are diagnostics. [Python implementation](../../core/independent_experiments/exp_145_z_trend.py)

## Data handling

Evaluate each timeframe on its own completed bars. Keep pivot origin and confirmation times separate and do not backdate signals to an earlier chart annotation. Compare the raw table values with the histogram for this module independently of 056.

## Results and validation

The 145 fixture checks positive Z with negative change and unscaled columns. Compare values at a single timestamp. Confirm a pivot only when its right neighbor has closed and compare an hourly score with the latest available 4h score. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The source fixes the oscillator calculations but leaves fills, pivot identification, persistence and trend exits open. The histogram height is implementation-specific. The +1.35/+2.43 example does not qualify under the spoken two-extreme filter.
