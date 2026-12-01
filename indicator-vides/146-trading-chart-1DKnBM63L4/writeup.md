# Thirty-minute Heikin-Ashi UT Bot signals with a regression signal-line stop

Source: [TRADING CHART](https://www.facebook.com/share/r/1DKnBM63L4/). Downloaded duration: 29.566 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The reel proposes a thirty-minute Heikin-Ashi chart with UT Bot Alerts and Linear Regression Candles. It says to follow the buy/sell signals and put stops at the black line. The headline’s 97% success claim is not supported by a full result history.

## How to use or reproduce the lesson

1. Set interval to 30 minutes and chart type to Heikin-Ashi.
2. Add UT Bot Alerts with key value 2 and ATR period 1; the shown internal Heikin-Ashi-signal checkbox is unchecked.
3. Add Linear Regression Candles. The inspected Style panel hides the colored regression candles and keeps the black Plot/signal line visible. Numerical regression inputs are not established.
4. Read UT buy/sell signals in this displayed context.
5. The source places stops at the black line, but does not say whether that is an initial fixed price or a trailing value. Declare that distinction, entry timing, and a target policy separately.

## Missing rules and limitations

Heikin-Ashi prices are transformed chart values; they are not automatically executable OHLC prices. Evaluate fills against the underlying real market series. No reliable support for 97%, no complete stop-update rule, no profit-taking rule, instrument, or sizing is supplied. Do not silently copy numeric regression settings from a different reel.


## Local evidence and reproducibility

6–13s chart setup; 15–21s tools/settings; 23–29s signals/black-line stops. Original UT and regression-style frames were inspected.

Reviewed using: manual reading of the short transcript and direct inspection of original setting frames.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
