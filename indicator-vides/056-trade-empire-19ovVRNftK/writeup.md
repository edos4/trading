# Rolling Z-score: three applications, explicit settings, and limits of the probability claims

Source: [Trade Empire](https://www.facebook.com/share/v/19ovVRNftK/). Downloaded duration: 369.08 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source demonstrates Rolling Z-Score Trend by QuantAlgo on a four-hour EUR/USD chart. The Pine indicator plots a smoothed standardized close and momentum columns in a separate pane. The lesson applies these readings to mean reversion, divergence, and trend strength. [QuantAlgo’s TradingView indicator](https://www.tradingview.com/script/rbeErVR5-Rolling-Z-Score-Trend-QuantAlgo/)

## Baseline and market-specific settings stated

The settings dialog around 1:35 opens with the script defaults of 20 bars and a 1.5 entry threshold. At 1:45 the lookback field reads 50 while the threshold field still reads 1.5. The narrator later uses ±2 for a reversion setup. Setting the manual threshold to 2.0 on the Default preset aligns the shaded zones with that spoken rule. The clip shows **Show Info Table** and the **Momentum Background** style enabled. The narrator describes setting EMA smoothing to 3, which the supplied script hard-codes.

At 5:07 the presenter enters 60 for major FX. At 5:09 he types 3 into **Entry Threshold** while describing EMA smoothing. That field changes the shaded zones. The EMA length is fixed in the code. The narrator specifies ±1.8 for FX at 5:17–5:25. The table in that sequence shows a Z reading of +1.81, and the settings dialog still shows 60/3 at the start of the crypto segment. The FX row below follows the narration. The completed crypto, gold and SPY/QQQ edits are visible at 5:31, 5:49 and 6:02 respectively.

| Narrated setup | Lookback bars | Entry threshold |
| --- | ---: | ---: |
| Baseline | 50 | 2.0 |
| Major FX | 60 | 1.8 |
| Crypto | 30 | 2.5 |
| Gold | 40 | 2.0 |
| SPY/QQQ | 50 | 1.6 |

The script uses the threshold symmetrically and applies EMA 3 to every setup. Its built-in Scalping (10, 1.0), Swing Trading (25, 1.8), and Trend Following (40, 2.2) presets override the manual inputs. The speaker cites FX session overlaps, round-the-clock crypto trading, Asian sessions for gold and regular trading hours for SPY/QQQ as reasons for his settings. He supplies no session boundaries, time-of-day entry rules or performance tests for those claims.

## Indicator calculations and alerts

The script uses a simple moving average and population standard deviation of closing prices, including the current close. With positive deviation, the raw score is `(close − mean) / deviation`. The raw score is zero during warm-up and on flat windows. The signal line is EMA 3 of the raw score. Momentum is the difference between consecutive smoothed scores. The pane plots **three times momentum**. The table reports the unscaled score and momentum. Each Trend arrow follows the sign of its own value. Each Change is that row’s one-bar difference. The signal line, momentum columns and table update on confirmed bars. The upper and lower shaded zones fade from the configured thresholds out to +4 and −4.

The local Pine copy adds the version 6 declaration. Its six native alerts cover zero-line crossings and entry into and exit from each threshold zone. For close-only alerts in TradingView, select **Once Per Bar Close** when creating the alert. The lesson’s momentum confirmation, divergence comparisons, and 1h/4h check require separate rules. [Supplied Pine script](../../core/independent_experiments/exp_056_rolling_z.pine)

## Application 1: mean reversion

The introduction calls ±2 or beyond an extreme. The entry instruction uses strictly above +2 or below −2 and requires opposing momentum on that bar. At 2:38 the table shows Z +2.07 and momentum +0.03, so the short must wait. At 2:57 it shows +2.06 and −0.06, the illustrated short. At 3:06 it shows −2.14 and +0.09, the illustrated long. Momentum Change on that long is −0.21. The green column reflects positive momentum even while it is shrinking.

The long table also explains a timing difference. Subtracting the displayed changes gives a previous Z of approximately −2.23 and previous momentum of +0.30. That bar already met the long condition. The replay queues a fresh entry on the first qualifying close and skips a repeat signal on the highlighted bar.

The speaker places the stop at a 2.5-Z level or farther and names zero as the first profit objective. At 3:15–3:18 the long-position drawing is resized on the price chart. It supplies no repeatable conversion between a Z level and an order price, fixed reward/risk multiple, or scale-out fraction. A replay can monitor the smoothed Z directly. At smoothed Z = 0, the current close can still differ from its rolling mean.

## Applications 2 and 3

For divergence, compare higher price highs with lower Z-score highs and optionally weaker green columns. For the other direction, compare lower price lows with higher Z-score lows and optionally weaker red columns. The narration around 3:54 calls the second case bearish. Its geometry is conventionally bullish divergence. The lesson leaves pivot selection, entry, and exit unspecified.

For trend context, the speaker specifies sustained Z above +1 with **strong green columns**. He supplies neither a minimum column height nor a bar count. At 4:15 the table reads Z +1.08 and momentum −0.02. That frame shows why the score alone is insufficient. The following shot points to earlier green columns. The lesson also proposes checking one-hour and four-hour extremes in the same direction.

At 4:36 the labels identify **4h Z +1.35** and **1h Z +2.43**. Both have positive momentum (+0.60 and +0.18 respectively). Only the hourly score exceeds +2. Matching direction alone fails the spoken two-extreme check.

## Statistical limits

The familiar two-sided probability near 5% at ±2 assumes a standard normal variable. The plotted series uses overlapping windows of financial prices and an EMA, so its tail frequency needs to be measured. A tail frequency alone gives no estimate of how often a trade reverses profitably. The video supplies no tests for its claimed 10–15-bar forecasting advantage.

## How to evaluate it

Freeze the script/version, variance convention, smoothing, signal timing, regime selection, stop conversion, size, and expiry. Compare threshold and lookback variants on training data and report only subsequent evaluation outcomes. Assess reversion and trend branches separately, include persistence beyond extremes, costs, and missing fills, and use only completed higher-frame values. A long trend can remain statistically extended and a moving mean can shift away from the proposed target.

## Custom code

The /experiments batch runs the baseline on the selected US stock’s completed cash-session bars. The history loader builds full 1h and 4h intervals from 15m bars starting at the session open and omits partial intervals. A normal 6½-hour US session supplies one full 4h bar. The standalone replay accepts the four additional named market settings as explicit presets. Each timeframe warms its own indicator. [Python implementation](../../core/independent_experiments/exp_056_rolling_z.py)

The replay runs three independent trade books. Reversion requires fresh qualification strictly between the selected extreme and the adverse boundary, with opposing momentum. The adverse boundary in absolute Z units is `max(2.5, extreme + 0.5)`. A completed Z at or through zero or the adverse boundary triggers an exit for the entire position. The long trend book treats three successive readings above +1, each with positive momentum, as sustained strength. It exits at Z ≤ +1. The bar count, momentum-strength proxy, full-position exits, subsequent executable opens and 20-session cap are replay choices.

Alignment and divergence produce observations. At each completed 1h reading the replay checks the latest available completed 4h reading, including the prior session until a new 4h reading is available. Both must exceed the selected extreme in the same direction. Divergence compares Z at supplied anchors or at successive strict price pivots. Each automatic pivot requires one completed neighboring bar on either side. Weaker same-sign momentum at the anchors provides optional confirmation. Neither observation places an order.

## Local evidence and reproducibility

0:31–0:42 identifies the opening chart and indicator. At 1:35 and 1:45 the settings read 20/1.5 and 50/1.5. The formula is visible at 1:55–1:58. Compare the waiting, short and long readings at 2:38, 2:57 and 3:06. Price and Z guides appear at 3:40 and 3:56–3:58. The trend and timeframe examples are at 4:15–4:20 and 4:35–4:37. The FX threshold edit is visible at 5:09, followed by the completed crypto, gold and ETF settings at 5:31, 5:49 and 6:02.

Reviewed using: full local video/audio decode, a fresh transcription of the audio, timestamped frames from the MP4, the archived transcript, the supplied Pine indicator and the custom Python replay.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
