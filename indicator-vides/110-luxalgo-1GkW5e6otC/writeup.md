# Prior-day box theory and an AI-generated candle-and-volume overlay

Source: [LuxAlgo](https://www.facebook.com/share/v/1GkW5e6otC/). Downloaded duration: 179.85 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The tutorial overlays yesterday’s daily range on a 15-minute CME S&P 500 E-mini futures chart. A purple box runs from yesterday’s low to its high, with a dashed midpoint. Yesterday’s completed candle and today’s developing daily candle appear side by side at the right. Triangles mark candidate reversals. The presenter applies additional session and midpoint checks to select trades.

## How to reproduce the illustrated method

1. Freeze the prior daily high and low and mark their midpoint. For the illustrated trade, today must open inside that range, visit its midpoint, then move away before an edge signal. The presenter skips the contrasting session at 2:34–2:45. The presenter applies the inside-open and midpoint checks when choosing among indicator triangles.
2. In the 1:40 editor, the signal bar’s low must reach the bottom quarter for a bullish signal, or its high the top quarter for a bearish signal. Volume must be strictly greater than twice the current-inclusive 20-bar SMA of chart volume. A signal in either direction resets a shared three-bar cooldown. At 2:01 the settings show 20, 2 and 3, with a visual offset of 20 bars and display width of 30.
3. That editor accepts opposite-colored real-body engulfing candles (equal body endpoints qualify) or a hammer/shooting star. It compares the dominant wick with twice the absolute body and the opposing wick with 0.3 times the dominant wick, both strictly. The printed `lowerWick = low - min(open, close)` is nonpositive on valid OHLC. Consequently a literal hammer cannot pass, and a star’s opposing-wick test is looser than the usual positive-length calculation. Bullish engulfing can still pass.
4. The upper-edge engulfing example offers two exits, yesterday’s midpoint or twice initial risk (2R). The bracket around 2:28 shows 9.25 points of risk and 13.50 points of reward, about 1.46R at that moment. The recording supplies no universal stop distance or position size.

## Missing rules and interpretation limits

At 2:54–2:59 the chat says the update uses engulfing only and the outer 25%. The adjacent editor still combines engulfing with hammer/star, tests the **close** against zone thresholds, and shows inputs labeled Zone Threshold % (35.0), Volume Average Length (20), Volume Multiplier (1.2) and cooldown (3). The right end of the threshold declaration is cropped. Treat this as a different revision with conflicting evidence. The worked example and its settings belong to the earlier version.

## Custom code

The local Pine file is a third reference, titled *Daily Range Reversal Strategy v4* and written in Pine v6. Its observations use outer quarters, volume strictly above one SMA20, the signed lower wick, a 0.2 opposing-wick ratio, and three-bar reversals. A bullish three-bar reversal needs the previous low below the low two bars ago and the current close above the previous high. The bearish test reverses highs and lows. This version has no signal cooldown. The Python trade books use the earlier demonstrated engulfing/2× volume rules and measure the lower wick as a positive length to implement the spoken hammer. They also require an inside open, an earlier confirmed midpoint visit, and a signal close and entry fill on the appropriate side of the midpoint. They model a stop 0.1% beyond the signal wick and run midpoint and 2R targets separately. [Supplied Pine v4 indicator](../../core/independent_experiments/exp_110_daily_range_reversal.pine) [Python implementation](../../core/independent_experiments/exp_110_prior_day_box.py)

## Local evidence and reproducibility

At 1:32 the written prompt specifies a previous daily candle. Compare the [first editor](frames/19-0100.43s.jpg), [inputs](frames/23-0121.57s.jpg), [short bracket](frames/28-0148.00s.jpg) and [closing editor and chat](frames/33-0174.43s.jpg). The editor changes after the worked trade. The recording does not establish which later revision a viewer would receive.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the complete saved transcript, the saved subtitles, the supplied Pine file and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
