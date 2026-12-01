# Trend-and-pullback scalping with candle confirmation and a fifteen-minute context check

Source: [AM Trader](https://www.facebook.com/share/v/1DcCTLRGEn/). Downloaded duration: 1909.075 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The tutorial combines swing-based trend interpretation, support/resistance role reversal, a candle signal at a pullback, and higher-timeframe agreement. It is framed through stories about Dow, Wyckoff, and Homma. Those historical attributions, purported quotations, extraordinary wealth claims, universal applicability, and numerical edge claims are not established by the chart examples. The actionable content is the observable sequence described below, not the historical authority used to promote it.

## Trend and location framework

The speaker classifies higher highs/higher lows as an uptrend, lower highs/lower lows as a downtrend, and overlapping horizontal movement as a range. The intended entries follow a retracement within a trend. A resistance break followed by a return to that area supplies a potential long location; a support break followed by a recovery toward it supplies a potential short location. Ranges are generally excluded from the basic scalping branch.

The tutorial also describes accumulation, markup, distribution, markdown, springs, and upthrusts as context. Those labels can describe a completed history, but identifying them before the outcome requires explicit rules. A low-side excursion is not known to be the final spring merely because a later rally occurred. Claims about which participant caused a candle cannot be proved from OHLC alone.

## The four candle families discussed

A hammer-style candle has a relatively small upper-positioned body and a long lower shadow; the source uses it as a possible support rejection. A shooting-star-style candle has the opposite geometry and is used around resistance. A doji has an open and close close together and is discussed as a pause whose meaning depends on location. An engulfing pattern compares the body of the newer candle with the prior candle's body; the bullish and bearish versions are paired with support and resistance respectively.

The source supplies no wick/body ratios, doji tolerance, minimum candle size, or engulfing edge convention. Those must be implementation choices. The spoken Japanese names and historical stories are not necessary to define the geometry.

## The final stated workflow

1. Begin on the one-minute chart and identify a clean trend, an impulse, and a retracement to a meaningful level. The introduction also mentions five-minute use, but the final worked process uses one minute.
2. Wait for the selected candle signal at that location.
3. Check whether the planned entry, invalidation, and objective offer at least 2R; otherwise the stated filter rejects the trade.
4. Inspect the fifteen-minute chart for structural/contextual agreement. If it contradicts the one-minute idea, the speaker stays out.
5. Return to the one-minute chart and execute under a declared timing rule, with invalidation beyond the relevant support or resistance.
6. The worked short uses a doji at resistance in USD/JPY; the worked long uses a bullish engulfing-style candle at support in NZD/USD. These are examples from the source, not current market instructions.

## Important ambiguities in the examples

The earlier doji explanation says to wait for the following candle to resolve uncertainty, while the final short enters at the doji's close. Those are different triggers. A reproducible version must select one and retain that choice.

The source also describes a 2R minimum while using a higher-timeframe resistance area as a long objective. If that level offers less than the required ratio at the actual fill, the trade should fail the declared filter rather than be silently relabeled 2R. A prior resistance target also does not guarantee profit if price reverses before reaching it.

The fifteen-minute context must be available before entry. Using the final outcome of a fifteen-minute candle to approve a one-minute entry that occurred earlier inside it would look ahead. An explicit completed-higher-bar policy is an added implementation choice that avoids that timing mistake.

## How to make a causal implementation

Define pivot lookback and confirmation delay, level width, break-close conditions, retracement eligibility, candle geometry, higher-timeframe alignment, maximum wait, order type, stop buffer, position size, and exit policy. Store the level and signal timestamps. A close-based confirmation can make a trade eligible after the close, but cannot establish an already-executed fill at that close without a separate executable order model. Never widen a stop or choose another historical level after seeing the outcome while claiming the original plan remained fixed.

## Failure modes and validation

One-minute patterns are vulnerable to spread and execution noise; apparent support can fail, trend classification can lag a reversal, and higher/lower frames can disagree for long periods. Candle labels do not reveal a certain next move. Test each candle branch separately against the same location rule, then assess the contribution of the fifteen-minute filter on later data. Include all losses, missed fills, costs, and changes in regime. The source's statements about a 65% edge or eliminating most poor trades are claims without a supplied statistical study. Its statement that chart analysis makes news irrelevant should not be taken as evidence that event-driven gaps or execution risk disappear.

## Local evidence and reproducibility

Approximate chapters: 0–347s promotional/historical context; 347–901s structure, impulses, pullbacks, and levels; 974–1562s candle stories and geometry; 1587–1642s final workflow; 1646–1741s USD/JPY short; 1752–1894s NZD/USD long. The written notes preserve disagreements between the preliminary explanations and final examples.

Reviewed using: manual reading of the complete 31-minute machine transcript and timestamped recognized chart text; historical quotations and origin claims were not independently verified.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
