# Step Channel Momentum Trend: pivot midpoint, ATR bands, and sustained color states

Source: [Trade Empire](https://www.facebook.com/share/v/1A14HuVYRn/). Downloaded duration: 290.806 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The source demonstrates Step Channel Momentum Trend by ChartPrime, using a fifteen-minute GBP/JPY example. A step-like center based on confirmed pivot high/low information is surrounded by ATR-based bands. Price beyond the upper band is shown green, beneath the lower band red, and between them orange. These colors describe a calculated state, not direct observation of future momentum.

## Baseline setup and proposed presets

The general inputs are pivot length 10, ATR period 200, and multiplier 0.6. Body, wick, and border coloring are enabled, along with a current-state label. Later presets are scalping on one- to five-minute charts with pivot 5, ATR 100, multiplier 0.4; daily swing analysis with pivot 20, ATR 300, multiplier 0.8; major FX pivot 12/multiplier 0.5; crypto pivot 8/multiplier 0.3; and stocks pivot 15/multiplier 0.7. The source does not restate an ATR period for every asset row. All are source suggestions, not verified optimum settings.

## How to follow the demonstrated state logic

1. Wait for price to move beyond a band and generate the corresponding color.
2. Do not enter on the first colored candle in the main example; the speaker waits for two or three consecutive green candles for a long or red candles for a short. Choosing exactly two versus three is an unresolved implementation setting.
3. Treat the structural center as a contextual support/resistance reference rather than a fully stated initial stop.
4. For longs, the first orange after green is described as a reason to take profit or tighten risk; a red transition is described as an immediate exit.
5. For shorts, orange after red warns of fading movement. The source does not fully specify the symmetric opposite-color rule, trailing distance, or initial protective stop.

## Why confirmed pivots do not eliminate lag

The described midpoint averages the latest confirmed high and low. A confirmed pivot generally needs later observations under its chosen rule, so the claim of eliminating lag entirely is not established. The actual availability time matters more than where the line is visually drawn. The code shown around 249s explicitly calculates `avg = math.avg(p_h, p_l)`, `atr = ta.atr(100) * mult`, `upper = avg + atr`, and `lower = avg - atr`. This corroborates the band formula and the narrated scalping ATR period of 100; it does not establish that the separate 200/300-period presets were actually applied. The visible `label.new(bar_index-len, ...)` also places pivot labels on earlier bars, so their display position is not their detection time. The complete pivot/state code is still needed to reproduce every colored candle.

## Missing rules and evaluation

Entry timing, choice of two/three bars, first stop, sizing, orange-state action, trail calculation, costs, and expiry remain open. Near a boundary, colors can alternate and produce repeated poor entries; wider bands can delay a move and narrower ones can increase churn. Freeze the version and parameters, record states as known on each completed bar, and test sustained-state entries with realistic later-price fills. Compare presets on genuinely later data rather than calling the most attractive historical coloring accurate. The claim of testing over 500 indicators is not a supplied reproducible comparison.

## Local evidence and reproducibility

About 25–79s explains the indicator; 98–144s gives baseline inputs; 147–181s gives sustained-state entries; 191–216s discusses exits; 236–290s lists presets.

Reviewed using: manual reading of the complete machine transcript and timestamped recognized screen text; exact script implementation was not audited.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
