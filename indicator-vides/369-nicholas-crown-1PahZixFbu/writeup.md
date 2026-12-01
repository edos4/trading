# Combining COT, prime-broker positioning and conditional dealer-gamma estimates

Source: [Nicholas Crown](https://www.facebook.com/share/v/1PahZixFbu/). Downloaded duration: 140.006 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Nicholas Crown introduces three positioning sources: public CFTC Commitments of Traders reports, prime-broker client exposure summaries such as gross/net and sector positioning, and dealer gamma. He says their combination can identify crowded trades and squeeze conditions. His gamma description is conditional: short-gamma hedging can amplify rises and declines, while long-gamma hedging can lean against them. He then overstates these concepts as getting ahead of every move and identifying the actual support/resistance. No composite calculation or executable setup is provided.

## How to use or reproduce it

1. Obtain the relevant public COT series, preserving report date, release timestamp, trader category and futures-only versus combined format. Do not treat the observations as live orders.
2. Use only legitimately accessible prime-broker aggregates, documenting their client coverage and reporting period; one broker’s financed books are not the entire market. The mention of leaks is not an acquisition instruction.
3. For gamma, document the options universe, timestamp, dealer-position assumptions and pricing inputs. Estimated gamma exposure is not directly observed dealer inventory.
4. Align all sources to when they were actually available before constructing any crowding or squeeze hypothesis.
5. Define independent price confirmation, invalidation and risk; the clip gives none.

## Missing rules and evidence limits

The archived Friday 3:30 PM claim omits the traditional Tuesday observation date and holiday delays; see the [CFTC release schedule](https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm). On October 27, 2026 the [CFTC announced plans for twice-weekly publication by year-end](https://www.cftc.gov/PressRoom/PressReleases/9316-26), so a timeless Friday-only rule would also become stale. Dealer counterparties and hedge behavior cannot be inferred from every trade indiscriminately. [Cboe’s gamma-squeeze research](https://cdn.cboe.com/resources/education/research_publications/gammasqueezes.pdf) treats amplification as dependent on positioning and hedging conditions, not a guaranteed price magnet. The $20 trillion figure and claimed predictive superiority have no substantiation here. No squeeze probability, threshold, horizon, stop or performance series is supplied.


## Local evidence and reproducibility

0–18 s: positioning premise; 18–49 s: COT; 49–82 s: prime brokerage; 82–118 s: dealer gamma/support claims; 119–140 s: combination and newsletter. Full transcript and original frames inspected; release-lag/current-schedule correction checked against CFTC primary pages, gamma qualification against Cboe research.

Reviewed using: manual review of the complete saved transcript and caption, original sampled frames and legible chart labels; promotional claims are treated as claims rather than performance evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
