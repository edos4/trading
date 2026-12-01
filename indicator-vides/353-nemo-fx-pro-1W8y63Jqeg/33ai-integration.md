# Integration plan: 20/50/100 EMA alignment with illustrated bullish pullback entries

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `efe5858789ca9583d2a5c673a94e07c560d3fe1973e8a9ac572a40c315fc4ed1`.

## Experiment overview

Nemo FX Pro presents three exponential moving averages: green 20 EMA, purple 50 EMA and cyan 100 EMA. Its explicit bullish alignment is 20 above 50, with both above 100. A stylized uptrend shows three BUY callouts during pullbacks into the moving-average region, rather than providing an oscillator or a separate short setup. The footer recommends higher timeframes starting from one hour. The first buy appears early in the developing alignment, while later circles occur after the averages have visibly separated.

## Rules and inputs

US 1h or 4h OHLC bars. The baseline prefers eligible hourly history and can fall back to complete 4h bars. The 4h preset selects 4h explicitly. Retain pre-start closes for the EMA seed and prior ordering.

## Custom implementation

The 353 module uses completed 1h closes by default and supports 4h. It seeds the three EMAs from the first close. After 100 bars, it requires strict bullish ordering on the prior and current bar, a low below the previous close and inside the inclusive EMA50–EMA20 band, and a bullish candle closing strictly above EMA20. It acts on a fresh qualifying bar. One research book exits on lost alignment or a close below EMA50, the other on lost alignment or a close below EMA20. Both cap holding at 20 sessions. The three printed BUY labels have no such numeric trigger or exits attached to them. [Python implementation](../../core/independent_experiments/exp_353_ema_pullback.py)

## Data handling

Seed the averages from available pre-start history, check prior and current alignment, and record the actual interval used. Distinguish the signal candle from the later fill. Verify that overlapping EMAs, excessive penetration, or a close on EMA20 do not qualify.

## Results and validation

A bullish alignment alone produces no research entry. Compare a pullback reaching EMA20, one piercing EMA50, and two distinct qualifying pullbacks within the same uptrend. Keep research markers distinct from the three original callouts. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

The clip provides qualitative pullbacks and bullish order on timeframes from 1h. It supplies no exact rejection candle, permissible penetration, exit or position size.
