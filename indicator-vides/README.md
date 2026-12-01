# Indicator video library

This collection corresponds to the **464 unique Facebook URLs** in the repository's [list.md](../list.md). After removing 15 folders without local video, 449 numbered directories remain; the original numbering is preserved. Original creator labels and time groups are preserved. The unmodified input is retained in [list.original.md](list.original.md).

## Progress and completion

The **source-fidelity verification pass** is recorded by a file named `verified`
inside each reviewed folder. All **449 remaining folders are verified**. The
**15 folders without local video were deleted** at the user’s request. See [VERIFICATION.md](VERIFICATION.md)
for the method, exceptions and integration limits, and
[verification-audit.json](verification-audit.json) for the marker/hash audit.
These markers are separate from the collector's older progress flags below. The
collector index, unresolved-download report and audit retain the original
464-URL history from before folder cleanup.

The checklist in `list.md` is the primary progress tracker. A checked URL means both:

1. The requested video is present locally, has passed a complete FFmpeg video/audio decode, and has a recorded SHA-256 digest.
2. Its `writeup.md` has completed factual review.

See the [full progress index](PROGRESS.md) for every local writeup, the
[unresolved-download report](UNRESOLVED.md) for links that still need an accessible
source, and the [machine-readable audit](audit.json) for the latest integrity check.

Download, preparation, draft, and review are distinct stages. A downloaded file alone is not a completed entry. Machine-generated drafts remain unchecked. An extraction error does not automatically mean a video is private or deleted; the actual error is retained for diagnosis. Failed and incomplete URLs remain visible and retryable.

`manifest.json` summarizes the collection; each directory's `source.json` is its durable item-level record. The collector refreshes the checklist from those records. The downloaded title can differ from the original creator label, which is retained for traceability.

## What each directory contains

- `video.mp4` (or another final container): downloaded video. Temporary format parts can exist during an incomplete download.
- `video.info.json`, `video.description`, and available subtitle files: original extraction metadata and page text.
- `download.log`: the attempt history and actual extractor errors.
- `source.json`: original URL, progress, media duration, final file size, SHA-256, and validation/review method.
- `transcript.json` / `transcript.txt`: timestamped local speech recognition. Music, accents, translations, names, and numbers can be misrecognized.
- `frames/`: timestamped original-resolution samples, an index, and a contact sheet. Sampling is not an assertion that every frame was inspected.
- `screen-text.json` / `screen-text.txt`: machine-recognized text from sampled frames.
- `writeup.md`: what the video teaches, how to reproduce the demonstrated method, specific settings, omitted rules, limitations, and a relevant evaluation approach.
- `verified`: JSON source-fidelity review record containing the review date, method, scope, and SHA-256 hashes of the reviewed video and writeup. A changed file needs another review; marker existence alone is insufficient.

Some links are long tutorials, some are silent slides, and some are promotional previews rather than complete strategies. Notes must make those differences clear. A missing entry, target, formula, timeframe, or risk rule is reported as missing. Suggested operational definitions and arithmetic examples are labeled as additional research choices. Promotional win rates and account results are not treated as verified measurements.

Additional inspected moments may be saved as `frames/detail-…jpg`; the regular
sample index describes the uniform sampling pass. Video and frame binaries are
kept locally and ignored by Git to avoid accidentally committing gigabytes.

## Re-running the collection

All tooling uses a separate temporary environment. No project dependency, main venv, application code, `.env`, runtime data, registry, or deployed service is changed.

Current tool environment: `/tmp/indicator-video-tools`. Local speech weights: `/tmp/indicator-whisper-models`. These temporary paths may need to be recreated after cleanup or reboot. Media and notes remain here in the workspace.

```bash
python3 -m venv /tmp/indicator-video-tools
/tmp/indicator-video-tools/bin/pip install -r indicator-vides/_tools/requirements.txt

# Download remaining items; verified videos are skipped.
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/collect.py download --workers 3

# Retry failures with an alternative combined Facebook format if appropriate.
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/collect.py download --retry-failed --format 'hd/sd/best' --workers 3

# Prepare evidence; --follow waits for newly downloaded items.
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/prepare.py --mode transcribe --follow
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/prepare.py --mode frames --follow
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/recognize.py --follow

# Render curated review records, then refresh the tracker.
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/render_reviews.py
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/collect.py sync

# Verify URLs, per-item checklist states, local links, and all final video hashes.
/tmp/indicator-video-tools/bin/python indicator-vides/_tools/audit.py --hash

# Check source-fidelity markers, both file hashes, evidence and curated prose.
python3 indicator-vides/_tools/audit_verification.py --report
```

Curated review records are kept in `_reviews/` and rendered into the per-video
notes. Generic implementation/evaluation boilerplate was removed during the
source-fidelity pass because it could introduce rules unrelated to a particular
video. The corrected source-specific sections and evidence notes are synchronized
with the curated records. Rendering or editing a writeup can invalidate its marker
hash and must be followed by the verification audit. Some source clips are
unrelated fitness videos; their notes describe the actual content.

Item 397 uses a verified alternate SD stream after the first stream failed audio
decoding. Its `source.json` records the recovery; the invalid original is clearly
named separately and is not the linked final video.

Source media URLs can expire. Retrying should start with the original Facebook link rather than treating a saved CDN URL as permanent. An unavailable URL requires an accessible replacement or source file before its content can be honestly reviewed.
