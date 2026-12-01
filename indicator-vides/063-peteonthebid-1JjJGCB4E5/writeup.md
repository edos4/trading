# Volume profile basics: point of control, a 70% value area, rejection, and acceptance

Source: [Peteonthebid](https://www.facebook.com/share/r/1JjJGCB4E5/). Downloaded duration: 73.445 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip distinguishes volume over time from volume grouped by price and explains point of control and a value area. It offers two contextual scenarios: a weak excursion outside value that returns toward the point of control, and sustained activity outside value that establishes acceptance. It explicitly says the profile is context rather than a complete entry signal.

## How to reproduce the display

1. Select and record the profile's instrument, session or other interval, volume source, and price-bin size. The profile aggregates activity within that chosen interval; saying it ignores time means its bars are arranged by price, not that the interval is irrelevant.
2. Identify the largest-volume price bin as the point of control. Tie-breaking needs an implementation rule if bins have equal volume.
3. Construct the example value area containing about 70% of the selected volume, then mark its upper and lower edges. The source gives the percentage but not the expansion/tie algorithm.
4. Preserve those reference levels as-of the decision time, or explicitly maintain a developing profile rather than borrowing the final completed session.

## The two scenarios

For a return-to-value idea, the speaker looks for price outside the value area on lower activity and anticipates rejection toward the point of control. For acceptance, he watches price hold outside value while activity builds and then uses that region as new context. Low, building, stays, and rejection have no numerical thresholds in the clip. A separate entry, stop, target-execution rule, size, and expiry are therefore still required.

## Limitations and validation

The point of control is not necessarily the price midpoint or VWAP. Final-session volume and value edges are not known earlier in the session. A sparse excursion can continue trending, while apparent acceptance can later fail; the video explicitly does not promise a return to value. To research the scenarios, freeze profile construction and acceptance/rejection definitions and compare a fixed base entry with and without them on later data. Include every eligible excursion, costs, and changing developing levels. Fine volume-at-price analysis also needs suitably granular data; a daily OHLCV bar does not reveal the exact distribution of volume across its prices.

## Local evidence and reproducibility

About 3–22s contrasts time and price grouping; 22–38s defines point of control and the 70% value area; 38–57s describes rejection and acceptance; 57–70s states the limitations.

Reviewed using: manual synthesis of complete machine transcript, page caption, and timestamped recognized screen text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
