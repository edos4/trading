# Opening range: trend breakouts and failed-breakout reversals

Source: [Raghee Horner](https://www.facebook.com/share/r/1E3MHdzEoy/). Reviewed the narration through its machine transcript, page metadata, and timestamped frame samples. The lesson includes two different market regimes; its reversal example should not be implemented as an unconditional breakout trade.

## What it does

The opening range establishes three intraday reference prices: its high, low, and midpoint. The speaker combines those prices with the previous regular-session close and the current trend environment. Above the previous close she favors bullish opportunities; below it she favors bearish opportunities. A directional breakout is considered differently from a failed excursion in a sideways market.

The illustrated schedule is the US cash opening half-hour: 09:30 through 10:00 Eastern. She explicitly checks a five-minute chart for market condition. The previous close is the prior cash session's 16:00 reference. These are the video's example conventions, not a universal schedule for every instrument.

## How to do it

1. Before the session, draw the prior regular-session close.
2. Collect the high and low of the opening half-hour. At 10:00, freeze `range_high`, `range_low`, and `midpoint = (high + low) / 2`.
3. Compare current price with the prior close to establish the permitted directional bias.
4. Inspect the five-minute structure. Sustained directional movement and overlapping range behavior should be classified separately. The speaker does not provide a numerical trend/chop formula.
5. In a trend, watch a break of the opening boundary in the allowed direction and evaluate a pullback to support or resistance. A touch or excursion alone does not establish follow-through.
6. In chop, watch for a sweep that returns into the range. A low-side failure with price still above the prior close fits the bullish bias. A high-side failure below the prior close fits the bearish bias.
7. For the illustrated return-to-range idea, the range edge is the entry area, the midpoint is an initial objective, and the far boundary is a possible subsequent objective. These inward targets belong to a reversal into the range. They are not outward breakout targets.
8. Write the invalidation and actual order trigger before entering. The video identifies useful reference levels but leaves the exact stop buffer and confirmation rule open.

## Example and boundaries

Suppose the range is 100–102 and the prior close is 99.50. Price briefly falls below 100, recovers the boundary, and remains above the prior close. That illustrates a potential bullish range-reentry setup, with 101 as the midpoint and 102 as the far edge. A research implementation might invalidate it below the sweep low; that stop rule is an added choice, not an exact instruction established by the clip.

An outward long breakout above 102 has a different target problem. Its midpoint is below entry and cannot serve as a long profit objective. Keeping these two branches separate prevents an internally inconsistent strategy.

## Missing rules and validation

The lesson does not quantify chop, require a particular closing-bar confirmation, specify how long a setup remains valid, or set a risk fraction. For testing, declare those choices and count false breaks as well as successful examples. Build the range only from completed opening bars; do not use the final half-hour high before 10:00. Use an exchange-aware calendar and `America/New_York` rather than a constant UTC offset. Map a PSE adaptation to that market's actual sessions instead of copying the US clock.

Evidence map: roughly 0–11s defines the opening range; 11–27s establishes the prior-close filter; 27–45s contrasts trend with chop; 45–69s discusses matching sweeps and midpoint targets; 69–83s returns to advance planning. Local evidence: [video](video.mp4), [transcript](transcript.txt), [frames](frames/contact-sheet.jpg), [metadata](video.info.json), [integrity](source.json).
