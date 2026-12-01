# Supertrend Confluence Signals: ATR trend, volume filter, and a cross-market table

Source: [Trade Empire](https://www.facebook.com/share/v/19mShrfdre/). Downloaded duration: 353.8 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The tutorial uses Supertrend Confluence Signals [AlgoAlpha] on fifteen-minute EUR/USD. It combines a trend line, volume visualization, retracement markers, and a multi-asset/timeframe table. The source calls it a complete system, but important execution and directional-confluence details are unresolved.

## How to use or reproduce the lesson

1. Baseline inputs: ATR length 10, multiplier 2.0, volume scale 4, volume TP threshold 2, retracement sensitivity .5.
2. Favor longs with a green line and price above it, shorts with a red line and price below. The line is the illustrated stop/trailing reference.
3. Require strong, bright volume bars in the chosen direction and avoid weak/dim bars. Diamond markers flag extreme volume in the demonstration.
4. Configure five relevant assets and require at least three to support the intended direction across the considered timeframes; 15m, 30m and 1h are examples.
5. Treat the retracement arrow as an entry candidate at a pullback to the line; freeze exact entry/close timing separately.

## Missing rules and limitations

The example groups bullish EUR/USD, GBP/USD, and DXY as confirmation of USD strength. That is directionally inconsistent: rising EUR/USD and GBP/USD conventionally indicate stronger quote-currency alternatives relative to USD, whereas rising DXY indicates a stronger dollar basket. A valid multi-asset filter needs explicit sign mapping. Volume brightness does not identify institutional participants. Fixed exit, sizing, and objective definitions are absent.

## Alternative market settings

Forex: ATR 8, multiplier 1.8; indices: 12/2.2; crypto: 6/1.5. These are narrated alternatives, not independently optimized results. ATR-based Supertrend already depends on changing volatility; the claim that ordinary Supertrend is simply static does not establish a unique predictive advantage.


## Local evidence and reproducibility

28–93s components; 114–152s baseline; 164–248s trend and volume; 256–297s multi-asset table; 318–348s market presets.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
