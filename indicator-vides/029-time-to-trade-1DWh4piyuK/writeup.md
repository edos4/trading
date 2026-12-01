# An anchored-VWAP pullback with explicit EUR/USD example levels

Source: [Time To Trade](https://www.facebook.com/share/r/1DWh4piyuK/). Downloaded duration: 39.84 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The lesson anchors VWAP at a swing low, waits for an upward move and a pullback that holds the average, then illustrates a long toward the recent high. Unlike item 002's filter-only explanation, this source provides example execution levels in its caption. The chart is an educational EUR/USD fifteen-minute example, not independently verified trade history.

## How to reproduce the example

1. Mark the illustrated swing low at 1.0874 after it is recognizable and anchor the VWAP there.
2. Observe price advancing above the anchored average toward the prior high of 1.0928.
3. Watch the retracement toward the average, described near 1.0905, and require the example candle to wick into the area and close above it.
4. The caption's proposed entry is 1.0907, with invalidation at 1.0898 and a target of 1.0928. These are historical teaching levels from the post, not current market instructions.
5. Specify executable order timing independently. Knowing a candle closed above the average does not establish that an order could have been filled at that same already-completed close.

## Arithmetic and indicator meaning

The entry-to-stop distance is 0.0009, conventionally 9 pips for this EUR/USD quotation. Target distance is 0.0021, or 21 pips, giving about 2.33R before costs. The caption says a later price reached 1.0933, but no broker fills or complete trade record establish the result. AVWAP is a volume-weighted price from the chosen anchor, not literally the average cost of every remaining buyer. A spot-FX feed may use tick volume or another provider-specific proxy rather than a consolidated total of global trading.

## Missing rules and validation

Anchor selection, swing confirmation, price source, volume source, pullback tolerance, stop-buffer formula, sizing, maximum holding period, and failed-touch treatment are not generalized by the example. For a causal study, choose an anchor rule before the future move, delay eligibility until that anchor is known, and log each subsequent eligible retest. Compare alternative anchors without selecting the best one after seeing results. Keep the stop fixed according to a declared policy rather than silently moving it with the average. Price can cut through the average, never retest it, or reach the target before a realistic entry exists. Include spread and slippage and report every eligible signal.

## Local evidence and reproducibility

The page caption gives the timeframe and all exact prices. Around 7–20s the narration explains the anchor and relative-price context; 20–34s shows the pullback, stop below the average, and recent-high target.

Reviewed using: manual synthesis of complete narration transcript, detailed page caption, and timestamped recognized screen text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
