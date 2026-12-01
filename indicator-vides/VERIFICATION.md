# Writeup verification

Completed available-media pass and missing-video cleanup: 2026-11-16, Asia/Manila.

| Result | Folders |
|---|---:|
| Total remaining numbered folders | 449 |
| Available videos reviewed; `verified` created | 449 |
| Available videos awaiting review | 0 |
| Remaining folders missing local video | 0 |
| Missing-video folders deleted | 15 |

Each available video's source-specific writeup was compared with the complete
saved speech transcript and page caption, with direct visual inspection of
timestamped original video frames. Additional moments were extracted where short
settings panels or other details needed closer inspection. This was a transcript
and sampled-frame review, not a claim that every video frame was inspected or
that speech recognition is error-free. Unclear narration, unreadable values and
conflicts within a source remain explicit in the notes.

Corrections include indicator identities, input values and checkbox states,
timeframes, trade direction, trigger sequence, stop/target placement, arithmetic,
and settings that change during a clip. Generic implementation boilerplate was
removed where it added unrelated rules. The 443 curated records in `_reviews/`
match their rendered writeup titles, sections and evidence notes; the other six
available items retain their directly authored writeups.

## Meaning of the marker

`verified` is a JSON file with the reviewed video and writeup SHA-256 hashes,
review date, evidence paths, method and scope. It confirms that the writeup
faithfully describes the available local evidence and its limitations. A marker
does **not** certify strategy profitability, advertised performance, real order
fills, nonrepainting behavior or readiness for automated trading.

Before integration, resolve each writeup's missing mechanical definitions and
source conflicts. Keep source rules separate from added implementation choices.
Several sources are partial lessons, opinion lists, product advertisements,
fitness demonstrations or motivational clips; verification does not turn them
into trading strategies. No application trading logic was changed in this pass.

Changing the video or writeup makes its existing hash-based verification stale.
Review the changed content before replacing its marker. The audit checks progress
and integrity; it never grants verification automatically.

```bash
python3 indicator-vides/_tools/audit_verification.py --report
```

The final [verification audit](verification-audit.json) found 449 matching markers,
zero pending available videos, zero missing marker-evidence files and zero
canonical-prose mismatches. The separate [collector audit](audit.json) is a
historical snapshot from before cleanup; it covers the original 464 URLs and
passed its video hash, local-link and checklist checks at that time.

## Deleted missing-video folders

At the user’s request, the following 15 folders were deleted after confirming
that each lacked `video.mp4` and had no `verified` marker. Their access reports
and download diagnostics were removed with the folders. All 449 folders with
available videos and verified writeups remain; their original numbering is
preserved. No missing-video folder remains pending in this library.

The original URL list and older collector reports retain the historical entries.
Use the current verification audit for the remaining folder inventory.

| Item | Deleted folder |
|---:|---|
| 008 | `008-untitled-post-19Ug3jQKTQ` |
| 009 | `009-untitled-post-1Le6ktS6Z4` |
| 035 | `035-untitled-post-1E8w9gdNHM` |
| 036 | `036-untitled-post-1KH3uKxHY3` |
| 043 | `043-untitled-post-19zH6y8yqD` |
| 081 | `081-untitled-post-1TB7j9o4vL` |
| 095 | `095-untitled-post-1A2eUYbdoN` |
| 105 | `105-untitled-post-1e6dmtyDp8` |
| 165 | `165-untitled-post-1dKfM7YvQU` |
| 197 | `197-untitled-post-1D7p6Ht8Wz` |
| 219 | `219-untitled-post-1EyZgUjGqm` |
| 294 | `294-untitled-post-1EzsDGAyCp` |
| 392 | `392-untitled-post-1CLS4z3229` |
| 408 | `408-untitled-post-19MDdGYVUB` |
| 415 | `415-francis-agcaoili-1EG4YzV8f4` |

The library remains local and ignored by Git under the repository's existing
ignore rules. Preserve it explicitly when moving the reviewed material elsewhere.
