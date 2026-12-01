# Anchored VWAP as a positioning filter

Source: [Raghee Horner](https://www.facebook.com/share/r/1D5Q6NNV5v/). Review used the downloaded video, its page description, machine transcription, and timestamped frames. This is an explanation of the lesson, with implementation suggestions identified separately.

## What it does

An anchored volume-weighted average price measures the average traded price, weighted by volume, starting at a deliberately chosen event. The lesson uses it to interpret positioning after a catalyst. Price above the average suggests that a representative buyer since the anchor has a favorable mark; price below suggests the opposite. This is an approximation to aggregate positioning, not a record of every participant's entry or proof that particular traders still hold inventory.

The presenter emphasizes choosing a trading direction with this information. Merely crossing the line is not presented as a complete entry system. Her event examples include company results, important announcements, central-bank decisions, and a pronounced selling climax. She also wants participation to support the interpretation and discusses resetting the anchor after an event that substantially changes positioning.

## How to reproduce the analysis

1. Open a chart with reliable price and traded-volume data. Identify an event that was already observable when the analysis would have been made.
2. Place the anchored VWAP drawing or indicator at that event's bar. Record the exact timestamp, timeframe, session selection, and price source so another person can reproduce it.
3. Observe how subsequent bars behave relative to the average. Record sustained holding above it, holding below it, and repeated crossings separately.
4. Compare participation around the event with the instrument's usual activity. The video asks for stronger participation but supplies no numerical relative-volume threshold.
5. Use the positioning interpretation to filter a separately defined setup. Choose that setup's entry confirmation, invalidation, and exit before trading; the clip does not specify them.
6. Re-anchor only after a new qualifying event. Keep the earlier anchor in the research record so a later favorable chart cannot silently replace the original decision.

## Calculation and interpretation

An explicit implementation can calculate `AVWAP[t] = sum(price[i] * volume[i], i=anchor..t) / sum(volume[i], i=anchor..t)`. For bar data, typical price `(high + low + close) / 3` is one possible convention; the presenter does not specify a source, so this choice must be labeled as an implementation assumption. Trade-level and bar-level calculations can differ. The average is undefined before any qualifying volume exists.

Illustrative arithmetic: 100 units at 20 and 300 at 22 produce an average of 21.50. A later mark of 22 is above that average, but this alone does not establish whether buying at 22 offers an attractive outcome.

## What the video leaves open

There is no fixed timeframe, objective event classifier, participation cutoff, stop distance, target, or holding period. The chart illustrations do not establish a measured success rate. A flat average crossed repeatedly can be a poor directional filter. Thin trading and missing volume can distort it; foreign-exchange tick counts and centralized exchange volume are different inputs.

## Research and bot implementation notes

These are additional implementation suggestions. Save anchor selection at the time it becomes known, calculate from bars available then, and test the underlying setup with and without the filter on later data. Compare fixed anchor policies rather than selecting the best-looking anchor after the move. Include turnover, fees, slippage, and rejected setups. A filter can reduce trading frequency while also excluding profitable trades.

Evidence map: approximately 0–7s introduces the tool; 7–23s discusses positioning, event selection, and participation; 25–38s explains the directional filter; 38–45s discusses changing the anchor. Local evidence: [video](video.mp4), [transcript](transcript.txt), [sampled frames](frames/contact-sheet.jpg), [metadata](video.info.json), [integrity record](source.json).
