# Four EMA crossover reference cards, including a literal OR rule

Source: [Qwerty Pi Research](https://www.facebook.com/share/r/1HHCmscLAJ/). Downloaded duration: 15.0 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

QwertyPi’s silent four-panel reference compares EMA rules. The 10/50 panel enters when 10 EMA crosses above 50 EMA and exits on a cross below. The 8/21 panel does the same with 8 and 21. The 20/50 panel likewise uses 20 crossing 50. The 10/50/100 panel is materially different: its printed entry is a 10 above 50 cross OR price trading above 100 EMA; its exit remains 10 crossing below 50. The caption mentions 8/21 and 20/50 and adds no timing rule for the price-above-100 branch.

In poster order (left to right, top to bottom), the fast/slow curves are blue/yellow (10/50), white/pale yellow (8/21), blue/yellow/red (10/50/100), and red/yellow (20/50). Each card illustrates its own long entry and exit. The arrows mark examples on schematic candles.

## How to use or reproduce it

1. Treat each panel as a separate candidate rule set.
2. Detect a fresh upward cross from the prior and current completed EMA values; use the corresponding downward cross for the pictured exit.
3. For the three-average panel, preserve the literal OR branch in a faithful transcription. Price above 100 EMA is a continuing state, so define how duplicate entries are suppressed.
4. An AND trend-filter interpretation could be studied separately, clearly labeled as an added variant rather than the source’s printed instruction.
5. Choose source price, chart timeframe, warmup and position handling before comparing all four.

## Missing rules and evidence limits

No short-entry rules, protective stop, risk fraction, target, execution delay or transaction-cost assumptions are given. A crossover exit can be far from the entry and is not a fixed loss cap. The poster’s simplified successful moves do not measure sideways-market whipsaws. The operator is explicit. The poster leaves the sampling of price, re-entry timing and order handling unspecified. No preferred pair or evidence of superiority is established.

## Custom code

The custom code evaluates the four cards independently on daily closes in the US and PH. It seeds each EMA at the first close and allows 501 prior bars before a decision. A cross up requires the previous fast EMA to be at or below the slow EMA and the current fast EMA to be strictly above it. The exit reverses those inequalities. The lower-left book can enter with no new cross while the close is above EMA100, including after an earlier exit. The replay suppresses repeat entries while long and uses a subsequent open for fills. A fifth research book requires both the up-cross and a close above EMA100. The poster contains four cards. [Python implementation](../../core/independent_experiments/exp_406_ema_panels.py)

## Local evidence and reproducibility

The same poster remains on screen throughout 0:00–0:15. At 0:07 the lower-left entry and exit are legible together. The diagrams have no time or price axes from which to recover exact fills.

Reviewed using: fresh chronological frames decoded from the local MP4, full video/audio decode, the page caption, the poster text and this folder’s independent Python implementation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
