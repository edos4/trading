# Bearish-to-bullish structural recovery with a breaker/gap overlap and a 2R example

Source: [ChartTactix](https://www.facebook.com/share/v/1EAUrwonU2/). Downloaded duration: 126.18 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source begins with a declining swing sequence, then identifies an impulsive recovery through prior lower highs and evaluates a later pullback into an area marked as a breaker overlapping a fair-value gap. The proposed long follows a rejection there, invalidates beneath the breaker, and targets 2R. The speaker explicitly omits pairs/timeframes because the video is intended to teach concepts rather than copied signals.

## How to reproduce the described logic

1. Mark the earlier lower lows/lower highs using a declared swing rule.
2. Wait for an upward move through the relevant lower-high references and treat it as a possible structural recovery, not certainty that an uninterrupted uptrend follows.
3. Mark the illustrated breaker/gap overlap before the later retest. The clip names these objects but does not fully define their detection algorithm.
4. Wait for price to revisit and reject the area.
5. Evaluate the long with invalidation beneath the breaker and an objective twice the entry-to-stop distance, subject to a declared executable fill model.

## How to make the concept reproducible

Additional choices must define the timeframe, instrument/feed, pivot confirmation, break-close rule, breaker origin, gap formula, overlap tolerance, rejection candle, stop buffer, size, and expiry. The deliberate absence of a pair/timeframe is part of the educational format, but an actual backtest still needs them. A top-down study should use completed higher-timeframe information, not the final state of a bar that had not ended at entry.

## Failure modes and evaluation

Breaking lower highs can lead to a range or another decline; a zone overlap can fail or never retest. The favorable 2R example is not a success-rate estimate. Compare the same recovery-and-retest entry with and without the overlap filter on later data, include unfilled candidates, losses, and costs, and preserve all structural references as known at each step. A later perfect-looking zone should not replace the original one after observing the outcome.

## Local evidence and reproducibility

About 12–55s describes the prior structure and recovery; 61–85s describes overlap, rejection, stop, and 2R; 86–126s explicitly explains why instrument/timeframe are omitted and emphasizes conceptual study.

Reviewed using: manual synthesis of complete machine transcript, saved caption, and timestamped recognized chart text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
