# SuperTrend AI clustering with ATR 13 and an increased computation window

Source: [TRADING CHART](https://www.facebook.com/share/r/1DgHbDW2Dt/). Downloaded duration: 43.002 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The reel demonstrates SuperTrend AI (Clustering) [LuxAlgo], buying a green-line state and selling when price breaks under the red line. Its 1,084% headline is not supported by a complete test record.

## How to use or reproduce the source

1. Add the exact LuxAlgo clustering script and set ATR length 13.
2. Original later settings show factor range 1–5, step .5, performance memory 10 and cluster Best.
3. The demonstrated maximum iteration value is 1,782; the historical-bar calculation changes from 10,000 to 65,000 in the final frame.
4. The source’s directional action is buy on the green-line change and sell on a break below the red line.
5. Define whether sell closes a long or opens a short, and supply stop/target/size and bar-close timing separately.

## Missing rules and limitations

A larger history window or iteration cap is not proof of better out-of-sample accuracy. Optimization on reused history can change signals. No timeframe, complete risk/execution policy, costs or audited return series supports the profit claim.


## Local evidence and reproducibility

5–24s selects the script/ATR; 26–36s directional rule; original frames at 36.73/42.85s confirm 1,782 iterations and the 65,000-bar edit.

Reviewed using: manual synthesis of complete machine transcript, caption and original chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
