# Integration plan: Four EMA crossover reference cards, including a literal OR rule

Source: [writeup.md](writeup.md). Source snapshot SHA-256: `db64a0218607c60ecf94bd0383e3938d37cc374f5e4338cf71b8fe02a5384477`.

## Experiment overview

QwertyPi’s silent four-panel reference compares EMA rules. The 10/50 panel enters when 10 EMA crosses above 50 EMA and exits on a cross below. The 8/21 panel does the same with 8 and 21. The 20/50 panel likewise uses 20 crossing 50. The 10/50/100 panel is materially different: its printed entry is a 10 above 50 cross OR price trading above 100 EMA; its exit remains 10 crossing below 50. The caption mentions 8/21 and 20/50 and adds no timing rule for the price-above-100 branch.

In poster order (left to right, top to bottom), the fast/slow curves are blue/yellow (10/50), white/pale yellow (8/21), blue/yellow/red (10/50/100), and red/yellow (20/50). Each card illustrates its own long entry and exit. The arrows mark examples on schematic candles.

## Rules and inputs

Completed daily closes, with the same history and warm-up for each book. The poster omits its instrument, bar interval and EMA seed.

## Custom implementation

The custom code evaluates the four cards independently on daily closes in the US and PH. It seeds each EMA at the first close and allows 501 prior bars before a decision. A cross up requires the previous fast EMA to be at or below the slow EMA and the current fast EMA to be strictly above it. The exit reverses those inequalities. The lower-left book can enter with no new cross while the close is above EMA100, including after an earlier exit. The replay suppresses repeat entries while long and uses a subsequent open for fills. A fifth research book requires both the up-cross and a close above EMA100. The poster contains four cards. [Python implementation](../../core/independent_experiments/exp_406_ema_panels.py)

## Data handling

Use the same history and date range for each book. Record the two OR operands independently and retain the close decision and subsequent fill times. This allows a price-above-100 re-entry to be distinguished from a new 10/50 cross.

## Results and validation

Compare the lower-left book with the plain 10/50 and the additional AND book on a close above EMA100 without an up-cross. Check that a down-cross can still exit the OR book. The four chart panels are in poster order. [Replay fixtures and checks](../../core/test_independent_experiments.py)

## Gaps and assumptions

Position handling, price source, daily timing and warm-up are replay conventions. The poster supplies crossover exits and no protective stop or risk budget.
