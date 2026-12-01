# Eleven claimed AI trading skills and a simulation that leaves many paths unresolved

Source: [Thomas Smith](https://www.facebook.com/share/r/1FU6cKYrMk/). Downloaded duration: 40.82 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip advertises a third-party day-trading skill package that purportedly scans charts, tracks news and filings, times entries, and plans stops and targets. Its featured tool simulates many remaining-day paths and reports barrier-hit proportions. The source says paper trading is the default and that execution requires user agreement; these are advertised behaviors, not a security or code audit performed here.

## How to reproduce the useful planning workflow

1. Obtain the exact package, version, and supported data sources from its actual documentation before considering installation. The clip's invitation to paste a GitHub link is not a substitute for reviewing code and permissions.
2. Specify a proposed instrument, direction, entry, stop, target, position size, and time horizon.
3. Supply a clearly identified return/path model and calibration period. Without those, ten thousand simulations cannot be independently reproduced.
4. Review target-hit, stop-hit, and unresolved probabilities, along with model assumptions and execution costs.
5. Keep analysis and simulated orders separate from real execution. This review does not install the package, connect accounts, or submit trades.

## Interpreting the numerical example

The narration rounds the example to 29% target first and 25% stop first. The actual displayed table around 29s reads 29.4% target first, 25.5% stop first, and 45.1% open at the close, totaling 100%. It also shows TSLA, five-minute bars, 10,000 paths, and seed 19. Use the displayed 45.1% unresolved fraction rather than inferring exactly 46% from rounded speech. A seed helps repeat a specified model, but the model is not disclosed. Calling the proposal a coin flip omits that large unresolved category, the target/stop payoff ratio, and costs. Normalizing only the resolved cases answers a different conditional question from the probability of a profitable full trade. The clip does not disclose enough detail to calculate net expectancy.

## Limitations and validation

The simulator algorithm, training data, sampling scheme, dependence between returns, time-to-barrier treatment, gap behavior, simultaneous barrier touches, filing-publication latency, and live order controls are absent. A Monte Carlo estimate is conditional on those choices; more paths do not make an incorrect model truthful. An added research validation should compare predicted outcome frequencies with subsequent untouched observations, measure calibration and cost-adjusted returns, and test sensitivity to assumptions. The advertised installation and safety behavior require separate code inspection. A list of skills is not a complete trading strategy or proof of profitable automated operation.

## Local evidence and reproducibility

About 6–19s lists claimed functions; 21–30s gives simulation size and the 29/25 example; 30–38s describes paper mode, agreement before orders, and installation promotion.

Reviewed using: manual synthesis of complete machine transcript, page caption, and timestamped screen-text observations.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
