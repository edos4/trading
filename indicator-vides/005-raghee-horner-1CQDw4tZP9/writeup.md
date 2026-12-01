# Turtle Soup: a failed excursion outside a trading range

Source: [Raghee Horner](https://www.facebook.com/share/r/1CQDw4tZP9/). This short clip points viewers to its page caption. The procedural details below come from the downloaded `video.description`, supported by the visible title in sampled frames. Its machine transcript contains no useful instructional narration and should not be treated as the strategy source.

## What it does

The post describes a range that first attracts orders at its boundaries, then experiences an unsuccessful breakout, followed by a move back toward the opposite boundary. The tradable observation is the failed excursion and recovery into the range. The caption attributes the behavior to institutional stop triggering, but a chart alone cannot establish the intent of market participants.

Its use of the Turtle Soup name refers here to this particular range-reentry description. The post does not give a historical lookback such as a fixed number of daily bars, so a reader should not silently substitute a different strategy that shares the name.

## How to reproduce the described setup

1. Find a pre-existing tight range and mark its high and low before the breakout. Decide in advance how much history and how much width qualify as a range; neither is specified.
2. Wait for price to move outside one boundary. This is an observation phase, not yet the reversal entry.
3. Require price to return inside the original range by a confirmation buffer. The caption illustrates roughly 10–20 Dow index points or 3–5 S&P index points. These are price units in those examples, not universal ticks, percentages, or settings for every asset.
4. Look for an additional small-scale structure cue or inside bar. The post suggests these as extra confirmation but does not define an exact trigger or order type.
5. For an upside failure, evaluate a short after recovery below the range high. For a downside failure, evaluate a long after recovery above the range low.
6. Put invalidation beyond the excursion's extreme, with a declared execution allowance. The original range boundary and the actual sweep extreme are different prices.
7. Use the opposite range edge as the stated objective. Calculate the available reward relative to the stop distance before assuming that the advertised 3-to-1 relationship is possible.

## Worked interpretation

Illustrative numbers, not numbers from the video: a range spans 100–110, price briefly reaches 112, and a short is evaluated at 109 after recovery. A stop at 113 risks 4 units and a target at 100 offers 9, or 2.25R before costs. Calling that setup 3R would be incorrect. A different entry or invalidation changes the ratio, and the far boundary may never be reached.

## Missing rules and failure cases

The caption does not define timeframe, maximum time outside the range, candle-close requirements, a formal inside-bar trigger, buffer scaling, session, news exclusions, or a time exit. A genuine directional breakout can keep extending and repeatedly punish attempted fades. Conversely, demanding a large reentry buffer can leave little room to the opposite side. A level selected after the reversal creates a misleadingly clean example.

## How to test or implement it

Additional implementation suggestions: freeze range boundaries when the setup becomes eligible, create explicit states for outside-range excursion and recovery, and invalidate stale setups. Record the extreme as it develops instead of using a later high or low. Test index-point buffers only on their intended instrument; specify a separate volatility- or tick-based adaptation for other markets. Model spread, gaps, commissions, and the possibility that entry and stop both fall inside one OHLC bar. The post's profitability and reward/risk assertions are promotional claims, not independently verified results.

Local evidence: [video](video.mp4), [page caption](video.description), [frames](frames/contact-sheet.jpg), [machine transcript](transcript.txt), [metadata](video.info.json), [integrity](source.json).
