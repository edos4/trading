# VWAP weighting and the 9/20/50 EMA chart layout

Source: [Momentum.](https://www.facebook.com/share/r/19mHhkb8Zp/). Downloaded duration: 49.968 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

This clip explains two indicator families: volume-weighted average price and exponential moving averages. Its central comparison is that a high-volume price change moves VWAP more strongly than a similar low-volume change. It then describes an upward bias when the 9 EMA is above the 20 and mentions a 50 EMA. It does not provide a complete entry-and-exit system, despite the rhetorical description of only two lines.

## How to reproduce the layout

1. Add VWAP to a chart with a defined session and meaningful volume input.
2. Add exponential averages of lengths 9, 20, and 50. The video does not give a separate trading rule for the 50.
3. Observe price above or below VWAP as context.
4. Observe whether the 9 EMA is above the 20. The presenter uses that upward relationship to look for pullbacks.
5. Specify a separate pullback trigger, invalidation, and exit before evaluating trades. None is fully taught in this short lesson.

## Calculation details and a correction

A research implementation can express VWAP as cumulative sum(price times volume) divided by cumulative volume from the selected reset. Bar-level typical price or close is an implementation choice unless the source is established. As a teaching example, 100 units at 10 and 900 at 11 yield 10.90; reversing those volumes yields 10.10. The named EMA period controls the decay rate. An EMA is not a strict rolling window containing only the last 9, 20, or 50 candles; older observations retain declining influence. That distinction corrects the clip's simplified lookback explanation.

## Missing rules, failures, and evaluation

The timeframe, session reset, source price, crossover versus persistent-state interpretation, pullback depth, trigger, stop, target, size, and maximum holding period are open. Trending averages can lag reversals, and repeated crossings can create poor signals in sideways price. A move away from VWAP can extend rather than revert. To evaluate this layout, freeze one causal entry and compare it with and without VWAP and EMA conditions on later data, including costs and every eligible setup. Treat the opening cluttered chart as the starting point being removed, not as a list of required indicator settings.

## Local evidence and reproducibility

Roughly 5–26s explains volume weighting and VWAP context; 26–42s names the 9, 20, and 50 EMAs and describes the short-above-long relationship. Screen text around 31s confirms the three EMA labels.

Reviewed using: manual synthesis of full machine transcript and recognized visual labels; garbled OCR rows were excluded from factual claims.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
