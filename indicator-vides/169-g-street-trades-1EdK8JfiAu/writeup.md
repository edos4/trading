# Exhaustion Mean Theory: five-minute wick failure back toward VWAP

Source: [G Street Trades](https://www.facebook.com/share/r/1EdK8JfiAu/). Downloaded duration: 78.181 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

G Street Trades combines VWAP and a 9 EMA on five-minute charts. After price stretches away from both, it waits for a pronounced exhaustion wick and a break of that candle in the reversal direction, targeting a return to VWAP.

## How to use or reproduce it

1. Add VWAP and a 9-period EMA; choose and record the VWAP session/anchor.
2. Wait for price to be stretched away from both references.
3. After an upward stretch, identify the candle that wicks upward and stalls.
4. Sell only when the NEXT candle breaks that exhaustion candle’s low, rather than entering on the exhaustion candle itself. Stop above its wick and target VWAP.
5. After a downward stretch, mirror the method: break of exhaustion-candle high for a long, stop below its lower wick, target VWAP.

## Missing rules and limitations

Stretch distance, wick/body threshold, stall definition, stop buffer, instrument, session, size, and handling of an unbroken next candle are not specified. VWAP evolves during the session, so decide whether the target is fixed at entry or updated. Claims of sixty prop evaluations and payouts are not independently audited.


## Local evidence and reproducibility

6–15s tools/timeframe; 18–40s precise break timing and risk; 46–66s selected examples; 67–78s performance/CTA.

Reviewed using: manual synthesis of the complete machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
