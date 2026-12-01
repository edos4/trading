# Rolling Z-score: three applications, explicit settings, and limits of the probability claims

Source: [Trade Empire](https://www.facebook.com/share/v/19ovVRNftK/). Downloaded duration: 369.08 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source demonstrates Rolling Z-Score Trend by QuantAlgo on a four-hour EUR/USD chart. The Pine indicator plots a smoothed standardized close and momentum columns in a separate pane. The lesson applies these readings to mean reversion, divergence, and trend strength. [QuantAlgo’s TradingView indicator](https://www.tradingview.com/script/rbeErVR5-Rolling-Z-Score-Trend-QuantAlgo/)

## Baseline and market-specific settings stated

The settings dialog around 1:35 opens with the script defaults of 20 bars and a 1.5 entry threshold. At 1:45 the lookback field reads 50 while the threshold field still reads 1.5. The narrator later uses ±2 for a reversion setup. Setting the manual threshold to 2.0 on the Default preset aligns the shaded zones with that spoken rule. The clip shows **Show Info Table** and the **Momentum Background** style enabled. The narrator describes setting EMA smoothing to 3, which the supplied script hard-codes.

The later narration suggests these manual settings. Some shots show intermediate edits, such as 60 and 3 at 5:27, so use the narrated pairs for reproducing the lesson.

| Narrated setup | Lookback bars | Entry threshold |
| --- | ---: | ---: |
| Baseline | 50 | 2.0 |
| Major FX | 60 | 1.8 |
| Crypto | 30 | 2.5 |
| Gold | 40 | 2.0 |
| SPY/QQQ | 50 | 1.6 |

The script uses the threshold symmetrically and applies EMA 3 to every setup. Its built-in Scalping (10, 1.0), Swing Trading (25, 1.8), and Trend Following (40, 2.2) presets override the manual inputs. The video supplies no performance tests for its settings.

## Indicator calculations and alerts

The script uses a simple moving average and population standard deviation of closing prices. With positive deviation, the raw score is `(close − mean) / deviation`. The raw score is zero during warm-up and on flat windows. The signal line is EMA 3 of the raw score. Momentum is the difference between consecutive smoothed scores. The pane plots **three times momentum**, and the information table reports unscaled values. The signal line, momentum columns, and table update on confirmed bars.

The local Pine copy adds the version 6 declaration. Its six native alerts cover zero-line crossings and entry into and exit from each threshold zone. For close-only alerts in TradingView, select **Once Per Bar Close** when creating the alert. The lesson’s momentum confirmation, divergence comparisons, and 1h/4h check require separate rules. [Supplied Pine script](../../core/independent_experiments/exp_056_rolling_z.pine)

## Application 1: mean reversion

Wait for the standardized reading to exceed the selected positive/negative threshold, then require momentum columns to turn against the extension: red above the positive extreme for the illustrated short, green below the negative extreme for a long. The speaker describes a stop around a 2.5-Z boundary and a first objective at zero.

A broker price stop cannot be set directly in oscillator units. A reproducible version needs either a monitored indicator-exit rule or an explicitly frozen conversion using the mean and scale known at entry. The source does not settle the sign/buffer for every branch, whether zero is a moving target, or whether an intrabar value or completed-bar value triggers an exit.

## Applications 2 and 3

For divergence, compare higher price highs with lower Z-score highs and optionally weaker green columns. For the other direction, compare lower price lows with higher Z-score lows and optionally weaker red columns. The narration around 3:54 calls the second case bearish. Its geometry is conventionally bullish divergence. The lesson leaves pivot selection, entry, and exit unspecified.

For trend context, the source uses sustained Z above +1 with positive columns as an upward-strength condition. It also proposes checking one-hour and four-hour readings for alignment. That is a separate trend-following application; simultaneously treating every positive extreme as a mandatory short would contradict it without a regime rule.

At 4:37 the two example tables read +1.35 and +2.43. Both are positive, but only +2.43 exceeds the lesson’s +2 extreme. The frame illustrates matching direction. It does not demonstrate the speaker’s stricter two-extreme condition.

## Statistical limits

The familiar two-sided probability near 5% at ±2 assumes a standard normal variable. The plotted series uses overlapping windows of financial prices and an EMA, so its tail frequency needs to be measured. A tail frequency alone gives no estimate of how often a trade reverses profitably. The video supplies no tests for its claimed 10–15-bar forecasting advantage.

## How to evaluate it

Freeze the script/version, variance convention, smoothing, signal timing, regime selection, stop conversion, size, and expiry. Compare threshold and lookback variants on training data and report only subsequent evaluation outcomes. Assess reversion and trend branches separately, include persistence beyond extremes, costs, and missing fills, and use only completed higher-frame values. A long trend can remain statistically extended and a moving mean can shift away from the proposed target.

## Custom code

The 056 Python replay uses completed 4h bars for trades and separately logs 1h/4h alignment when both completed scores exceed the selected extreme in the same direction. It plots 3× momentum and uses raw momentum in the table and entry conditions. It runs three books (long reversion, short reversion, long trend). Reversion requires fresh qualification strictly between the extreme and an adverse boundary of max(2.5, extreme + 0.5) in absolute Z units, with opposing momentum. A completed Z at or beyond zero or the adverse boundary triggers an exit. The trend book requires three successive Z readings above +1, each with positive momentum, and exits at Z ≤ +1. The 20-session cap and subsequent-open fills are replay choices. Divergence is an observation, using supplied anchors or successive strict price pivots confirmed by one bar on either side. [Python implementation](../../core/independent_experiments/exp_056_rolling_z.py)

## Local evidence and reproducibility

0:31–1:29 identifies the indicator on 4h EUR/USD. At 1:35 and 1:45 the dialog shows 20/1.5 and then 50/1.5. At 1:55–1:58 the editor shows EMA3 and the first difference. At 2:57 the table shows Z +2.06 with momentum −0.06. At 4:37 it shows +1.35 and +2.43 for the alignment illustration. At 5:27 the controls are mid-edit, and at 6:02 they read 50/1.6.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the complete saved transcript, the supplied Pine file and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
