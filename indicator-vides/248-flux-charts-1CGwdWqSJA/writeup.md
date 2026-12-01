# ORB Algo: opening-range break followed by a retest signal

Source: [Flux Charts](https://www.facebook.com/share/r/1CGwdWqSJA/). Downloaded duration: 46.826 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Flux Charts explains ORB Algo as an opening-range breakout tool that delays its signal until a retest. It uses the first fifteen or thirty minutes to define the session high/low, rather than a fixed arbitrary chart rectangle.

## How to use or reproduce the source

1. Select the intended session/open and choose a 15- or 30-minute opening window.
2. After that window completes, freeze its high and low.
3. Observe a break above for a bullish candidate or below for bearish.
4. Wait for price to pull back to retest the broken boundary; the script is said to print its signal only then.
5. Add ORB Algo by Flux Charts and verify its exact retest/confirmation inputs and signal availability.
6. Supply stop, target, size and session cutoff independently; the clip does not fully specify them.

## Missing rules and limitations

The introduction promises buy/sell/profit guidance, but the spoken rule set primarily explains the opening range and retest. Timezone/DST, first-break versus repeat attempts, acceptance tolerance, order type and target policy remain open. A retest is not guaranteed and may fail.


## Local evidence and reproducibility

8–22s defines the range and breaks; 26–38s delayed retest signaling; 39–47s names the script.

Reviewed using: manual synthesis of complete machine transcript, caption and original chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
