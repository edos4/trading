# Daily SMA context with intraday VWAP and a 9/20 EMA trend filter

Source: [Momentum.](https://www.facebook.com/share/r/1dRRUw4JZY/). Downloaded duration: 74.9 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The presenter describes a reduced chart layout for stock trading. Daily simple averages give broader context, while a one-minute chart uses VWAP and a pair of exponential averages for intraday interpretation. He explicitly says these tools do not tell him the exact entry; price action and volume still matter. His rejection of other indicators is a personal selection, not a controlled performance comparison.

## Configuration and procedure

1. On the daily chart, add simple moving averages with lengths 20, 50, and 200. Use them to observe broader positioning and trend. The source does not specify a precise daily eligibility rule.
2. On the one-minute chart, add VWAP and EMAs of lengths 9 and 20.
3. Use price relative to VWAP as a contextual bias. The presenter describes price above as buyer-favored and below as seller-favored. This is an interpretation of average price, not proof that all buyers are profitable or that particular institutions control the market.
4. When the 9 EMA is above the 20, he looks for pullbacks. When the shorter average is below the longer, he avoids the illustrated long opportunities. That avoidance is not automatically a short-entry instruction.
5. Require a separate price/volume setup before entry. The clip does not define it.

## How to make the chart reproducible

Additional implementation choices include the EMA price source, initialization and warmup, VWAP reset/session convention, inclusion of extended hours, and data adjustments. A standard EMA can use alpha = 2/(length+1); it carries exponentially decaying historical weight rather than abruptly forgetting everything older than the named length. Define a pullback objectively and decide whether only completed one-minute bars count. Save the daily context using information available before the intraday signal.

## Failure modes and evaluation

A short average can cross repeatedly in a range. Price can remain far from VWAP during a strong move; the presenter's magnet analogy is not a guaranteed mean-reversion trigger. A VWAP filter and EMA filter can also duplicate similar directional information. Missing rules include the exact setup, stop, target, risk fraction, expiry, liquidity requirements, and event handling. Test a frozen base entry with and without each filter on later data, report net results and excluded trades, and model the execution difficulty of one-minute small-cap trading. The clip's claims about widespread indicator use are not evidence that a particular setup has positive expectancy.

## Local evidence and reproducibility

About 25–32s gives the daily SMA lengths; 32–46s describes one-minute VWAP; 48–56s gives the 9/20 relationship; 63–70s explicitly says price and volume, rather than the indicators alone, determine actual execution.

Reviewed using: manual synthesis of complete machine transcript and timestamped screen-text samples.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
