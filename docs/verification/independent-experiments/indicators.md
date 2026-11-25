# Native indicator chart verification

November 25, 2026. Opened saved records in the authenticated Experiments page using the six CLI fixture inputs for the five indicator cases and 406. The chart harness used a separate temporary store. Narrow viewport was 430 CSS pixels.

| ID | Fixture captures | Archived references | Visual and numeric check |
| --- | --- | --- | --- |
| 110 | [Desktop](110-desktop.jpg) · [Narrow](110-narrow.jpg) | 121.57s and 148.00s | Purple 100–120 box, dotted 110, gray/white 15m candles, red rejection triangles and two right-side daily candles. Selecting the first signal shows a developing high of 116, while a later bar reaches 125. Labels crowd when both signals are close on a narrow chart. The stop and 2R prices are unresolved. |
| 056 | [Desktop](056-desktop.jpg) · [Narrow](056-narrow.jpg) | 73.79s and 168.65s | Candles above the separate Z scale, red/teal line and columns, dashed zero and shaded extreme bands. The four-column readout follows the pointer. The first spike’s raw Z is 7 and smoothed Z is 3.5. |
| 145 | [Desktop](145-desktop.jpg) · [Narrow](145-narrow.jpg) | 73.78s, 158.09s and 252.95s | The native chart uses its own references. The visible readout shows that a negative momentum value can have a positive change. The anchored fixture test also checks a positive Z value paired with a negative change and timestamped price/Z guides on both panes. |
| 353 | [Desktop](353-desktop.jpg) · [Narrow](353-narrow.jpg) | 0.00s | Black chart, yellow/white candles, green/magenta/cyan EMA curves. The source video retains its three circled BUY examples. The evaluated alignment has no independently evidenced BUY trigger. |
| 048 | [Desktop](048-desktop.jpg) · [Narrow](048-narrow.jpg) | 21.11s, 52.78s, 73.89s and 110.83s | Numbered formation, purple imbalance, dashed gold 50% line, midpoint ring, bearish and inverse treatments. The 1h and 15m panes show 100–104 and 102. Narrow labels can overlap near adjacent zones. Stops and target rectangles remain unavailable without their anchors. |

`.venv/bin/pytest -q core/test_independent_experiments.py` passed 16 tests covering direct and CLI parity, source-specific checks and the 406 service path. `node web/test_experiments.cjs` passed. The per-source module pins are printed in the CLI output. The next check is P4’s real all-folder dispatch for all six IDs.
