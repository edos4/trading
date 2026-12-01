# Bullish RSI divergence with an illustrated resistance target

Source: [Trading Mode](https://www.facebook.com/share/r/1DyxkyZmdA/). Downloaded duration: 15.349 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The animation pairs a lower price low with a higher RSI low and labels it bullish divergence. A long-position overlay is placed near the second low, with a target at an earlier horizontal high. The generic fear-and-greed caption does not describe these rules; the visual sequence is the source for this writeup.

## How to reproduce the observable setup

1. Plot price and RSI for the same instrument and timeframe. Neither the timeframe nor the RSI period is stated clearly in the source, so do not automatically attribute a common default to the author.
2. Pair two identifiable price lows and the corresponding RSI observations. The price slopes downward while the RSI lows slope upward.
3. Mark the prior horizontal resistance area shown above price.
4. Treat the divergence as a potential warning and define a separate confirmation before an actual long. The animation shows an entry area but does not specify a causal trigger or order timing.
5. The visible overlay places invalidation beneath the lower-price-low area and the objective at the prior high. Exact buffers and sizing are not supplied.

## Why pivot timing matters

Additional implementation choices must specify how lows are selected and how RSI points are matched to them. A swing requiring bars on both sides becomes known only after those later bars occur. A study that draws the line using a future-confirmed low and enters at that low uses information it did not yet have. Record the first time both pivots and the divergence can actually be recognized, then apply the independently frozen entry rule.

## Missing settings, failure modes, and evaluation

The RSI formula and initialization, period, source price, minimum separation, allowable oscillator mismatch, divergence size, trigger, stop buffer, target tolerance, risk fraction, and expiry are open. Price can make repeated lower lows while momentum becomes less negative, so bullish divergence does not require an immediate reversal. The earlier high may also be too distant to be reached before invalidation or expiry. Compare the same base reversal entry with and without divergence on later data, include all failed examples and costs, and evaluate reward sizes rather than win rate alone. The final target-hit animation is an example, not a measured performance claim.

## Local evidence and reproducibility

Around 2–5s the opposing price and RSI slopes are drawn; 6–9s adds resistance and the long overlay; 11–15s reveals the favorable recovery and explicitly labels bullish RSI divergence.

Reviewed using: manual inspection of all eight timestamped visual samples; page caption is generic trading psychology and does not describe the actual animation.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
