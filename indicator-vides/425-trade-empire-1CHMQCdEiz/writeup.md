# Consolidation Range with Signals: breakout and range-fade branches

Source: [Trade Empire](https://www.facebook.com/share/v/1CHMQCdEiz/). Downloaded duration: 356.052 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

TradeEmpire demonstrates Consolidation Range with Signals by Zeiierman on an hourly GBPJPY example. The indicator is described as detecting weak-trend consolidation through ADX and volatility measures involving standard deviation, variance and ATR. The lesson offers two distinct execution branches: a breakout after a mature range, and a rejection/fade from a range boundary. These should not be merged into one rule that simultaneously buys a breakout and fades it.

The baseline uses Volatility mode, range period 14, multiplier 1.8 and a five-bar cooldown. SL/TP display is enabled with TP multipliers 1, 2 and 3.5 and SL multiplier 0.8. Additional narrated inputs are ADX threshold 25, smoothing 14, standard-deviation multiplier 0.8, variance 0.7 and ATR 0.9. The formula underlying the SL/TP multipliers is not explained, so they are not automatically 1 R, 2 R, 3.5 R and 0.8 R.

## How to use or reproduce it

1. Identify the exact Zeiierman script/revision and reproduce the stated baseline on the same type of data before evaluating alternatives. Save all actual inputs, including the selected detection mode.
2. Breakout branch: wait for a range lasting roughly 8–10 bars, seek supporting volume, require a candle to CLOSE outside it and enter at the NEXT candle’s open according to the narration. Use the plotted stop/target levels only after confirming their calculation and availability.
3. Fade branch: at the boundary, look for the stated rejection evidence—doji, wick or a volume spike without follow-through. The lesson prefers ADX below 20 here, places the stop just outside the boundary and aims toward the middle or opposite side. Define a precise pattern/trigger before testing.
4. The lesson suggests hourly/four-hour range agreement as confluence; determine what is known before the four-hour bar completes.
5. Keep alternative presets separate: forex period 20/multiplier 2.2; crypto 10/2.5 with Volatility mode only and TP 3 multiplier 5; gold 25/1.5 with both detection methods mentioned. Log each as a distinct candidate rather than tuning per outcome.

## Missing rules and evidence limits

The video does not disclose full formulas, whether range boundaries freeze, repaint behavior, data warmup, the base unit behind every TP/SL multiplier, partial allocations, a volume threshold or account risk fraction. A close outside a range and next-open execution can produce gaps/slippage different from the colored drawing. The fade branch’s just-outside stop also needs a numerical buffer.

Claims of prop-firm bans or nearly guaranteed moves when timeframes agree are unsupported promotional assertions. The script’s selected chart history is not a complete net-performance sample. Test breakout and fade branches independently across persistent trends, false breaks and consolidations that never mature, including costs, same-bar target/stop ordering and canceled entries.

There are visible/narrated settings conflicts. At 325.38 s the crypto panel still shows period 10 with multiplier 2.2, while the narration says 2.5. TP2 and TP3 checkboxes are unchecked in the reviewed target panels despite the claim that all three targets are calculated/displayed. The extra 337 s frame shows TP3 value 5 with its checkbox off, and SL value 1 rather than the narrated baseline 0.8. Confirm the intended final configuration instead of silently choosing one representation.


## Local evidence and reproducibility

27–80 s introduces detection components;84–145 s gives baseline settings;173–215 s explains breakout close/next-open entry;220–249 s explains fade;261–278 s discusses MTF;307–352 s gives alternative market presets. Original 325.38 s panel and extra 327/330/337 s frames support the configuration conflicts noted above.

Reviewed using: manual synthesis of the complete saved transcript and caption with inspection of original chart frames; OCR checked against the images where material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
