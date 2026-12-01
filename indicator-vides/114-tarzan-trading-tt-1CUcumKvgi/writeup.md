# 200 EMA context, zero-side MACD crosses, and a later 20 EMA confirmation

Source: [Tarzan Trading TT](https://www.facebook.com/share/v/1CUcumKvgi/). Downloaded duration: 357.48 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Tarzan Trading TT combines directional structure and a 200 EMA with MACD crosses. It then adds a 20 EMA close filter after the initial examples. A long cross must occur below MACD’s zero line, while a short cross must occur above it; a cross anywhere on the pane is not enough.

## How to reproduce the illustrated method

1. Confirm bullish HH/HL structure with the 200 EMA direction/price context for longs; use the bearish mirror for shorts.
2. Add MACD, described as default settings.
3. For a long, require the MACD line to cross above its signal while the cross occurs below zero. Reject the source’s above-zero long-cross examples. Place the example stop below the swing low and target 2R.
4. For a short, require a bearish MACD/signal cross above zero in bearish context, with the stop above the swing high and a 2R objective.
5. In the final refined branch, also require a candle close through the 20 EMA in the intended direction; the narrated short closes below it. Keep this refinement separate when evaluating earlier examples.

## Missing rules and interpretation limits

The narrator incorrectly describes the two plotted MACD curves as the fast 12-period and slow 26-period moving averages themselves. MACD is the fast-minus-slow average, and the signal is an average of MACD. The clip does not fully pin all implementation inputs, timeframe, stop buffer, or size. Its claim that the added filter removes 80% of bad trades is not demonstrated.

## Calculation clarification

The correction follows the primary [TradingView MACD documentation](https://www.tradingview.com/support/solutions/43000502344-moving-average-convergence-divergence-macd-indicator/). Preserve the actual script settings rather than implementing the narrator’s mistaken two-moving-average definition. Trigger on completed crosses and separately test the later 20 EMA condition.


## Local evidence and reproducibility

The six-minute lesson progresses from structure/200 EMA to zero-side crosses, worked trades, and the final 20 EMA addition.

Reviewed using: manual synthesis of the complete machine transcript, saved caption, and timestamped chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
