# Mitigated versus untouched zones: a lifecycle definition, not a new entry signal

Source: [StocksJet Advisory](https://www.facebook.com/share/r/1EeFoTB75S/). Downloaded duration: 28.188 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source calls a previously created supply area, order block, or fair-value gap mitigated after price departs and later returns to interact with it. It teaches a state change in a zone's lifecycle. The term does not by itself say that all underlying orders are filled, that the zone must fail, or that a trade should be opened.

## How to reproduce the classification

1. Define and mark the original zone using a separate construction rule.
2. Record when it becomes available and when price first departs from it.
3. Watch subsequent bars for a return under a declared interaction rule.
4. Mark the zone as mitigated at the first qualifying interaction.
5. Preserve the original boundaries and timestamps rather than redrawing the zone to make a later touch fit.

## Decisions the clip leaves open

Interaction can mean touching the near edge, crossing a midpoint, fully traversing the area, or closing inside. Those alternatives produce different lifecycle timestamps; the clip does not select a numerical convention. It also gives no minimum departure, wick/body choice, maximum age, retest count, invalidation policy, instrument, timeframe, or entry/exit method. A mitigated zone may still produce a reaction under some systems; others reject it after the first touch. That trading policy is separate from this source's definition.

## How to implement and evaluate it

Additional research can store zone states such as forming, fresh, departed, first-touch, repeatedly-tested, invalidated, and expired. Transition only on information available at that bar. Compare a frozen strategy's first-touch and later-touch outcomes on later data, including no-return zones and costs. A state label is useful bookkeeping, but its usefulness for returns must be measured. It does not reveal the full order book or establish that a later response is caused by institutional order completion.

## Local evidence and reproducibility

About 0–12s gives the definition; 12–28s gives the identify/depart/return sequence. The page caption states the same lifecycle explicitly.

Reviewed using: manual synthesis of complete machine transcript and explicit page-caption definition.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
