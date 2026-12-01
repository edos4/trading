# 20/50/100 EMA alignment with illustrated bullish pullback entries

Source: [Nemo Fx Pro](https://www.facebook.com/share/r/1W8y63Jqeg/). Downloaded duration: 5.038 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Nemo FX Pro presents three exponential moving averages: green 20 EMA, purple 50 EMA and cyan 100 EMA. Its explicit bullish alignment is 20 above 50, with both above 100. A stylized uptrend shows three BUY callouts during pullbacks into the moving-average region, rather than providing an oscillator or a separate short setup. The footer recommends higher timeframes starting from one hour. The first buy appears early in the developing alignment, while later circles occur after the averages have visibly separated.

## How to use or reproduce it

1. Add EMAs with lengths 20, 50 and 100 to the same chart. The poster does not disclose a different price source, so any chosen source must be recorded as an implementation assumption.
2. Check the specified ordering on completed bars.
3. Inspect pullbacks toward the average region in the illustrated uptrend. The circles are near different averages, so a touch of one exact EMA is not a consistent rule established by the image.
4. Choose a separate, testable trigger such as a defined rejection or subsequent break if implementing this idea.
5. Establish invalidation, profit-taking and exposure limits before treating any BUY circle as an executable order.

## Missing rules and evidence limits

No crossover requirement, slope threshold, permitted penetration, candle pattern, stop, target or position size is supplied. The selected trend does not show whipsaws when averages overlap. The claim of better signals and the one-hour-and-higher preference have no comparative results here. EMA alignment summarizes past prices; it does not by itself specify a complete strategy.

## Custom code

The 353 module uses completed 1h closes by default and supports 4h. It seeds the three EMAs from the first close. After 100 bars, it requires strict bullish ordering on the prior and current bar, a low below the previous close and inside the inclusive EMA50–EMA20 band, and a bullish candle closing strictly above EMA20. It acts on a fresh qualifying bar. One research book exits on lost alignment or a close below EMA50, the other on lost alignment or a close below EMA20. Both cap holding at 20 sessions. The three printed BUY labels have no such numeric trigger or exits attached to them. [Python implementation](../../core/independent_experiments/exp_353_ema_pullback.py)

## Local evidence and reproducibility

The poster remains on screen throughout 0:00–0:05. At 0:03 the legend, ordering, three BUY labels and footer are readable. The middle marker is near the magenta curve, and the last is near the green one. The chart omits timestamps and price coordinates.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the poster text and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
