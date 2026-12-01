# A thirty-minute opening range with closing-break confirmation and a fixed ten-point objective

Source: [Erick Jablonski](https://www.facebook.com/share/r/1EsBNHj5MJ/). Downloaded duration: 43.033 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The speaker uses the first two fifteen-minute candles after the example US cash open to define a range, waits until 10:00 Eastern, and trades a close beyond a boundary. A wick alone is explicitly insufficient. The illustrated short invalidates at the opposite range edge and targets ten price points. The chart is visibly labeled ES · 15. Its one-contract illustration shows a ten-point target with $500 gross P&L, consistent with ES’s $50-per-point multiplier. That is a hypothetical order display, not evidence of a broker fill.

## How to reproduce the stated rule

1. Select the correct regular-session instrument/calendar and a fifteen-minute chart.
2. At 10:00 Eastern, freeze the high and low of the first two opening candles, corresponding to the 09:30–10:00 example window.
3. Wait for a candle to close above the upper boundary for the long branch or below the lower boundary for the short branch. A temporary excursion that closes inside remains ineligible.
4. For the short, the narration places invalidation at the opposite range edge and uses a ten-point downward objective. The displayed example adds a buffer: the upper blue boundary is about 5106.75, entry 5095.50, stop 5108.00, and target 5085.50. That is 12.50 points of planned risk for 10 points of reward (0.8R before costs); the buffer is not generalized by the narration. The opposite-edge long invalidation is the natural mirrored research interpretation, but the worked spoken stop example is short.
5. Specify actual fill timing after the confirming close and record the attainable entry price.

## Risk/reward and missing decisions

A fixed ten-point objective does not imply a fixed reward/risk ratio. If the range is wide, the opposite-edge stop can risk more than the objective; if narrow, spread and noise can dominate. The source leaves size, stop buffer, maximum range width, number of attempts, reentry, session cutoff, gaps, and time exit unspecified. It describes a variation learned from another trader but does not establish that person's complete system.

## How to evaluate it

Build the range only after the opening window is complete, use a timezone-aware Eastern calendar, and log all later eligible closes. Compare fixed ten-point targets across the actual intended instrument and volatility regimes rather than transferring them to every stock or market. Include failed first breaks, costs, gap-aware stops, and next-executable-price fills. The caveman/easy framing is presentation; a simple definition can still have unfavorable expectancy.

## Local evidence and reproducibility

About 3–12s defines the two opening candles and clock time; 13–25s distinguishes closes from wicks; 26–33s gives the opposite-edge stop and ten-point target.

Reviewed using: manual synthesis of the complete machine transcript and timestamped recognized chart text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
