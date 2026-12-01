# Integration plan: Rolling Z-score: three applications, explicit settings, and limits of the probability claims

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `064e00108a4d53bcea77ec74cd4aa97a43f463a010a62bfdf363e47d3c15f28e`.

## Experiment overview

The source demonstrates Rolling Z-Score Trend by QuantAlgo on a four-hour EUR/USD chart. The Pine indicator plots a smoothed standardized close and momentum columns in a separate pane. The lesson applies these readings to mean reversion, divergence, and trend strength. [QuantAlgo’s TradingView indicator](https://www.tradingview.com/script/rbeErVR5-Rolling-Z-Score-Trend-QuantAlgo/)

## Rules and inputs

Completed 4h closes for the primary readings and completed 1h closes for confluence. Keep history for each interval and apply its own lookback and EMA. The source chart is EUR/USD. The local replay uses the selected US instrument.

## Custom implementation

The 056 Python replay uses completed 4h bars for trades and separately logs 1h/4h alignment when both completed scores exceed the selected extreme in the same direction. It plots 3× momentum and uses raw momentum in the table and entry conditions. It runs three books (long reversion, short reversion, long trend). Reversion requires fresh qualification strictly between the extreme and an adverse boundary of max(2.5, extreme + 0.5) in absolute Z units, with opposing momentum. A completed Z at or beyond zero or the adverse boundary triggers an exit. The trend book requires three successive Z readings above +1, each with positive momentum, and exits at Z ≤ +1. The 20-session cap and subsequent-open fills are replay choices. Divergence is an observation, using supplied anchors or successive strict price pivots confirmed by one bar on either side. [Python implementation](../../core/independent_experiments/exp_056_rolling_z.py)

## Data handling

Retain the zero fallback during warm-up and evaluate trades only once the lookback is populated. Record unscaled Z and momentum for the decision bar, the preset, and the availability of the higher-timeframe value. Test a flat window, a turning extreme, and a later 4h close that was unavailable to an earlier 1h bar.

## Results and validation

Compare a populated flat window (raw Z = 0) with a single spike after a flat history. A first change in smoothed Z of +3.5 gives a table momentum of +3.5 and a column of +10.5. A same-sign pair such as +1.35/+2.43 fails the baseline two-extreme check. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The highlighted +1.35/+2.43 pair shows matching sign only at the ±2 baseline. The video supplies neither an empirical reversal probability nor a pivot algorithm or trend exit.
