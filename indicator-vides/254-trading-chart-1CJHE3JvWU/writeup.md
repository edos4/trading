# UT Bot Alerts gated by the side of a 21-period DEMA

Source: [TRADING CHART](https://www.facebook.com/share/r/1CJHE3JvWU/). Downloaded duration: 29.442 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip combines UT Bot Alerts with Double EMA, meaning the double exponential moving average/DEMA tool shown in the selector. A signal is accepted only when price is on the corresponding side of that average.

## How to use or reproduce the source

1. UT Bot: key value 1, ATR period 21. The shown Signals from Heikin Ashi Candles checkbox is checked, so the signal source differs from ordinary chart-close input.
2. DEMA: length 21, Close source, Chart timeframe, Wait for timeframe closes checked. The example watermark is GBPJPY, 1 minute; this identifies the shown chart, not a stated universal interval.
3. For a buy label, require price above DEMA; for a sell, require price below.
4. Define completed-bar signal timing and the allowed coincidence window.
5. Add an initial stop, exit, size and session policy independently; the reel does not specify them.

## Missing rules and limitations

DEMA is a particular calculation, not simply any two EMAs on the chart. The shared 21 length does not remove lag or prove an edge. No timeframe, instrument-general risk method, costs or complete results supports the success claim.


## Local evidence and reproducibility

6–19s names/configures the tools; 22–29s states signal plus side-of-average confirmation.

Reviewed using: manual synthesis of complete machine transcript, caption and original chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
