# Fair-value-gap selection and three distinct entry strategies

Source: [Cy forex 5](https://www.facebook.com/share/v/1LwHpPwfy9/). Downloaded duration: 684.145 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

This eleven-minute tutorial defines a three-bar gap, proposes five quality filters, and then describes inversion, Fibonacci-confluence, and higher/lower-timeframe confirmation variants. These are distinct strategy branches with different triggers; they should not be merged into one rule that claims whichever entry looked best afterward. The repeated profitability and high-win-rate assertions are unsupported by a complete dataset or trade ledger.

## Gap geometry and five selection filters

For a bullish example, compare the first bar's high with the third bar's low and box the interval when the former is lower. The bearish mirror compares the first bar's low with the third bar's high. A large middle candle alone is insufficient. This geometry does not prove that no trades occurred through the middle candle's range.

The proposed filters are: use a gap before its first retest; reject the original bullish interpretation after a close through its lower boundary, with the bearish mirror separately defined; prefer relatively larger gaps when several exist; prefer bullish candidates in the lower half of the selected advance and bearish candidates in the upper half of a decline; avoid a nearby opposing major reference; and favor a gap associated with a break of structure. The video calls this five filters because freshness and invalidation are discussed together.

To divide the selected move, the source visibly uses TradingView’s Gann Box drawing with price levels 0, 0.5, and 1 (the settings dialog is readable around 234s). The practical feature is the midpoint; the speech recognition renders the tool name inconsistently. The source gives no minimum gap size, near-level distance, or formal swing algorithm.

## Baseline midpoint entry

After choosing a gap, calculate its midpoint and wait for a return there. The source places invalidation at a break of the gap. This is a location-based entry description; exact order type, buffer, and candle-close convention remain open. If a resting limit is selected, it must already exist before the touch. If a closing-bar confirmation is required, it cannot also be assumed filled retrospectively at an earlier touch.

## Strategy 1: inversion after the original gap fails

1. Identify a gap whose original directional support/resistance interpretation has been broken.
2. Wait for a return toward that same area from the opposite side.
3. For the shown failed bullish gap, evaluate a short as the area is retested as resistance.
4. Put invalidation above the gap and use an objective twice the entry-to-stop distance.
5. The speaker treats the inversion as a one-use opportunity and discards repeatedly traversed versions. The exact definition of broken, retest confirmation, and maximum waiting time needs an independent rule.

## Strategy 2: gap near a 61.8% retracement

1. Mark candidate gaps in a chosen advance.
2. Apply a Fibonacci retracement to that same swing and select the gap closest to the 61.8% level. The anchor direction and displayed percentage convention must be preserved; different chart tools can reverse the labels.
3. Wait for price to return to the selected gap. The bullish example requires the confirming candle to close within or above it.
4. Enter the long only under a declared executable timing convention, put invalidation beneath the gap, and set the stated objective at 2R.
5. Closest is not necessarily overlapping; the source supplies no distance tolerance or tie-break rule.

## Strategy 3: higher-timeframe trend and lower-timeframe momentum

1. On the example four-hour chart, use a 200-period EMA to choose directional eligibility: above it favors bullish gaps and below it bearish gaps.
2. Select a fresh gap in the permitted direction and wait for a return.
3. Move to the example one-hour chart for MACD confirmation. The bearish example waits for a downward cross. The source does not fully specify MACD inputs or whether cross means the signal line or another plotted reference.
4. Use the gap's invalidation area for the stop and an objective of twice the risk.
5. The supplemental table shows these higher/lower pairs: weekly/daily, daily/four-hour, four-hour/one-hour, and one-hour/fifteen-minute. They are source examples, not proof that these combinations are optimal.

## A reproducible research specification

Additional choices must settle indicator sources and warmup, pivot confirmation, gap size, freshness, partial touches, invalidation, nearby-level distance, entry timing, stop buffers, position size, session, and expiry. Keep separate states for fresh original gaps, failed gaps, and eligible inversion retests. Store when every higher-timeframe bar actually completed; do not use its final EMA, MACD, or structure inside earlier lower-timeframe bars. A selected swing high used for discount/premium must already be knowable when the decision is made.

## Failure modes and evaluation

A fresh or large gap can fail, price can leave without reaching its midpoint, and a momentum confirmation can arrive after favorable reward/risk has disappeared. A 2R target defines an intended payoff, not the probability of achieving it. Test each branch separately, compare each added filter against the same base rule, include losses and unfilled orders, and use later data with spread/slippage. The tutorial gives detailed hypotheses but no independently demonstrated universal success rate.

## Local evidence and reproducibility

Approximate chapters: 45–109s geometry; 123–360s quality filters; 369–401s midpoint entry; 410–490s inversion; 492–572s Fibonacci; 574–672s multi-timeframe setup. The timeframe table is directly readable in [supplement-674s.jpg](frames/supplement-674s.jpg).

Reviewed using: manual reading of the complete machine transcript, saved caption, recognized frame text, and direct inspection of an additional frame at 674s containing the timeframe table.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
