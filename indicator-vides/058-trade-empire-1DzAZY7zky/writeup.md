# Rally-base-drop sequence labels: reversal and continuation branches with different timing

Source: [Trade Empire](https://www.facebook.com/share/v/1DzAZY7zky/). Downloaded duration: 410.853 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source demonstrates a LuxAlgo rally/base/drop sequence indicator on a one-hour EUR/USD example. It groups two-or-more same-direction candles with an intervening base and labels RBD, DBR, RBR, or DBD. It then separates reversals at key areas from continuation after a structural change. The exact code is not supplied, so the natural-language sequence description is not a full reconstruction of the indicator.

## Configuration and a repainting distinction

Enable only RBD/DBR when studying the source's reversal branch and only RBR/DBD for its continuation branch. The display offers full historical coloring, coloring on detection, or labels without color; label size is cosmetic. The speaker explicitly says full coloring can paint the first candle of a sequence historically, while detection coloring begins when the sequence is recognized, described as the second directional candle. A study must use that actual detection time, not treat the first historically recolored bar as a signal known then.

## Reversal branch

At resistance, wait for rally, base, then drop and the RBD label. The source permits entry when the label appears or after an added bearish structural confirmation. Invalidation is above the resistance/sequence extreme, with a stated 1.5R objective or the next major support in the short example. At support, the DBR mirror is used for a long, with invalidation below support and a 1.5R example objective. Immediate and structure-confirmed entries are distinct variants and should not be blended retrospectively.

## Continuation branch

First identify a bullish or bearish structural change. Then use RBR for upward continuation or DBD for downward continuation, entering on the detected sequence before waiting for an additional later structure break. The narration suggests optional RSI/stochastic timing but gives no complete settings for those tools. It specifically mentions RSI above 50 in the bearish discussion; that unusual condition is not silently changed to below 50 here. Its role and timing need clarification before implementation. The continuation branch's full stop/target rules are not as clearly specified as the reversal branch.

## Market suggestions and contradictions

The source suggests default inputs and London/New York overlap observation for FX; five-minute to one-hour crypto charts; daily stocks for swing studies and five-minute stocks for intraday; and fifteen-minute to one-hour futures charts. It gives no controlled evidence that these are optimal. A later crypto sentence calls RBR and DBR continuation patterns, conflicting with the earlier definition that continuation is RBR and DBD. Preserve the original four-pattern definitions and flag that mismatch rather than merging DBR into both branches without a rule.

## How to evaluate it

Additional choices must define the exact script version, base classification, structure algorithm, key-zone construction, detection-close convention, order type, buffer, size, expiry, and exits. Freeze whether optional confirmations are enabled. Record detection events as they occur, include false labels and unfilled entries, and compare each branch on later data with costs. Historical coloring can make the first part of a completed pattern appear obvious; it does not establish that the label was available before the confirming candles. The narrative's claims about institutional accumulation/distribution are interpretations, not direct evidence from these candle tags.

## Local evidence and reproducibility

Approximate chapters: 21–116s sequence definitions; 140–202s display settings and detection delay; 209–284s reversals; 284–347s continuation; 364–411s asset/timeframe suggestions.

Reviewed using: manual reading of the complete machine transcript and timestamped recognized chart text; generic repost caption is unrelated to implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
