# Probability Grid: historical swing distributions, three trading variants, and a probability-reading error

Source: [Trade Empire](https://www.facebook.com/share/v/1AA5aPVHso/). Downloaded duration: 360.048 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Trade Empire introduces Probability Grid [LuxAlgo] on fifteen-minute EUR/USD. It projects a ten-by-ten grid from past swing statistics. The narration repeatedly treats extreme-zone numbers as exact reversal odds; that interpretation needs correction before its trade rules can be reproduced.

## How to use or reproduce the lesson

1. Baseline: Normalize Data on; swing length 20; maximum reversals 50; Beyond Each Cell mode; show grid and top-right dashboard.
2. Narrated trend-pullback branch: look for an 80–90% area against an established trend, then require rejection/engulfing or volume confirmation; stop beyond the grid boundary and target next resistance/support with about 1.5R.
3. Narrated range branch: first observe 20–30 consolidation bars, then seek an 85%+ extreme with rejection; stop beyond the zone, target opposite boundary, with midpoint partial profits offered.
4. Narrated breakout branch: a strong-volume close past the claimed 95%+ extreme triggers continuation; stop at the prior probability zone and use a range/pattern measured move.
5. Before implementing any branch, resolve how those percentages map to the script’s chosen probability mode.

## Missing rules and limitations

A displayed beyond-cell probability is not the chance of reversing on the next bar and not a win rate. Historical swing sampling, pivot delay, changing distributions, and small samples matter. More reversals do not automatically establish statistical significance. The narration does not fully define rejection candles, volume, measured-move multiplier, size, or how stops map to grid prices.

## Primary-source correction and presets

The [script author’s description](https://www.tradingview.com/script/9royDOd6-Probability-Grid-LuxAlgo/) says Beyond Each Cell displays the estimated mass OUTSIDE the rectangle from the last reversal to the cell. Its 9% example corresponds to 91% within that rectangle, not a 91% immediate reversal or profitable-trade probability. Within Each Cell is a different quantity; default decile cells have approximately 1% each. The video’s threshold language therefore cannot be coded literally without checking the mode. Its alternative swing-length/reversal-count presets are Forex 25/75, crypto 15/40, stocks 30/60, futures 20/50. None is independently validated here.


## Local evidence and reproducibility

32–85s grid modes; 104–153s baseline; 162–288s three trade branches; 312–354s alternative settings.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
