# Linear Regression Candles plus UT Bot: a downtrend-filtered short recipe

Source: [TRADING CHART](https://www.facebook.com/share/r/18kuguxpaK/). Downloaded duration: 27.585 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The reel combines Linear Regression Candles with UT Bot Alerts and says to restrict shorts to a downtrend. It supplies more input detail than exit detail, and one ATR value differs between spoken instruction and the visible input field.

## How to use or reproduce the lesson

1. Add Linear Regression Candles. Set signal smoothing to 7; the inspected frame also shows Simple MA enabled, Lin Reg enabled, and regression length 11.
2. Add UT Bot Alerts. Key value is 2. The narration says ATR period 1, while inspected settings frames around 15.7–17s show 11 selected in the field. Record this conflict and verify the intended final value before implementing.
3. The Signals from Heikin Ashi Candles option is unchecked in the shown settings.
4. Use a sell signal only with a separately defined downward market context.
5. The narration puts the short stop at the recent swing high; it does not give a full target or sizing rule.

## Missing rules and limitations

Do not borrow the later thirty-minute Heikin-Ashi recipe from another reel without labeling it a separate variant. This clip does not fix timeframe, instrument, trend algorithm, whether a regression-candle close is required, entry timing, stop buffer, or exit. A pair of generated overlays does not establish profitability.


## Local evidence and reproducibility

8–18s names the tools and inputs; 22–27s gives the downtrend restriction and swing-high stop. Original settings frames and an extra frame at 17s were inspected.

Reviewed using: manual comparison of the full short transcript and original settings frames.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
