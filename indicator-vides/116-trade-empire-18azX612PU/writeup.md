# BigBeluga consolidation ranges: ADX detection, delta context, and a close outside the box

Source: [Trade Empire](https://www.facebook.com/share/v/18azX612PU/). Downloaded duration: 396.063 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The tutorial demonstrates Consolidation Range [BigBeluga] on five-minute GBP/JPY. Low ADX identifies candidate consolidation, a box tracks its high/low, and up/down volume delta provides directional context. Despite predictive wording, the narrated order waits for a close beyond the range.

## How to reproduce the illustrated method

1. Add the named script and verify its version. The baseline describes ADX threshold 15 for day trading or 25 for swing use and smoothing length 10.
2. Let a range develop for at least 15 bars in the baseline example.
3. Read positive versus negative delta as context, with near-zero delta a reason to wait.
4. Enter only after a candle closes beyond the box in the intended direction.
5. The illustrated long stop lies below the midpoint, and the short stop above it.
6. The objective is 1.5–2 times the range HEIGHT. This is a price-distance multiple of the box, not automatically 1.5–2R.

## Missing rules and interpretation limits

The ADX is a strength measure, not a direct measurement of volatility or institutional accumulation. Delta’s construction and denominator need the actual code/data; a displayed percentage does not prove signed exchange order flow. The source does not fully establish whether bounds freeze, how overlapping ranges reset, or how size and fills are handled. Claims about catching 90% of breakouts are not independently supported.

## Other presets in the narration

Forex: ADX threshold 20, smoothing 12, minimum 18 bars. Crypto: threshold 12, smoothing 8, roughly 12–25 bars, plus a delta-above-60% suggestion whose exact formula is not provided. Stocks: threshold 25, smoothing 15, with a reference to 07:00–09:30 EST premarket. These are alternative suggestions, not one consistent universal setting. Freeze session timezone and daylight-saving handling if testing them.


## Local evidence and reproducibility

25–103s introduces the tool; 146–183s settings; 189–267s development and delta; 267–316s entry/risk; 344–394s market presets.

Reviewed using: manual synthesis of the complete machine transcript, saved caption, and timestamped chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
