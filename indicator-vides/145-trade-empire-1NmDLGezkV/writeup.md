# Rolling Z-Score Trend: mean reversion, divergence, and trend qualification

Source: [Trade Empire](https://www.facebook.com/share/v/1NmDLGezkV/). Downloaded duration: 369.058 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The lesson uses Rolling Z-Score Trend [QuantAlgo] on four-hour EUR/USD. It standardizes the current close against a rolling mean and standard deviation, then uses momentum columns. Its mean-reversion, divergence, and trend-following applications are separate hypotheses and should not be mixed after an outcome is known.

## How to use or reproduce the lesson

1. The dialog starts at lookback 20 and threshold 1.5. At 1:45 it shows 50 with threshold still 1.5 and preset Default. The narrated reversion threshold is ±2. The lesson enables the information table and shows Momentum Background checked under Style. EMA smoothing is fixed at 3 in the displayed code.
2. Mean-reversion short: Z above +2 and red/decelerating momentum columns. Long: Z below −2 and green/improving momentum. The speaker says a 2.5-Z level or higher for the stop and zero for the first objective. Exact signed buffers and how to execute a price exit are unspecified.
3. Divergence: compare price highs with Z-score peaks, and price lows with Z-score troughs, using weakening momentum columns as context. The source mistakenly calls lower price lows/higher Z lows bearish; that geometry is conventionally bullish divergence.
4. Trend qualification: sustained Z above +1 with green momentum is the bullish example. A separate confluence suggestion compares 1h and 4h extremes.
5. Convert any Z-based exit into a declared dynamic signal/price execution policy; a Z coordinate is not a fixed market stop price.

At 4:38 the two examples are directionally aligned (+1.35 and +2.43), although only the second reading exceeds +2. Likewise the +1.08 table at 4:13 shows negative momentum. The level or arrow alone does not satisfy the spoken trend rule.

## Missing rules and limitations

A rolling-price Z-score above two standard deviations does not itself prove a less-than-5% event frequency or a high reversal probability. Such probability statements require distributional assumptions and empirical calibration. The lookback mean/deviation changes each bar, so a Z-level stop can move even if price does not. No complete divergence pivot rule, trend exit, position size, or order policy is supplied.

## Formula and alternative presets

At 1:55–1:58 the Pine editor shows `ta.sma(close, lookback_period)` and `ta.stdev(close, lookback_period)`, the population-deviation form. The raw score is `(close − mean) / deviation` for positive deviation and otherwise zero. The plotted score is EMA3 of raw Z. Momentum is current smoothed Z minus the preceding smoothed Z. The table shows level, sign and one-bar change for both metrics, so positive Z can have a negative change. The supplied QuantAlgo Pine for the matching 056 lesson plots columns at 3× momentum and reports raw momentum in the table. [Supplied indicator](../../core/independent_experiments/exp_056_rolling_z.pine)

Narrated lookback/threshold pairs are 60/±1.8 for major FX, 30/±2.5 for crypto, 40/±2 for gold and 50/±1.6 for SPY/QQQ. At 5:27 the crypto-labeled edit still shows 60 and 3. These are suggested manual settings. The claimed 10–15-bar advantage and reversal frequency have no supporting trial in the recording.

## Custom code

The independent 145 Python module plots **unscaled** momentum columns. The same raw first difference drives its table and decisions. Thus a +0.6 change in smoothed Z produces a +0.6 column in 145 and a +1.8 column in 056. Each module evaluates reversion and trend on completed 4h bars. In 145, a fresh reversion enters strictly between the selected extreme and max(2.5, extreme + 0.5) in absolute Z units when momentum turns against the extension. Zero or the adverse boundary on a completed bar triggers the exit. The long trend book requires three successive Z readings above +1 with positive momentum on all three and exits at Z ≤ +1. The 20-session cap is a replay choice. Divergence (supplied anchors or one-neighbor confirmed price pivots) and same-direction 1h/4h extremes are diagnostics. [Python implementation](../../core/independent_experiments/exp_145_z_trend.py)

## Local evidence and reproducibility

This recording shows 20/1.5 in the opening settings and 50/1.5 at 1:45. Its own 1:55–1:58 editor shows SMA, standard deviation, zero fallback, EMA3 and first difference. At 4:13 the table reads Z +1.08 (change −0.02) and momentum −0.02 (change +0.15). At 4:38 the two tables read +1.35 and +2.43. The settings edits and market suggestions occupy 5:04–6:07.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the complete saved transcript and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
