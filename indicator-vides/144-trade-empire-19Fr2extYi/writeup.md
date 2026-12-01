# Volumatic VIDYA: cloud pullback with signed candle-volume delta

Source: [Trade Empire](https://www.facebook.com/share/v/19Fr2extYi/). Downloaded duration: 424.389 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Trade Empire demonstrates the BigBeluga Volumatic Variable Index/VIDYA tool on fifteen-minute GBP/JPY. A cloud supplies direction, while delta compares volume assigned to bullish versus bearish candles. The final template waits for a pullback to the cloud rather than buying its color change immediately.

## How to use or reproduce the lesson

1. Add the specific BigBeluga script and record its version.
2. Long template: green cloud, delta above +30%, then price returns to test the cloud. The stop is below the recent low and the target 2R.
3. Short template: red cloud, delta below −30%, then a bounce into the cloud; stop beyond the recent high and target 2R.
4. The source describes weak delta near 10% as a skip condition. For signed shorts, this must mean low magnitude/near zero rather than literally every value below +10%; otherwise its own −30% shorts would be banned.
5. Define the pullback trigger and completed-bar timing before execution.

## Missing rules and limitations

The source’s 65,000 versus 49,000 example produces about 28.1% if divided by their average, close to its 27.9% claim; dividing by their sum gives about 14.0%. The actual denominator must come from the script, not an assumed generic delta formula. Candle-color volume is not authenticated buyer/seller-initiated order flow and cannot establish institutional identity. No-lag and fake-breakout claims are unvalidated.

## Alternative presets and incomplete settings

Narrated Forex: VIDYA length 20, delta threshold 30%; gold: length 15, threshold 40%; crypto: length 10, threshold 25%. The final generic template returns to ±30%, so keep market-specific variants separate. Other VIDYA momentum/band parameters, delta reset, stop buffer, and size are not fully specified. A first cloud test, a touch order, and a confirmed rejection would be different entry policies.


## Local evidence and reproducibility

34–109s cloud/delta example; 140–164s general sensitivity; 166–272s direction/strength/skip; 282–355s presets; 356–404s final long/short template.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
