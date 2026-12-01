# NQ stop-distance comparison: fixed eight points versus a buffered structure stop

Source: [Doubaz Capital](https://www.facebook.com/share/v/1cSKRPNWNM/). Downloaded duration: 110.92 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Doubaz Capital reviews an archived October 6, 2026 Nasdaq example on a one-minute chart. A short around 31,598 with an eight-point stop is said to be clipped at 11:28 by one tick, while a stop two points above the 11:15 high survives and reaches 2R roughly 41 minutes later. This is a selected retrospective case, not an independently verified live result.

## How to reproduce the illustrated method

1. Before entry, identify the actual structural invalidation and add a declared price buffer.
2. Compare that distance with recent one-minute candle range, described as about 10.5–10.6 points here.
3. Set contract quantity from the chosen distance and a fixed dollar-risk budget, rather than forcing the stop to accommodate a desired contract count.
4. In the source’s $500 example, it contrasts 31 micro contracts at eight points with 12 contracts at the wider structural stop.
5. Keep these as alternative pre-entry plans. The clip does not justify widening an already active losing stop.

## Missing rules and interpretation limits

The side-by-side graphic around 47s shows the fixed stop at 31,606.00 and the structure stop at 31,618.50; the sizing slide explicitly labels the wider distance 20.5 points. Full execution costs and actual fills are not established. The fact that a wider stop wins this selected example does not prove that wider stops improve the strategy over all trades. A stop beyond a high can still fail or slip. The archival price and date are not current guidance.

## Contract arithmetic

The primary [CME Micro E-mini Nasdaq-100 specification](https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html) gives MNQ a $2 value per index point and a 0.25-point tick worth $0.50. Thus 31 × 8 × $2 = $496 before fees/slippage, leaving only $4 of a $500 budget for all costs. An additional sizing formula is floor(budget / (stop distance × point value + per-contract cost allowance)). Do not apply the micro multiplier to the larger NQ contract. The displayed 20.5-point alternative can be checked: 12 × 20.5 × $2 = $492 before fees/slippage, leaving $8 of the $500 budget. Thus both source sizing examples are arithmetically consistent before costs; neither establishes an executed result.


## Local evidence and reproducibility

The roughly 111-second narration gives the entry, fixed stop, one-tick stop-out, buffered high alternative, later 2R outcome, average candle range, and position-count comparison.

Reviewed using: manual synthesis of the complete machine transcript, saved caption, and timestamped chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
