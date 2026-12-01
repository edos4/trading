# Signal Sniper visible settings: ATR 3/2 and a length-50 zero-lag average

Source: [Tuấn Mê Trây.](https://www.facebook.com/share/r/19pCWQ1Urk/). Downloaded duration: 12.033 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The silent recording opens Signal Sniper settings and then circles historical long/short labels around a plotted line. The settings panel contains both ATR-based signal controls and a zero-lag moving-average section. The code and author are not supplied, so the title alone does not identify a fully reproducible implementation.

## Configuration readable in the final panel

The later settings frame shows ATR period 3 and multiplier 2; buy/sell labels and use-close-price-for-extremums are enabled. The zero-lag average length is 50, offset 0, and source close. Enable Safe Mode is checked in that later frame. An earlier transitional frame shows ATR 1 and safe mode unchecked, so those earlier values should not replace the later choices.

## How to reproduce the established portion

1. Obtain the exact script/version rather than another tool with the same generic name.
2. Apply the final visible inputs and record all other defaults.
3. Capture long/short labels sequentially and determine their actual availability.
4. Decide whether a label opens a new position, closes the opposite one, or only alerts the user.
5. Define protective stops, objectives, size, and expiry independently; the video does not supply them.

## What the display cannot establish

Safe mode is a UI label whose behavior needs code/documentation; it is not proof that a trade cannot lose or that every signal is nonrepainting. Similarly, zero lag is a tool name/description, not evidence that the plotted signal predicts the future. The source does not establish instrument, timeframe, historical revisions, execution model, or measured results.

## How to evaluate it

Freeze the implementation and settings, inspect live-versus-completed-bar behavior, and test every eligible label on later data with costs. Include whipsaws, delayed reversals, and cases that never reach a desired target. Circled historical turns are selected examples and do not demonstrate a complete account return.

## Local evidence and reproducibility

Around 2s shows transitional inputs; around 3–4s shows the later ATR 3 and enabled safe-mode configuration; the remaining frames circle long and short examples.

Reviewed using: manual inspection of all eight configuration/chart samples; no useful narration or method-specific caption was available.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
