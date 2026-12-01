# Bearish change of character followed by a retest

Source: [Time To Trade](https://www.facebook.com/share/r/19zUgo18Vf/). Reviewed the narration via machine transcription and the timestamped illustrated sequence. The displayed chart is labeled as a 15-minute example. The source's live-chart branding does not establish that the animation is an independently verifiable live trade.

## What it does

The lesson contrasts continuation within an uptrend with the first structural warning of reversal. A sequence of higher highs and higher lows describes the initial trend. Breaking a prior high is called a break of structure in the direction of that trend. Breaking beneath the latest relevant higher low after upward progress stalls is labeled a change of character.

The proposed entry waits for a recovery toward the broken support and rejection from below. That is a support-to-resistance retest idea. It reduces the need to sell immediately after a sharp decline but can miss a move that never retests. A structural warning is not certainty that a lasting downtrend will follow.

## How to do it

1. Identify the upward swing sequence and mark the latest higher low that supports the trend interpretation.
2. Track whether the next rally achieves a fresh high. In the demonstration it fails, forming a lower high.
3. Wait for price to close below the relevant higher low. The narration says break; the saved caption explicitly specifies a closing break and describes a close at 1.0896 below 1.0905. This changes the structural assessment; the presenter distinguishes it from a continuation break above a high.
4. Keep the broken level on the chart. Wait for price to pull back toward it from underneath.
5. Evaluate a short only when price rejects that area. The video does not specify a precise candle pattern, close requirement, zone width, or pending-order price.
6. Place the stated invalidation above the lower high. The lower high is a structural point; it should not be confused with an arbitrary fixed distance from entry.
7. Define an exit objective before testing or trading. The clip shows subsequent downward movement but supplies no reproducible target, partial-exit rule, trail, or time stop.

## Important implementation choices

A detector needs a formal swing definition. A pivot that requires several later bars is not known on the pivot's own timestamp. If a two-sided swing algorithm is selected, its confirmation delay must be respected. Use the caption’s completed-close convention for the CHoCH break; a wick-only version would be a separate research variant. The retest rejection still has no exact closing-bar or candle-pattern rule.

Define the rejection event and maximum wait for a retest in advance. A research version might require a bar to touch the resistance area and close below it, then become eligible on a later executable price. That is an additional rule, not a detail supplied by the speaker. A rally that reclaims resistance or exceeds the intended lower high can invalidate the bearish scenario.

## Worked example and validation

Illustrative prices: swings rise from 100 to 106, pull back to 103, and then stall at 105. A move below 103 is the structural warning. Recovery to the 103 area followed by rejection is the proposed entry sequence, with invalidation beyond 105. These are teaching numbers, not prices transcribed from the chart. Net reward depends on an independently selected exit and costs.

For research, preserve the swing level known at each bar, count every eligible break and failed retest, and compare the retest entry with immediate-break entries on later data. Include spread and slippage. A strategy that sells can be implemented only where the instrument and account permit that position; a bearish signal can instead serve as a long-entry exclusion in a long-only study.

Evidence map: approximately 0–18s establishes trend and continuation; 18–31s shows the structural change; 31–42s shows the retest, rejection, and stop; the closing animation shows a favorable continuation without statistical validation. Local evidence: [video](video.mp4), [transcript](transcript.txt), [frames](frames/contact-sheet.jpg), [metadata](video.info.json), [integrity](source.json).
