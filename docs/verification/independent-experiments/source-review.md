# Independent experiment source review

Reviewed November 25, 2026. Folder keys are the exact archive paths relative to `indicator-vides/`. In the rule ledger, each timestamp refers to the video in that rule’s own folder. Frame numbers refer to that folder’s `frames/index.json`. The symbols and checks below are implementation targets.

| Folder | Video SHA-256 | Writeup SHA-256 | Demonstrated interval and instrument |
| --- | --- | --- | --- |
| `406-qwerty-pi-research-1HHCmscLAJ` | `668bb518c9f1d1e98a075cab3fc36bcfece7cc83b3c6d2e5aef1d3c1dceb1993` | `723856258dcb727f6069b88a9a6a5df9cc6e0e11208efb818b8a20a0d891b8d1` | Poster with unspecified interval and instrument. Daily is the experiment default. |
| `110-luxalgo-1GkW5e6otC` | `9f6faeeb9a8816c0c6cf3b02588ce2877a10c976d917f5dc2b4a5d84d567fb9c` | `f7c9e62cb35acb1be58302be0b54bef6f45d8e369feeecf7319a41718ff78f29` | 15m and daily, CME S&P 500 E-mini futures, extended session in the example. |
| `056-trade-empire-19ovVRNftK` | `55ae753d464464ccd27507828891b80a04308b156148e1f5f8de62a3a56427bf` | `b5069b6991f8468514cfb11bd82d82d3121c7020a3d7b9b3d3e44769f0039b98` | 4h EUR/USD with 1h confluence. |
| `145-trade-empire-1NmDLGezkV` | `0491eef6da2e2495e74b58d753f0745ebf3950d7b4a5031e577ce4275f41c341` | `9a5b8633527c4d7a71e9904181d4ac897e0fb4591a4a04d4271d9cf7355de1ae` | 4h EUR/USD with 1h confluence. |
| `353-nemo-fx-pro-1W8y63Jqeg` | `f56173e60538c3fef7924e2db5211649ed11f12ba5b6ac1aa2a413a89cf359e5` | `13a4d932d60a0a07edd4f48287e3e9d9af8c8f7e70c39b3f0d41dd58a2b4295b` | Poster recommends 1h and higher. Instrument unspecified. |
| `048-the-xau-cartel-1E25NS4grY` | `85ff8a81454f8105098fe1c133c39d1c23cb7dd0cbe9c8887fb19ec189fdaf4b` | `37927be228fa5e3501801c29a8775edc3dd77605b5a90909e12c0d9997054ad5` | Illustrative gold lesson with 4h or 1h formation and 15m timing. The diagrams are examples. |

All six video byte digests match `source.json`. Both the writeup and integration-plan file byte digests match `core/experiments/sources.json` and `core/experiments/reviewed_sources.json` at `11adbf4`.

## Rule ledger

