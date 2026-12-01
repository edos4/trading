# First five-minute candle range, one-minute displacement, gap retest, and engulfing confirmation

Source: [Robert Mitchell](https://www.facebook.com/share/r/1E6kS4y3Vr/). Downloaded duration: 85.402 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source uses the first five-minute candle after the example 09:30 opening time as a reference range, then moves to one-minute analysis. It requires a displacement-style boundary break that creates a three-bar fair-value gap, followed by a retest and engulfing confirmation. The stated objective is 3R. The video's claims of working every day and extensive testing are unsupported by a supplied complete sample.

## How to reproduce the sequence

1. After the example opening candle completes, freeze its high and low. The narration gives 09:30 but does not fully establish instrument/calendar details, so use the actual intended regular session.
2. Switch to one-minute bars and wait for price to break a boundary with the stated gap-producing displacement. A wick or ordinary close alone is explicitly insufficient.
3. Require the three-bar outer-wick gap to be established; the third candle must exist before the condition is known.
4. Wait for price to return into that gap and then form the described engulfing candle.
5. After the engulfing candle completes, make the trade eligible under an executable later-price rule and use a 3R objective relative to the chosen protective stop.

## The major omission

The narration does not specify a protective-stop formula. The illustrated short-position overlay places risk above the retest/engulfing candle cluster and shows $1,000 planned risk versus $3,000 reward. That supplies the pictured side of invalidation, but not an exact choice of wick, gap edge, or buffer for every setup. A reproducible 3R target still requires a declared entry and stop. The source also leaves the exact engulfing body/range convention, gap minimum, retest depth, signal expiry, attempt limit, position size, and market-data source open. A statement that winning trades make three times losing trades is a planned payoff structure, not an established outcome after gaps, costs, and partial execution.

## Failure modes and evaluation

The displacement can fail, a retest can cross the gap, or confirmation can arrive after room to the objective is reduced. Build the opening range only after its candle closes, use completed one-minute conditions, and never fill retrospectively at a confirming close merely because the close is visible. Test every eligible opening event on later data, include unfilled retests and false breaks, and compare the gap-plus-engulfing filter with a simpler opening-range break. Costs and realistic stop behavior are especially relevant on one-minute bars.

## Local evidence and reproducibility

About 18–34s defines the opening range; 34–62s requires displacement and the gap; 62–77s requires retest/engulfing and states 3R; the original position drawing places the stop above the engulfing/retest cluster, while an exact buffer/formula is not supplied.

Reviewed using: manual synthesis of complete machine transcript and timestamped recognized chart text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
