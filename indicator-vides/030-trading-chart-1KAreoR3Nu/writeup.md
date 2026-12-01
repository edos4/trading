# 50/100 EMA crossover with a LuxAlgo SuperTrend oscillator filter

Source: [TRADING CHART](https://www.facebook.com/share/r/1KAreoR3Nu/). Downloaded duration: 36.466 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The presenter combines two exponential averages with a color change in the LuxAlgo SuperTrend oscillator. A short is illustrated when the averages cross downward and the oscillator agrees, with an oscillator-based exit. The stated claim of 200 tests is not accompanied by the underlying trades or a reproducible performance report. The chart screenshots include a daily crypto chart, so the title's scalping and stock-trading framing should not be treated as proof of an intraday stock test.

## How to configure the stated method

1. Add two EMAs and set their lengths to 50 and 100 as instructed in the narration. Use a declared price source; close is visible in the settings dialog.
2. Search for the SuperTrend Oscillator from LuxAlgo. The sampled search screen highlights SuperTrend Oscillator [LUX]. Record the actual script version and settings before testing because similarly named scripts are different tools.
3. For the illustrated short, require the 50 to cross beneath the 100 and a bearish oscillator color transition. The source does not establish whether both events must happen on exactly the same bar or within a tolerance window.
4. The machine transcript, including a second isolated-audio transcription, renders the short exit as the histogram going above 33. The sampled chart does not establish a readable numerical threshold or unambiguously identify the plotted series. Treat 33 as an unconfirmed transcription, not a validated constant for implementation; obtain a clearly audible/legible exit rule before coding it.
5. The presenter suggests reversing the logic for longs, but does not fully state the mirrored numerical exit. Do not silently assert a negative threshold as a confirmed source rule.

## Ambiguities that matter

A sampled input dialog around 10s still shows the default length 9 during editing, while the narration explicitly asks for 50 and 100. It is a transitional UI frame, not evidence that 9 is a third required average. The oscillator length, multiplier, smoothing, precise color-state definition, full exit-series mapping, stop, sizing, and signal expiry remain unspecified. A reproducible implementation needs those choices or the actual frozen indicator code.

## Failure modes and evaluation

Crossovers lag and can alternate repeatedly in a range. Requiring two signals may reduce opportunities without improving expectancy. The stated oscillator exit does not cap loss during a gap or a prolonged adverse move. Test a causal closed-bar implementation on later data, using the actual script inputs and executable entry timing, with all losses and costs included. Compare the EMA rule with and without the oscillator and avoid labeling a daily-chart illustration as evidence of one-minute scalping performance.

## Local evidence and reproducibility

About 5–13s gives the EMA setup; 13–18s identifies the oscillator; 18–27s describes the short trigger; 27–36s describes the oscillator exit and a mirrored long concept. The contact sheet records the daily chart label, transitional input dialog, and highlighted script name.

Reviewed using: manual synthesis of full machine transcript, page caption, and direct inspection of all eight timestamped frame samples.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
