# RSI double rejection: trendline location, a 50-line trigger, and higher-timeframe agreement

Source: [Trade Empire](https://www.facebook.com/share/v/18gtftgH79/). Downloaded duration: 525.683 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The tutorial replaces an unconditional 30/70 reversal interpretation with trend-following pullbacks. It combines rejection of a price trendline, rejection in a middle RSI band, a return across RSI 50, and agreement on one-hour/four-hour RSI. The worked chart is fifteen-minute. The author calls this double rejection because price location and momentum turn together.

## Configuration

Use RSI and disable its RSI-based moving-average overlay, as the speaker does. The source says to retain other defaults but does not explicitly pin every numerical input in the narration; save the actual period, source, smoothing, and platform/script version rather than assuming defaults never change. The decision frames are fifteen-minute for the example entry, with one-hour and four-hour context.

## Four-rule short branch

1. In an established downtrend, draw a falling line through prior lower highs and wait for price to touch it during a rally.
2. Require a bearish candle showing rejection: the source accepts a strong downward body from the line or an upper-wick rejection.
3. Require RSI to have recovered into 50–60, turned down, and returned beneath 50.
4. Require both one-hour and four-hour RSI to be below 50. They need not be crossing 50 on the same bar.
5. Invalidate above the rejection candle's high and use the author's stated fixed objective of 1.5R. His illustrations of a later 6R excursion do not change that fixed-exit result.

## Long branch and setup invalidation

For longs, the line joins higher lows; price touches it and produces a bullish rejection. RSI pulls into 40–50, turns upward, and crosses back above 50, while both higher-frame values are above 50. The stop is beneath the rejection candle's low and the stated objective remains 1.5R.

The short setup is rejected if a candle closes above its trendline or RSI closes above 60. The long setup is rejected after a close beneath its line or RSI beneath 40. The source permits a wick through the line when the closing reaction still satisfies the setup. It does not fully specify whether these invalidation conditions also force early exits after entry or only disqualify a candidate.

## How to make it reproducible

Additional choices must define trendline construction, pivot delay, minimum touches, line tolerance, allowable time between RSI zone visit and crossing, candle geometry, stop buffer, order type, expiry, and size. Use only higher-timeframe values already observable at the entry timestamp. A retrospective one-hour/four-hour final close cannot approve an earlier fifteen-minute order inside that unfinished bar. If confirmation is based on a completed rejection candle, use an executable later-price convention rather than retroactively filling at the already-known close.

## Failure modes and validation

A trendline can break, RSI can remain in a new regime, and a higher-frame filter can lag the reversal. RSI 50 describes its calculation's balance, not direct proof of who owns market inventory. Test all qualifying pullbacks, include invalid and expired cases, and compare price-only, RSI-only, and combined variants on later data with costs. The selected winning shorts are examples; the clip supplies no complete net-performance report, and no signal is guaranteed.

## Local evidence and reproducibility

About 80–99s changes the overlay; 117–209s discusses higher-timeframe disagreement; 237–338s introduces middle-band trend pullbacks; 347–463s gives the exact short rules and invalidation; 463–511s mirrors them for longs.

Reviewed using: manual reading of the complete machine transcript and timestamped recognized chart text; generic repost caption does not define the strategy.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
