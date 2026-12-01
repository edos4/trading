# Dealer gamma as a conditional regime filter for fades versus breakouts

Source: [HataTrades](https://www.facebook.com/share/r/1C5SRixbj2/). Downloaded duration: 66.64 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

HataTrades distinguishes long-gamma dealer hedging, which can oppose price moves, from short-gamma hedging, which can reinforce them. The source uses the gamma regime as context for deciding whether to consider fading a zone or joining a breakout; order flow supplies timing and the zone supplies location.

## How to use or reproduce the lesson

1. Obtain a timestamped estimate of dealer NET gamma for the relevant underlying and options universe. The clip does not identify a data provider or estimator.
2. Positive estimated dealer gamma suggests that delta rebalancing may buy weakness and sell strength; negative gamma suggests the reverse.
3. Use that regime as context for a separately defined zone and order-flow trigger.
4. Reassess when the estimate changes rather than treating one morning label as permanent.
5. Define risk, exit, and eligibility independently; none is specified in this short lesson.

## Missing rules and limitations

Gamma is not an up/down forecast, and positive gamma does not guarantee pinning or a successful fade. Dealer exposure is an estimate requiring inventory assumptions, expiries, strikes, and a timestamp. The clip supplies no exact setup, stop, target, or tested performance.

## Primary-source clarification

[Research hosted by Cboe](https://cdn.cboe.com/resources/education/research_publications/gammasqueezes.pdf) describes the conditional hedge mechanism: negative-gamma delta hedging can amplify moves and positive gamma can attenuate them. It also emphasizes that the strength depends on exposure magnitude and whether dealers rebalance. This supports a conditional mechanism, not the clip’s certainty about what every day must do.


## Local evidence and reproducibility

The 66-second narration explains positive and negative gamma, then calls location the where, order flow the when, and gamma the why.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
