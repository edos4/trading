# Integration plan: Prior-day box theory and an AI-generated candle-and-volume overlay

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `c70287ac838deacb8c1e7a04c2bb06a73eee57f479ea5faf46337586d9c1dabd`.

## Experiment overview

The tutorial overlays yesterday’s daily range on a 15-minute CME S&P 500 E-mini futures chart. A purple box runs from yesterday’s low to its high, with a dashed midpoint. Yesterday’s completed candle and today’s developing daily candle appear side by side at the right. Triangles mark candidate reversals. The presenter applies additional session and midpoint checks to select trades.

## Rules and inputs

15-minute US cash-session OHLCV and the prior completed daily candle. Develop today’s candle from the available intraday bars. The traded symbol and cash session are replay inputs. The example chart uses CME futures.

## Custom implementation

The local Pine file is a third reference, titled *Daily Range Reversal Strategy v4* and written in Pine v6. Its observations use outer quarters, volume strictly above one SMA20, the signed lower wick, a 0.2 opposing-wick ratio, and three-bar reversals. A bullish three-bar reversal needs the previous low below the low two bars ago and the current close above the previous high. The bearish test reverses highs and lows. This version has no signal cooldown. The Python trade books use the earlier demonstrated engulfing/2× volume rules and measure the lower wick as a positive length to implement the spoken hammer. They also require an inside open, an earlier confirmed midpoint visit, and a signal close and entry fill on the appropriate side of the midpoint. They model a stop 0.1% beyond the signal wick and run midpoint and 2R targets separately. [Supplied Pine v4 indicator](../../core/independent_experiments/exp_110_daily_range_reversal.pine) [Python implementation](../../core/independent_experiments/exp_110_prior_day_box.py)

## Data handling

Separate the prior completed daily candle from the developing session OHLC. Use intraday volumes for the SMA, including the signal bar. Keep prior-range levels fixed throughout that session and distinguish a triangle, an eligible setup, an unfilled order and a filled trade.

## Results and validation

A supplied-Pine three-bar observation can plot without opening a tutorial trade. Check the strict volume boundary, cooldown after either signal, midpoint visit before the signal bar, and the two alternative targets. Compare the filters with the 1:40 editor and 2:01 settings. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The first on-screen script, closing editor/chat and supplied v4 indicator are distinct artifacts. A plotted v4 triangle can occur without a tutorial trade. Stop buffer, sizing and execution come from the replay.
