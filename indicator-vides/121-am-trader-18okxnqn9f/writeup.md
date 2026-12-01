# Four gold frameworks: sweeps, RSI divergence, trendline continuation, and trendline reversal

Source: [AM Trader](https://www.facebook.com/share/v/18okxnqn9f/). Downloaded duration: 1118.667 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

AM Trader presents four related gold frameworks, generally executing on five-minute charts with hourly context. They share a wait-for-confirmation approach and an objective at the next meaningful level, requiring at least 2:1 reward/risk. The examples use discretionary structure and zones rather than a full mechanical algorithm.

## How to reproduce the illustrated method

1. Sweep method: mark repeatedly tested support/resistance. At resistance, require a break above and close back below; check hourly bearish context, then use the reclaim candle close for the illustrated short, with the stop above its wick and target at the next level. Mirror the setup at support. The long example says below support for the stop, which still needs a precise boundary.
2. RSI divergence: compare lower PRICE-BODY lows with higher RSI lows for bullish divergence, or higher body highs with lower RSI highs for bearish divergence. Check hourly context and wait for an engulfing/rejection close. The bullish example stops below the engulfing bar and targets next resistance.
3. Enhanced divergence: combine a known level, a sweep/reclaim, and RSI divergence, then verify higher-timeframe context. The short enters on the close back under resistance, stop above the wick, target lower support.
4. Trendline continuation: draw a zone through multiple major touches, wait for an engulfing reclaim or pin-bar rejection, confirm hourly context, then enter on the completed candle with invalidation beyond it.
5. Trendline reversal: require weakening structure or double rejection before a break, then confirm the higher-timeframe picture. The detailed short also uses an hourly broken order block/breaker and bearish engulfing rejection; entry is on the bearish confirmation close, stop beyond its wick, target next support.

## Missing rules and interpretation limits

RSI settings, exact pivot matching, divergence lookback, engulfing geometry, trendline width, buffers, and size are not fully specified. The instruction to use bodies for divergence should not be silently replaced by wick extremes. Higher-timeframe ranging examples are accepted when a relevant range boundary rejects, so the filter is broader than a simple same-direction trend-only rule. Sweeps do not prove deliberate institutional manipulation.

## Timeframe map and research procedure

The final map pairs 5m/15m execution with hourly context, hourly execution with daily, four-hour execution with weekly, and daily execution with monthly. These are alternative workflows. Use only completed higher-timeframe information at a lower-timeframe decision. Evaluate each of the four methods separately before combining them; mixing every discretionary filter makes it impossible to attribute performance. A fixed 2R target and a next-level objective are compatible only when that objective is far enough away under the selected entry and stop.


## Local evidence and reproducibility

24–250s sweeps; 253–492s divergence and the enhanced variant; 496–776s trendline construction/continuation; 779–1028s reversal and the breaker example; 1036–1100s top-down timeframe suggestions.

Reviewed using: manual synthesis of the complete machine transcript, saved caption, and timestamped chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
