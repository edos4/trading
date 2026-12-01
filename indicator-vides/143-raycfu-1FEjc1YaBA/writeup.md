# A self-revising trading-agent loop advertisement and its evaluation problem

Source: [Raycfu](https://www.facebook.com/share/r/1FEjc1YaBA/). Downloaded duration: 47.181 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Raycfu describes a proposed system that translates an idea into code, tests five years of history, uses a critic to rewrite losing entry/exit logic, retests, and saves failed versions. It then advertises automatic live deployment with fixed risk limits. No working code, dataset, or reproducible results are shown.

## How to use or reproduce the lesson

1. Specify a strategy and preserve the original implementation/version.
2. Evaluate it on a declared training period and record errors and trade outcomes.
3. Let proposed revisions form new versions rather than overwriting the evidence.
4. Use independent validation periods and a final untouched holdout; repeatedly optimizing on the same losses is not new evidence.
5. Test execution and risk controls outside the model’s editable strategy logic before considering any deployment. These validation steps are additional implementation guidance, not demonstrated product behavior.

## Missing rules and limitations

The claims of a five-year stress test in seconds, never repeating a mistake, and risk limits an agent can never override are not established by the reel. Saving failed strategies does not prevent overfitting. Hard-coded limits also need a trusted enforcement boundary and cannot guarantee fill prices or a drawdown cap through gaps.


## Local evidence and reproducibility

0–18s idea/code/backtest; 19–38s critic/rewrite/deploy/history loop; 40–47s promised external guide.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