| Rule ID | Label and reference | Observation | Planned symbol and check |
| --- | --- | --- | --- |
| 406.cross | Verified, frame 00 | 10/50, 8/21 and 20/50 enter on the fast up-cross and leave on the down-cross. 10/50 also supplies the lower-left exit. | Panel decisions. Prior equality, both cross directions and lower-left exit while still above EMA100. |
| 406.entry.or | Verified, frame 00, lower left | Literal OR with price above EMA100. | Lower-left entry on a bar with no fresh cross. |
| 406.execution | Execution convention, writeup “How to use or reproduce it” | Close seed, common warmup, one long per book and next-open fills. | Replay suppression, pending last-bar signal and isolated books. |
| 406.poster | Verified, frame 00 | Dark 2×2 grid. Top left blue/yellow, top right white/pale yellow, bottom left blue/yellow/red, bottom right red/yellow. Green/red candles and ENTRY/EXIT. | Ordered panels, palette, legends and book-specific markers. |
| 110.sequence | Verified, 148–159s and “How to reproduce the illustrated method” | Previous completed H/L/50%, open inside, midpoint before a later same-session edge. | Session state. Reversed order, same-bar ambiguity, session reset and partial developing OHLC. |
| 110.edges | Verified, frame 19 lines 24–27, 54–55 | Low ≤ L+25% range or high ≥ H−25% range. | Edge equality and directed qualification. |
| 110.volume.demo | Verified, frames 19/23 | Current volume strictly above 2× current-inclusive SMA20. Cooldown skips indices less than three bars after either signal. | Volume 190 and 191 following 19 volumes of 90. Test the second and third bars after a signal. |
| 110.candles | Verified, frame 19 lines 37–47, 54–55 | Directed engulfing with inclusive body edges. Dominant wick > 2× body, other wick < 0.3× dominant. | Both engulf directions and strict ratio boundaries. |
| 110.wick.sign | Unresolved, frames 19/33 line 39/40 | Editor subtracts `math.min(open, close)` from `low`. A positive wick length uses the reverse subtraction. The native specification uses the positive geometric length and records the discrepancy. | Hammer and star fixtures distinguish positive wick length from the displayed signed subtraction. |
| 110.editor | Unresolved, frame 33 | Later 35% and 1.2× inputs with close-based thresholds. Chat requests engulf-only while visible code still includes hammer/star. | Demonstrated configuration stays at 25% and 2× with wick-based edge tests. |
| 110.target | Alternative and Unresolved, frame 28 and “How to reproduce the illustrated method” | Midpoint or 2R. The example shows risk/reward without a generally defined stop distance. | Midpoint priced from prior day. 2R and risk rectangle require known levels. |
| 110.overlay | Verified, frames 19/23/28/30 | Purple range and dotted midpoint, paired right-hand daily candles, teal/red direction glyphs. Inputs show 20-bar offset and 30-bar width. Script colors are #9c27b0, #089981 and #f23645. | Chart with timestamped Box and developing candle history, signal and midpoint anchors. |
| 056.formula | Verified, 115.95–117.78s | SMA(close, length), two-argument stdev, raw zero fallback, EMA3 and first difference. | Population raw 7 on 49 closes of 100 then 110, flat zero and readiness separate from the pre-lookback fallback. |
| 056.applications | Verified and Unresolved, “Application 1: mean reversion” and “Applications 2 and 3” | Reversion beyond ±2 with contrary momentum, adverse boundary near ±2.5 and zero Z objective. Lower-low price/higher-low Z is called bearish. Trend above +1 with positive momentum and separate completed 1h/4h extremes. | Separate observations, Z crossings, confluence without partial bars. Pivot timing, regime selection, sustained bar count and priced exit remain open. |
| 056.presets | Alternative, “Baseline and market-specific settings stated” | Baseline 50/3/±2. Major FX 60/3/±1.8, crypto 30/±2.5, gold 40/±2, SPY/QQQ 50/±1.6. Smoothing carryover is a convention. | Actual preset in result. |
| 056.panes | Verified, frames 07/16 | Upper candles, lower signed Z line and momentum columns, dashed zero and extreme bands. Table has Metric, Value, Trend, Change. | Independent oscillator scales, synchronized time and table values at selection. |
| 145.formula | Verified, 115.94–117.78s | This recording confirms the same rolling formula, population deviation, fallback, EMA3 and first difference. | Same numeric features when settings match. An edit to 145 configuration leaves 056 unchanged. |
| 145.applications | Verified and Unresolved, “How to use or reproduce the lesson” and “Missing rules and limitations” | Distinct reversion, divergence, trend and 1h/4h alignment. The lower-low/higher-Z-low labeling contradiction recurs. | Completed-bar tests and scoped limitations for pivot timing, trend exit, Z-to-price execution and sizing. |
| 145.presets | Alternative, “Formula and alternative presets” | Same named 50/3 baseline and four market suggestions, independently evidenced. | Preserve the selected 145 preset and its own digest. |
| 145.panes | Verified, frames 07/15/24 | Price and oscillator panes and four-column table. At 252.95s, Z value 1.08, change −0.02, momentum −0.02, change +0.15. Trend glyphs follow each row’s signed value. | Table direction follows value independently of change. Two-pane guides require known anchor times. |
| 353.alignment | Verified, frame 00 | EMA20 > EMA50 > EMA100. Interval from 1h. | Strict equality checks at each boundary and continuing alignment. |
| 353.chart | Verified, frame 00 | Black, yellow up/white down candles, green/purple/cyan lines and small gold circled BUY examples. | Three labeled curves and reference BUY anchors available through source view. |
| 353.trigger | Unresolved and Execution convention, “Missing rules and evidence limits” | Rejection, tolerated penetration, price source and exit unspecified. Close-based EMA is an experiment setting. | Alignment as measurement with unavailable trade metrics. |
| 048.geometry | Verified, frames 04/10 and 140.50s | Strict non-overlap of outer wicks. Zone, halfway reference and later return. | 100–104 with midpoint 102 known at candle 3 close, equality miss, bearish mirror and untouched zone. |
| 048.flip | Verified, 68s, frame 14 and 140.50s | Red bearish gap. A close through the far side flips the zone. The pictured inverse support is teal. | Invalidation, inverse zone and later contact recorded as distinct events. |
| 048.entry | Alternative and Unresolved, frames 19/21 and 140.50s | 4h or 1h gap. Midpoint limit or 15m rejection. Exact rejection is unspecified. | Earlier/same-close 15m bar cannot qualify as a retest. A qualifying later touch records geometry. |
| 048.context | Verified and Unresolved, frame 17 | Displacement, break of structure after sweep, freshness and trend alignment. Thresholds, lookbacks and trend method unspecified. | Show available observations and preserve unknown sweep/BOS anchors. |
| 048.stop | Unresolved, frame 21 and 140.50s | Below candle 1 versus beyond gap. Buffer and recent-high selection missing. | Distinct references 97 and 100, with no computed stop, order or priced result. |
| 048.chart | Verified, frames 04/10/14/17/21 | Gold 1–3, purple imbalance, dashed gold 50%, retest ring, red bearish and teal inverse zone. Risk red and target green when anchored. | Use actual bars and timestamped zones/markers. |

## Legacy daily baseline

The branches in `core/experiments/adapters.py` at `11adbf4` supply the following versioned daily behavior. `seeds.py` specializes those branches into daily editable code, while `revision_replay.py` evaluates the saved bundle with its pinned daily contract.

| ID | Existing daily definition |
| --- | --- |
| 406 | EMA crossover and literal OR, variable per-panel warmup, legacy order 10/50, 8/21, 20/50, OR. |
| 110 | Inside open and midpoint on one session, rejection at the original edge on the following session, prior 20-day volume with inclusive 2× threshold, edge stop and midpoint target. |
| 056 / 145 | Daily 50-bar sample deviation, EMA3, three closes and prior completed weekly trend context, one-neighbor pivots, Z exits and 20-session cap. |
| 353 | Consecutive ordering, low inside 20–50 zone, green close over EMA20 and 20-session cap. |
| 048 | Bullish gap after a recovered five-bar sweep, structure and rising EMA20. Midpoint touch and recovery, candle-1 stop and trailing 20-bar high. |
| 184 | Separate daily bullish/bearish midpoint recovery and far-edge invalidation policy. |

`.venv/bin/pytest -q core/test_experiments.py core/test_experiments_audit.py core/test_experiment_revision_replay.py` passed 120 tests before native changes.
