# Mirage Liquidity Sweep Pro: scored sweeps, optional structure confirmation, and staged exits

Source: [Trade Empire](https://www.facebook.com/share/v/1EBHDJgXfy/). Downloaded duration: 383.988 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Trade Empire demonstrates Mirage Liquidity Sweep Pro, credited to Willy Algo Trader. It marks unswept buy-side and sell-side swing liquidity, including equal highs/lows, then scores a wick-through-and-reclaim event. This is an indicator workflow; the full score formula is not disclosed.

## How to reproduce the illustrated method

1. Identify an unswept swing or equal-high/low reference.
2. Require a wick beyond it and a close back across the reference.
3. Apply the minimum score. The score ranges from 0 to 100; volume is described as a 15% component, with penetration depth and reclaim strength together accounting for more than half.
4. With Require CHoCH enabled, wait for a minor structure break within the confirmation window. Turning it off allows the earlier sweep signal and changes the strategy.
5. The script permits one trade at a time and suppresses a bar that sweeps both sides.
6. Place the stop beyond the sweep wick plus a buffer. TP1 is described as just over 1R, TP2 as 2R, and TP3 as 3R. After TP1 is touched, the illustrated stop moves to entry.

## Missing rules and interpretation limits

The visible inputs around 132–143s establish Swing Length 21, Max Sweep Distance 80 bars, Min Sweep Score 60, Require CHoCH enabled, Structure Pivot Length 8, and Confirmation Window 13 bars. The filter panel around 110s shows volume MA length 21, volume spike multiplier 1.5, enabled volume/HTF-bias options, and a four-hour HTF setting. The final choppy-market variant changes the minimum score to 65, leaving CHoCH enabled. These are demonstrated settings, not validated optimal parameters. Stop buffer, target allocations, fees, exact score formula, and fill rules remain unspecified. Higher-timeframe bias nudges the score rather than vetoing all contrary trades. A long can therefore occur with bearish higher-timeframe bias. A stop at entry does not make the position costless or immune to slippage.

## Settings and evaluation distinctions

The suggested higher score in choppy conditions is discretionary tuning, not an independently validated universal optimum. Test the default confirmation and immediate-sweep branches separately. For staged exits, track remaining quantity after each target and whether the stop change becomes active only after a real TP1 fill. The dashboard win rate cannot be interpreted without its sample, treatment of partial exits, and whether settings were selected after inspecting the same chart.


## Local evidence and reproducibility

About 0–201s explains scoring and confirmation; 242–335s shows trades; 337–368s discusses choppy settings, including a suggested score around 65, and acknowledges historical statistics are not promises.

Reviewed using: manual synthesis of the complete machine transcript, saved caption, and timestamped chart evidence.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
