# MACD divergence examples on a Nasdaq futures tick chart

Source: [Tactical Data Desk, LLC](https://www.facebook.com/share/r/19sb3Ww6n8/). Downloaded duration: 32.747 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip illustrates regular divergence between price swings and MACD: a higher price high against a lower oscillator high for a bearish warning, and a lower price low against a higher oscillator low for a bullish warning. It promotes a named system, but the demonstrated favorable turns do not reveal all of that system's detection and execution rules.

## How to reproduce the observable analysis

1. Use the same instrument and bar construction when comparing the example. The page references NQ futures, and visible labels indicate a 500-tick chart in sampled frames. A 500-tick bar is not a five-minute bar.
2. Add MACD and record its actual parameters and whether divergence is measured on the line or histogram. The screen includes a 12/26/9-style label, but the speech does not establish the complete formula or proprietary modifications. Treat the observed label as an example setting requiring visual confirmation, not as proof of the full system.
3. Pair two already confirmed price highs with the corresponding oscillator highs. A higher price high with a lower oscillator high is the bearish relationship shown.
4. Pair two confirmed lows for the opposite relationship.
5. Define a separate entry trigger and exit policy. A divergence warning alone does not specify when to enter.

## Rules that cannot be recovered

The clip does not establish swing lookback, oscillator-peak matching tolerance, minimum divergence magnitude, confirmation delay, required VWAP context, order type, stop placement, target calculation, position size, or expiry. Although the caption advertises easy stops and targets, it does not give their formulas. The name of a commercial indicator is not a reproducible specification.

## How to research it without hindsight

Additional implementation choices: select a causal pivot algorithm and wait until each pivot is confirmed; align oscillator observations to those price swings using a frozen rule. Do not backdate a signal to an extreme discovered only after subsequent bars. Track every divergence, including repeated bearish warnings during a continuing uptrend. Compare a fixed base reversal trigger with and without divergence on later data. Include fees, tick size, contract multiplier, spread, and slippage. A tick-bar dataset needs the underlying trade sequence or an equivalent historical construction; daily or minute OHLC cannot recreate it exactly. The advertised point moves are neither guaranteed attainable fills nor a full net-performance record.

## Local evidence and reproducibility

About 0–14s contrasts bearish and bullish divergence; 14–21s adds another bearish example; later frames display favorable point excursions and system branding. The screen-text record retains the tick-chart and MACD labels, including recognition uncertainty.

Reviewed using: manual synthesis of the full machine transcript, page text, and timestamped recognized chart labels.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
