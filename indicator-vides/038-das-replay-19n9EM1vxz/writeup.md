# An AI-to-replay strategy-development workflow, with replay distinguished from forward testing

Source: [DAS Replay](https://www.facebook.com/share/r/19n9EM1vxz/). Downloaded duration: 35.083 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip describes connecting an AI application to a replay-data service through MCP, requesting a strategy, editing the generated script, and testing it in replay. Its advertised speed improvement is not a performance benchmark or evidence that the resulting strategy works. The video does not include a complete installable server configuration or order-executing strategy. Around 20s it does show a Pine v6 indicator called Momentum Cross: `fast = ta.ema(close, 9)`, `slow = ta.ema(close, 20)`, buy markers on `ta.crossover(fast, slow)` and sell markers on `ta.crossunder(fast, slow)`. It plots averages and shapes; it contains no strategy orders, protective exits, or sizing.

## The four steps shown

1. Connect the specific DAS Replay MCP service to the AI application. The claimed data scope includes multiple asset classes and fine-grained data, but the source does not establish the endpoint, authentication, account entitlement, or exact schema.
2. Ask the application to create a momentum strategy using that connection. A reproducible prompt must additionally specify universe, timeframe, trigger, risk policy, costs, and evaluation dates; the caption's short request leaves these open.
3. Inspect the resulting Pine Script in the editor shown by the video, modify it if needed, and run it in the service's supported chart environment. The claimed editor compatibility was not tested here.
4. Replay the strategy bar by bar or event by event and inspect fills and decisions. That can reveal causal or execution mistakes that a favorable summary metric conceals.

## A necessary terminology correction

Historical replay remains historical testing even if the user advances time manually. Forward testing uses observations that arrive after the rules are frozen, such as a subsequent paper-trading period. The clip blends those terms. A replay engine can be useful without making replay equivalent to an untouched future sample, and order-flow detail does not automatically remove selection bias.

## How to make the workflow reproducible

Additional implementation steps: save the full prompt, generated code, code revision, data version, timezone, indicator warmup, and execution assumptions. Require the script to use information available at each simulated decision. A rule based on a completed close should become eligible only under an executable later-price convention. Keep training/tuning data separate from later evaluation and retain every tested revision rather than reporting only the best one.

## What is not supplied or authorized by this clip

No server installation, third-party credential use, strategy deployment, broker connection, or trade is performed as part of this video review. The actual signal rules, stop, target, position size, and full test output are absent. The useful result is a development checklist; a conversational interface and fast code generation do not establish realistic execution or positive expectancy.

## Local evidence and reproducibility

About 4–18s describes the MCP connection and strategy request; 18–25s describes editing; 25–34s describes replay. The caption expands those same four steps and supplies the Pine Script and data-granularity claims.

Reviewed using: manual synthesis of the complete narration transcript and detailed saved page caption; claimed current integrations were not independently verified.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
