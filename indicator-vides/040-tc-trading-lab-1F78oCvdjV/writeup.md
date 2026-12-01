# An interview-style strategy-creation skill and hosted-strategy workflow

Source: [TC Trading Lab](https://www.facebook.com/share/r/1F78oCvdjV/). Downloaded duration: 50.803 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

The clip promotes an AlphaInsider Strategy Creator package. It describes an AI application asking questions to turn a user's trading idea into a hosted strategy, then observing or automating that strategy. This is a claimed product workflow rather than a supplied trading method. A visible prompt around 34s does supply a concrete SPY strategy example, although the clip supplies neither its completed implementation nor a full test report.

## The workflow as described in the source

1. Obtain the Strategy Creator ZIP from the provider's documentation.
2. Add the package through the AI application's skill interface shown in the video. The exact account access, current menus, and installation support are not verified by this summary.
3. Start a conversation with the skill and describe the intended strategy.
4. Answer questions about the market, buy/sell conditions, and trading frequency. The caption says the process also iterates on testing.
5. The source claims the completed strategy is stored on AlphaInsider, where it can be observed and potentially connected to automation. These are product claims, not actions performed during this review.

## How to make the interview useful

Additional implementation choices should produce a written specification containing the instrument universe, timeframe, session, indicator formulas and inputs, exact trigger, stop, target, position sizing, costs, concurrency policy, and exceptions. Ask the tool to distinguish unresolved questions from defaults it invents. Save the final specification and the exact generated code/version together. A system can be configured through conversation while still depending on hidden code and assumptions that need inspection.

## Testing and automation boundaries

Repeatedly changing a strategy until a historical result looks satisfactory can overfit that result. Freeze the rules before evaluating later data, include all tested variants in the research record, and compare simulated with actual paper fills. A historical backtest, a live market-data display, paper trading, and real order submission are different stages. The source does not establish hosting permissions, execution controls, fees, data entitlements, or a broker integration, so no automatic-trading setup can be reconstructed from the clip alone.

## Visible SPY strategy example and remaining gaps

The prompt shown around 34s asks for a long entry after SPY closes above the highest high of the previous 20 trading sessions, filled at the next session’s open. It asks to exit after a close below the previous 10-session low or a trailing stop of 2.5 × ATR(14), also filled next open. It specifies 0.5% equity risk per trade, a 100% exposure cap, no leverage or shorts, and a 2016–2025 backtest with transaction costs against buy-and-hold SPY. It also requests forward testing, daily scheduling, duplicate-order protection, and error recovery. These are displayed requirements, not demonstrated results.

Before integration, define ATR smoothing, the trailing-stop high-water reference and update timing, initial-stop sizing, adjusted-price policy, exit-condition priority, and opening-gap handling. In particular, the prompt’s next-open exit is not an intrabar resting protective stop. The clip supplies no completed order-routing behavior, deployment configuration, or independently demonstrated benefit over other development workflows. Downloading an unknown package, connecting accounts, or starting real trades is outside this review. The reproducible takeaway is a requirements-interview process; any use of the named product requires checking its own current documentation and implementation.

## Local evidence and reproducibility

Approximately 11–20s describes obtaining and calling the package; 20–35s describes the interview; 35–47s describes hosting and possible automation. The saved caption gives the expanded installation path as a source claim.

Reviewed using: manual synthesis of complete machine transcript and detailed saved page description; software availability and current UI were not independently verified.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
