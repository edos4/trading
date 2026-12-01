# Trade range edges after an engulfing reversal cue

Source: [Trade with Pat](https://www.facebook.com/share/r/19rxHCduyg/). Downloaded duration: 43.45 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The lesson combines location with a candle-based trigger. It marks strong support and resistance, waits for price to reach an edge, and then looks for reversal momentum. The bearish demonstration uses a small candle followed by a larger downward engulfing candle at resistance. The visible chart is labeled NAS100 on a five-minute timeframe. The principle is conditional entry at a reference zone, not automatic selling of every high.

## How to reproduce the illustrated short

1. Mark a support area and resistance area using prior price history. Freeze their boundaries before the new approach. The speaker does not explain how much history or what qualifies a zone as extreme.
2. Wait for price to reach resistance. Do not open the illustrated trade while price is between the zones.
3. Look for a small candle and then a larger bearish engulfing candle. Define precisely whether engulfing applies to bodies or entire ranges; the clip's spoken description does not settle that distinction.
4. Use the completed confirmation to make the short eligible. The exact fill price and order type are not specified, so a backtest must add an executable timing convention.
5. Put invalidation above resistance as described. Specify any buffer and decide whether the relevant boundary is the premarked zone or the new excursion high.
6. The visual short-position tool extends toward the lower range edge. Treat that displayed support area as the example objective; the narration does not give a universal target formula.

## Illustrative risk arithmetic

Additional teaching example: if a research rule sells at 105, invalidates at 107, and targets support at 100, planned reward is 5 units against 2 units of risk, or 2.5R before costs. The actual executable result can differ. A candle-close confirmation followed by a gap must not be filled retroactively at the already-known close.

## Missing rules, failure cases, and validation

The video leaves the zone algorithm, engulfing definition, signal expiry, minimum reward/risk, sizing, spread limits, and news handling open. Strong momentum can break resistance instead of reversing; a large confirmation candle can also consume much of the available distance to support. Test every qualifying approach and retain failed examples. Compare zone-plus-trigger entries with the same trigger used without a zone, using later data and realistic costs. A bullish support trade is the conceptual mirror, but the fully illustrated example is bearish and a mirrored long rule is an implementation extension.

## Local evidence and reproducibility

Approximately 0–18s emphasizes location; 19–26s shows the approach to resistance; 26–34s identifies the engulfing cue and entry; 34–43s displays the stop above the upper zone and an objective near the lower edge.

Reviewed using: manual synthesis of complete machine transcript and all eight timestamped chart samples.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
