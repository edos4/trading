# A Spanish-language AI trading-skills promotion and funded-account simulation example

Source: [ROBOTEdge Academy](https://www.facebook.com/share/v/14zZzqSv2ia/). Downloaded duration: 127.616 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip promotes a package described as eleven trading skills, including scanning, news, timing, and a Monte Carlo-style tool called Time Machine. It then applies hypothetical simulation to a funded-account challenge. This is a software-workflow and probability illustration, not an exposed trading strategy or evidence of automatically winning orders. The video explicitly displays CLAUDE near the start and a Claude interface around 53s; Cloud in the machine transcript is a recognition error. The displayed installation example names github.com/Jakeschincariol/day-trader-skill; this identifies what is advertised, without verifying or executing that repository.

## The demonstrated workflow

1. Obtain the exact advertised skill package and inspect what it does before installation. The clip describes pasting a link into the AI application, but this review does not install or execute that third-party package.
2. Supply the simulator with explicit account constraints: profit objective, maximum loss, daily limit, and any consistency condition.
3. Supply a trade-outcome model, payoff amounts, timing, and stopping conditions. These are essential inputs even when a conversational interface hides them.
4. Run repeated paths and inspect the proportions reaching the objective, violating limits, or remaining unresolved.
5. Use those results as consequences of the supplied assumptions, not as measurements of the next trade's true probability.

## The example and its assumptions

The narration illustrates a 3,000 profit objective, 2,000 maximum loss, 1,200 daily loss figure, and a 40% consistency constraint. It discusses 1,200 profit versus 1,200 loss and ten thousand simulated paths, with different assumed entry success rates. A proposed three-day profit sequence is 1,200, 1,200, and 600. These are the video's hypothetical account figures, not verified current rules of a named provider. A consistency ratio can depend on realized cumulative profit and the provider's exact definition; a simple daily cap cannot be assumed equivalent in every circumstance.

## What a reproducible implementation still needs

The clip does not disclose the simulator code, probability estimation, serial dependence, within-day order, trailing-drawdown mechanics, payout conditions, fees, slippage, or how a real entry achieves the assumed success rate. The Nasdaq points/contracts example also needs an exact product and multiplier before its dollar risk can be independently reproduced. More simulated paths reduce sampling noise under a model; they do not correct unrealistic assumptions.

## How to evaluate the idea

An added research specification would freeze a clearly defined account state machine and test it first with synthetic paths whose outcomes are known. Then estimate trade distributions using genuinely separate historical data and evaluate sensitivity to worse win rates, clustered losses, fees, and execution error. Report breaches and unresolved paths alongside passes. A simulator can help reject an unsuitable risk plan, but the advertised odds and claims about speeding up payouts are not established by the promotion.

## Local evidence and reproducibility

About 0–49s lists claimed software functions; 49–75s describes installation and account-rule simulation; 75–115s provides the numerical example; the closing section redirects viewers to an external guide. No external guide was obtained.

Reviewed using: manual interpretation of the complete Spanish machine transcript, supported by saved screen-text observations; product availability was not independently verified.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
