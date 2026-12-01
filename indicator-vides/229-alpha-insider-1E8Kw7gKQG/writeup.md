# AlphaInsider Strategy Creator: questions, backtest variants, scheduled execution, and broker promotion

Source: [Alpha Insider](https://www.facebook.com/share/r/1E8Kw7gKQG/). Downloaded duration: 49.34 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

This second AlphaInsider reel promotes a no-Pine-code workflow: install Strategy Creator, answer questions, backtest, schedule execution, track it, then use Auto Trade to connect a broker. It briefly says a V2 RAW variant is better but does not provide the test needed to assess that comparison.

## How to reproduce or study it

1. Convert the idea into explicit data, entry, exit and risk definitions through questions.
2. Preserve each generated version and its test assumptions.
3. Compare variants on independent later data rather than selecting the best backtest on reused history.
4. Define schedule, timezone, stale-data handling and duplicate-order prevention for any future implementation.
5. Inspect generated logic and paper execution before considering a broker stage. These are added implementation requirements; no skill, schedule or broker connection was activated here.

## Missing rules and evidence limits

The 18.44s screen does show a concrete paper strategy: McBroken site-wide broken percentage from stats.json drives MCD versus cash, with no hedge in v1. Below 10% broken means +50% long MCD; 10% to under 16% means flat; 16% or higher means −50% short MCD. Rebalance only on bucket change or holdings drift greater than five percentage points; otherwise no order. Run weekdays at 09:35 America/New_York and skip a closed session or bad/missing statistics. The displayed choice is code-only allocation, without model discretion. The screen itself calls this a meme-sentiment hypothesis and warns that a clean official history is unavailable; a reconstructed proxy backtest would not validate the exact live feed. The clip does not supply completed strategy code, the historical dataset, independently verified results, a full stop/risk policy, or a trusted enforcement boundary. The no-repainting/no-guessing wording is a product claim, not evidence. The external walkthrough promised in comments is not part of this downloaded URL.


## Local evidence and reproducibility

5–23s skill/questions/backtest/variant; 25–42s routine/tracking/Auto Trade; 43–49s walkthrough CTA.

Reviewed using: manual synthesis of the complete transcript, saved caption, and original chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
