# A three-loss stopping rule as a guard against revenge trading

Source: [WOZ Capital](https://www.facebook.com/share/r/1EWhW8wisH/). Downloaded duration: 23.2 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The speaker proposes ending trading after three losing trades to interrupt attempts to win back losses impulsively. The described benefit is limiting a behavioral escalation, not improving the underlying signal's accuracy. The example contrast between a smaller loss and a much larger bad day is illustrative, not a verified account history or a prescribed monetary budget.

## How to implement the process rule

1. Decide before a session what counts as a losing trade and what resets the counter. The narration says three losing trades but does not settle whether it means consecutive losses or cumulative losses in a day.
2. Track completed outcomes under that fixed definition, including fees if the policy is based on net P&L.
3. Once the declared threshold is reached, halt new discretionary entries for the predefined cooling-off period.
4. Keep any existing position under its previously defined risk and exit policy. Stopping new entries and abruptly liquidating every position are separate actions; the video does not specify the latter.
5. Review decisions later, rather than increasing size or creating a new setup solely to recover the day's money.

## Operational details the source leaves open

A reproducible policy needs session boundaries, partial-exit treatment, break-even classification, multiple-account handling, whether simultaneous trades count separately, how failed or canceled orders are treated, and the restart condition. The number three is the speaker's suggestion, not a statistically demonstrated universal optimum. A daily monetary loss limit is another possible policy but is not equivalent to a trade-count limit.

## How to evaluate it

Additional research choices could compare the same frozen strategy with and without a new-entry halt under several prespecified thresholds. Preserve trades that the halt would reject, include days where a later valid trade would have recovered losses, and measure both drawdown reduction and missed opportunity. Separately record whether the rule reduces off-plan decisions. A compliant losing session can remain a normal strategy outcome, while a profitable revenge trade can still violate the plan. This clip provides a behavioral constraint; it gives no market entry, target, stop, or position-sizing strategy.

## Local evidence and reproducibility

The opening 6s gives the three-loss suggestion; approximately 6–19s describes escalating recovery attempts; the closing seconds emphasize avoiding revenge trading.

Reviewed using: manual synthesis of the complete machine transcript and saved page caption.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
