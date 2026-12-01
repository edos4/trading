# SuperTrend signals gated by Elliott Wave Oscillator color

Source: [TRADING CHART](https://www.facebook.com/share/r/19wrXuguVm/). Downloaded duration: 28.652 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The short lesson combines a SuperTrend overlay with an Elliott Wave Oscillator pane. It accepts sell signals only when the lower histogram is red and buy signals only when it is green. The final chart frame confirms the green long filter.

## How to reproduce the illustrated method

1. The title card credits Supertrend By Kivon and Elliotwave osc By Koryu. These are the displayed spellings, not verified canonical script identifiers. Obtain the exact script IDs/versions before implementation; similarly named community scripts may differ.
2. At each SuperTrend sell, require a red oscillator histogram; otherwise skip it.
3. At each SuperTrend buy, require a green histogram; otherwise skip it.
4. Evaluate the completed signal and histogram together rather than using later histogram color to validate an earlier entry.
5. Supply a separate stop, exit, sizing, and session policy: the reel does not specify them.

## Missing rules and interpretation limits

No exact lengths, ATR multiplier, oscillator smoothing, instrument, or timeframe is established. The favorable risk/reward drawing is an example, not a universal target rule. A color filter can lag and can reject a successful trade as well as avoid a bad one. Script authors credited in the narration should be checked against the installed versions.


## Local evidence and reproducibility

The approximately 29-second narration gives the two-indicator recipe; sampled original frames show the red short and green long conditions.

Reviewed using: manual reading of the full short transcript and direct inspection of original sampled chart frames.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
