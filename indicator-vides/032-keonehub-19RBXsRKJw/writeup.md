# IV-wall reversal promotion with an undisclosed level-generation model

Source: [Keonehub](https://www.facebook.com/share/r/19RBXsRKJw/). Downloaded duration: 24.287 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

This is a short promotion for software-generated upper and lower price zones called IV walls. The speaker attributes them to contract pricing and historical volatility and suggests evaluating reversals when price reaches them. The clip does not disclose the model, data pipeline, or numerical calculation that creates the zones. Claims of perfect performance over four days and a large dollar gain are promotional assertions, not verified results.

## What can actually be reproduced

1. If supplied with a timestamped upper/lower zone series, plot the zones exactly as they were available before price touched them.
2. Observe whether price tests an upper or lower zone.
3. The stated directional idea is a reversal, with invalidation on the far side of the tested area. The source does not specify an exact rejection trigger, buffer, or order type.
4. Choose an objective and expiry independently before any trading study. The clip says to ride the reversal but provides no exit formula.
5. Preserve the zone-generation timestamp and all later revisions. A zone that moves after the turning point cannot be treated as a level known beforehand.

## Information required to recreate the advertised software

The product identity/version, instrument, contract-pricing inputs, options expirations or strikes if any, volatility estimate, window, distributional assumption, calibration, timezone, update cadence, zone width, and historical level archive are not supplied. The label IV does not establish a standard formula or prove that the software uses implied volatility in a particular way. Historical volatility and option-implied volatility are distinct inputs, and the clip does not resolve their relationship in its model. No specific external software should be inferred merely from the visual style.

## How to evaluate the available hypothesis

An additional research study could test reversals from a frozen, independently specified band model, but that would be a new model rather than a reconstruction. For the advertised product, require an as-of archive and compare it with ordinary volatility bands on later dates. Count every touch, failed reversal, missing signal, cost, and maximum adverse excursion. Distinguish a price staying between walls at the close from a profitable intraday reversal trade; those are different events. A four-day selected outcome and payout images cannot establish a general success probability.

## Local evidence and reproducibility

Approximately 0–10s gives the performance promotion; 10–18s describes contract pricing and volatility inputs at a high level; 18–24s describes testing the walls and placing invalidation beyond them. The frames show rectangles and software displays but not a readable complete level-generation specification.

Reviewed using: manual synthesis of complete machine transcript, saved description, and direct inspection of all eight sampled frames.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
