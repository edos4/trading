# Daily trend bias, an opposing opening sweep, and a fair-value-gap pullback

Source: [The Trading Apprentice](https://www.facebook.com/share/v/19gTYpeiaK/). Downloaded duration: 91.95 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The speaker calls this a daily sweep setup. A higher-timeframe directional assessment is paired with a shorter-timeframe excursion against that assessment, followed by a return in the preferred direction. The intended entry is a pullback into a newly formed fair-value gap, with a prior-day extreme as the objective. The payout and consistency statements are promotional claims, not validated results.

## How to reproduce the described sequence

1. Inspect daily swings. Higher highs and higher lows favor the long branch; lower highs and lower lows favor the short branch. The source gives no formal swing-confirmation algorithm.
2. Mark the previous day's high for the long branch or low for the short branch. Define the daily session boundary before calculating those levels.
3. Move to the one-hour chart and observe the New York opening period. The exact clock time and instrument-specific opening convention are not fully established.
4. Look for an excursion through a shorter-term reference against the daily bias. Wait for evidence that the move fails rather than assuming every opposing break is a trap.
5. Drop to the five-minute chart for confirmation: the video changes from H1 to a visibly labeled M5 chart around 61–65s. Look for the three-candle fair-value gap after the opposing move, then wait for a pullback into it. The daily chart sets bias, H1 locates the opening fakeout, and M5 supplies the depicted entry setup.
6. Target the selected prior-day extreme. The long-position illustration puts the stop below the nearby M5 low; the narration only calls it a clear invalidation point. The exact gap-fill percentage and stop buffer are not specified.

## Rules needed for an actual detector

Additional choices include the daily pivot rule, whether an opening sweep requires recovery by a candle close, which short-term level qualifies, displacement size, exact gap geometry, first versus repeated retest, entry order, and maximum wait. An implementation of a bullish three-bar wick gap can compare the first bar's high with the third bar's low, but the spoken description alone does not establish every variant or input. No gap exists as a confirmed three-bar condition until the third bar has completed.

## Failure modes and evaluation

Daily bias can be wrong, an apparent opening failure can resume its original direction, and a gap can be crossed without support. The prior-day target might already have been reached or offer insufficient room by the time entry becomes eligible. Freeze the trend and level selection, log every eligible opening event, and compare the same gap entry with and without the higher-timeframe and sweep filters on later data. Include unfilled pullbacks, costs, and executable timing. The clip's clear-invalidation language is not a complete risk policy until the price and order behavior are specified.

## Local evidence and reproducibility

Approximately 13–37s establishes daily direction and prior-day targets; 37–58s describes the opening excursion on a one-hour chart; 58–81s describes the gap and pullback; 81–91s gives conceptual invalidation and target.

Reviewed using: manual synthesis of the complete machine transcript and timestamped screen-text observations.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
