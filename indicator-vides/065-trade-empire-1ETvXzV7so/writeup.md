# Volume-profile-filtered pivots with delta color and retest entries

Source: [Trade Empire](https://www.facebook.com/share/v/1ETvXzV7so/). Downloaded duration: 336.361 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source demonstrates Volume Profile + Pivot Levels by ChartPrime on a one-hour EUR/USD example. It describes a rolling price-volume distribution, a point of control, and pivot levels promoted only when their associated bin clears a fraction of point-of-control volume. Profile color reflects an up-volume-minus-down-volume calculation. Historical activity at a price is not the same as presently available order-book liquidity, and this color is not necessarily trade-classified bid/ask delta.

## Settings stated by the source

The general profile period is 200 with resolution 50 price bins. The final settings panel around 336s also visibly shows pivot Length 10; the exact left/right confirmation convention still requires the script. The speaker suggests period 150 on lower frames and 250 on daily charts. For the main entry examples, promoted levels need at least 40% of point-of-control bin volume. Later suggestions are FX period 200/filter 25–30%; crypto period 150/filter 15–20%; stocks period 250 for daily swing or 180 intraday/filter 20%; and gold period 200/filter 35–40%. These later promotion thresholds differ from the stricter 40% entry filter; they should be recorded as separate conditions rather than conflated. None is a verified optimum.

## How to follow the long branch

1. Require a teal profile and the corresponding positive up/down-volume measure.
2. Select a promoted pivot low beneath current price with the stated main-example volume ratio.
3. Wait for price to move away and then revisit the level.
4. Require a wick into the reference without a close through it.
5. Enter on the following candle under an executable order convention, invalidate beneath the pivot, and use 1.5R or the next promoted resistance as separately selected objectives.

## Short branch and an ambiguity

Require maroon/negative context, select a promoted pivot high overhead, and wait for a bearish retest that does not close above the level. The stated entry is on the following candle, invalidation above the level, and objective 1.5R. One sentence describes price moving away upward before rallying back to an overhead level, which is geometrically unclear. Preserve the intended rejection-from-below scenario and define the departure/retest sequence independently rather than copying that sentence literally.

## Implementation and evaluation

The script's actual pivot delay, volume allocation to bins, up/down classification, rolling-level revision, sources, stop buffer, size, and expiry are not fully established. Spot-FX volume may be provider-specific rather than consolidated traded volume. A pivot is not known at its extreme if confirmation requires later bars; a rolling bin and its percentage can also change later. Save promoted status as-of each decision. Compare fixed retest entries with and without the profile gate and color condition on later data, include failed/unfilled orders and costs, and distinguish historical volume from claims of institutional backing.

## Local evidence and reproducibility

Approximately 41–126s explains the tool; 148–181s gives profile settings; 186–239s gives longs; 239–272s gives shorts; 295–336s gives asset-specific suggestions.

Reviewed using: manual reading of the complete machine transcript and timestamped recognized chart text; indicator code and actual volume source were not audited.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
