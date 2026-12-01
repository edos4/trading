# Williams Vix Fix with stochastic confirmation and an optional order-block filter

Source: [Tarzan Trading TT](https://www.facebook.com/share/v/1FLTn3GbhN/). Downloaded duration: 551.693 seconds. The source is a lesson or demonstration, not independently verified performance evidence.

## What it does

Tarzan Trading TT demonstrates CM Williams Vix Fix Finds Market Bottoms by Chris Moody, initially on four-hour Ethereum, using default Vix Fix inputs. A green volatility-extreme flash is a candidate bottom, not an immediate buy. Stochastic confirmation is added to handle repeated flashes and failed first signals.

## How to use or reproduce the lesson

1. Add the original Chris Moody bottom-focused script. The narrator prefers H4 or daily and leaves its inputs at default.
2. Add Stochastic. Custom values are referenced but not reliably established in the reviewed source evidence.
3. Require a green Vix Fix flash and the blue stochastic line to reach oversold.
4. Wait for a completed bullish stochastic cross above the orange line, then use the illustrated long. Stop below the recent swing low, target 2R.
5. The optional order-block version adds LuxAlgo Order Blocks Detector and requires the pullback to enter a block before the Vix Fix/stochastic conditions. Its stop is the block MIDLINE, with either 2R or an overhead block as objective.

## Missing rules and limitations

Do not merge the swing-low stop with the optional midpoint stop. Repeated green flashes do not reveal which will precede the final low. One continuation example verbally reverses the line-cross wording, while the main long definition consistently uses blue over orange. Exact oscillator settings, signal coincidence window, stop buffer, size, and script versions remain open.

## Separate top-detection variant

The narrator also names a modified CM Williams Vix Fix Find Market Tops and Bottoms credited to Aaron Stone. In that version the shown colors differ: green marks a candidate top and red a bottom. Its short example requires overbought stochastic followed by blue crossing below orange, a stop above the swing high, and 2R. The author says they prefer the original bottom method. Do not apply the original green-means-bottom rule to the modified color scheme, and do not treat Vix Fix as the exchange VIX itself.


## Local evidence and reproducibility

63–155s original tool/H4/defaults; 165–295s repeated flashes and stochastic; 301–341s continuation; 350–473s tops-and-bottoms variation; 493–550s order-block variant.

Reviewed using: manual reading of the complete timestamped machine transcript and saved source material.

[Downloaded video](video.mp4) · [Page description](video.description) · [Timestamped machine transcript](transcript.txt) · [Sampled frames](frames/contact-sheet.jpg) · [Metadata](video.info.json) · [Integrity record](source.json)

Machine transcripts may misrecognize names, numbers, and music. Settings and claims that could not be established are identified above. Any implementation examples added in this writeup are research choices, not extra rules attributed to the video.
