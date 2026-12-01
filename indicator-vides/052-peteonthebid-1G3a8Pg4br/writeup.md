# Four volume-profile shapes as context, with the day's midpoint kept separate from the profile's center

Source: [Peteonthebid](https://www.facebook.com/share/r/1G3a8Pg4br/). Downloaded duration: 86.169 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The speaker classifies a profile as D-shaped, P-shaped, b-shaped, or thin and associates those shapes with balance or directional movement. He explicitly says a profile cannot predict the next move or time an entry. A volume profile groups activity by price, so this is context analysis rather than a complete trading trigger.

## How to read the four shapes

1. A D-like distribution has much of its activity near the center and suggests a more balanced rotation; after a directional move it may also reflect a pause.
2. A P-like distribution concentrates activity higher in the range with a lower tail. The speaker adds a close above the day's price-range midpoint before accepting the bullish interpretation.
3. A b-like distribution concentrates activity lower with an upper tail. He adds a close beneath that midpoint before accepting the bearish interpretation.
4. A thin distribution spreads less accumulated activity across a faster price move. The speaker avoids fading that movement and notes possible rapid traversal of a low-volume area on a later return.

## Configuration needed to reproduce a profile

The source does not give the instrument, session window, bin size, data granularity, volume measure, or an objective shape classifier. Additional research choices must specify all of those. The midpoint condition means (session high + session low)/2 under a declared session, not necessarily the point of control, VWAP, or center of a value area. These different prices must not be silently substituted for each other. Exact volume at price cannot be recovered from a daily OHLCV bar alone.

## Causal timing and interpretation limits

A completed day's profile and final high/low are unavailable earlier that day. A study using the final shape to justify an early-session entry would look ahead. Either use a completed prior-session profile or explicitly use a developing profile whose history is stored as it evolves. Shape does not prove participant identity, inventory, or future direction. The source's claim of one side being completely in control should be understood as a directional interpretation rather than direct order-book evidence.

## How to evaluate it

Freeze a shape rule and profile settings, then test a separate entry system with and without the contextual condition on later dates. Include profiles that change classification intraday and distinguish descriptive accuracy from net trading returns. The lesson supplies no stop, target, position size, or exit rule. A trend can reverse even with a thin profile, and a balanced profile can break into a new trend; neither the never-fade preference nor a rotation expectation is guaranteed.

## Local evidence and reproducibility

Approximately 11–23s covers D; 23–37s covers P and its midpoint filter; 37–51s covers b and the opposite filter; 52–68s covers thin profiles; 69–79s explicitly limits prediction and entry timing.

Reviewed using: manual synthesis of the complete machine transcript, explanatory page caption, and timestamped recognized screen text.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
