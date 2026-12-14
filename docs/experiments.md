# Historical Experiments

## Create an experiment from videos or TradingView scripts

On **Experiments**, paste one public video or TradingView `/script/` link, or a
comma-separated list, into **Add an experiment from videos or TradingView
scripts** and click **Add folder**. There is no `list.md` step. Supported video
sites are Facebook, YouTube, Vimeo, Instagram, TikTok and X; site access and
extractor support still determine whether a particular link can be downloaded.

The new folder appears in the same sidebar as the archived experiments right
away, showing its generation state (queued, preparing, generating, video
analyzer, analyzing) and an estimated percentage. Selecting it opens the usual
detail pane: a pending folder shows its status and offers **Cancel generation**,
and a failed folder offers **Retry generation** in place. When generation
completes, the row becomes an ordinary experiment folder with results tabs and
the same **Source & plan** view as every other folder.

### One submission, ordered sources

A submission creates exactly one job, one experiment folder, one `writeup.md`,
one `33ai-integration.md` and at most one generated catalog entry. Each source
is an ordered member (`s01`, `s02`, …) with its own state, evidence manifest,
warnings and retry checkpoint; it never becomes its own folder or replay run.

- **Form input:** send `{"urls":"…"}` (the form) or `{"urls":["…","…"]}` (API).
  The legacy `{"url":"…"}` shape still accepts exactly one link, including a
  link containing a literal comma. In list text, links may be separated by
  commas, semicolons, tabs or newlines, so a pasted column of links works;
  bullets and `1.`/`1)` numbering, `<…>`/`[…]` wrappers and zero-width characters
  are stripped. Wrap a link containing a literal comma in double quotes.
- **Batches:** send `{"batches":"group\n\ngroup"}` to create one folder per
  blank-line-separated group from a single paste (at most four groups per
  request). The response is `{"jobs":[…],"reused":[…]}`; every group is parsed
  before any row is written, so a bad link in one group creates no folders.
- **Limits:** 2,048 characters per link, at most eight unique sources per
  folder after first-seen deduplication, and a 64 KiB request body. Empty
  entries are ignored and slot numbers count only real entries, so validation
  errors point at what the operator pasted.
- **Identity:** links are validated before any row is written. Invalid entries
  return HTTP 400 with `detail` and one `errors[]` entry per bad slot
  (`slot`, `value`, `reason`) and create no job. Equivalent YouTube forms and
  TradingView title-slug changes deduplicate to one member; start-time
  locators and revision selectors are retained as evidence.
- **Duplicates and repeats:** the first submitted URL and slot order win within
  one submission. Submitting the same link in a later experiment creates a new
  job ID, because re-adding is how a folder is regenerated. Send `"reuse":true`
  to skip links whose evidence already exists instead: the response then points
  at the existing folder (`"reused_only":true` and a `reused[]` report). A link
  whose folder is still working is always reused, so concurrent pastes cannot
  start the same import twice.

Generation saves each video fully, verifies its SHA-256 and prepares the local
speech transcript, caption and timestamped original frames. Every sampled frame
records a stable ID, requested seek time and actual decoded time. The local
`video-analyzer` checkout aligns narration to frames, detects chapters and
summarizes them into each member's `video-analysis.md`, retaining chunk and
chapter observations as linked evidence. The experiment writer checks that draft
against the original caption, transcript and frames, merges findings across
members by rule and scope, and produces the two documents.

A member can request one further pass of up to twelve original frames to resolve
a settings panel between uniform samples. The requested set is persisted; a
retry cannot spend a second pass. Moments that a sampled frame already covers
(within half a second) are dropped, and when nothing new is requested no second
pass runs at all. The writer re-reads the new frames, while the analyzer draft
is reused unless `EXPERIMENTS_EXTRA_FRAME_REDRAFT` restores the full re-draft,
which costs roughly twenty more minutes per video.

### TradingView Pine evidence

A TradingView member is resolved only through an authorized provider or an
operator-supplied authorized snapshot bound to the validated publication. The
importer records the URL ID, verified publication ID, revision, visibility,
title, author, description, acquisition method and retrieval time. Verified
Pine bytes are preserved exactly (including CRLF and a missing final newline),
then indexed one-based for line citations. Code defaults are labelled
separately from settings demonstrated in a video.

The Pine source is stored as inert text. An indicator-only publication
establishes calculations and defaults, not a trade entry or exit. Protected,
invite-only, challenged, missing or empty-source publications keep any verified
metadata and record an explicit "Pine source unavailable" gap. With no
configured provider or snapshot, the member stays limited with a retry hint.
Live TradingView access is intentionally outside CI.

A Pine-only experiment does not require the media worker or the video analyzer;
only the configured final writer must be ready. The readiness payload reports
`media_ready`, `writer_ready` and `video_ready` separately.

Without a configured provider, attach an authorized snapshot to the member and
then retry the same job:

```bash
curl -X POST "$BASE/api/experiments/imports/$JOB/sources/s01/snapshot" \
  -H 'Content-Type: application/json' \
  --data-binary @snapshot.json   # {"pine":"…","publication_id":"PUB;…","revision":2,
                                 #  "title":"…","author":"…","visibility":"open"}
curl -X POST "$BASE/api/experiments/imports/$JOB/retry"
```

The attachment is bounded to 512 KiB, stored beside the member as
`snapshot.json`, and recorded with `acquisition="snapshot"`. It does not bypass
visibility checks: protected/invite-only snapshots keep their metadata and an
explicit Pine gap unless the operator supplies authorized source text.

### Reader-first rollout

Ship the compatibility readers and migration first with
`EXPERIMENTS_MULTI_SOURCE_ENABLED=false`, deploy the sibling observation hook,
drain old workers, then enable ordered writes. Verify a copy of the target store
without touching live state:

```bash
.venv/bin/python scripts/verify_experiment_rollout.py --store-dir <store-copy>
```

The command is read-only and reports reader/migration state, the sibling hook,
snapshot support, this host's media/analyzer/writer readiness, and any blockers.
`activation_ready` covers the shared-code contract; `environment_ready` covers
this host. Production activation and live provider access remain operator
actions and are not performed by CI.

### Publication, partial evidence and retry

- All members usable: the writer runs once on the ordered set. The documents are
  published as `completed`, `coverage=full`.
- Some members usable: the job parks as `awaiting_partial_decision`. The folder
  shows which member is missing and offers **Retry incomplete sources** and
  **Publish available evidence**. Partial publication records every omission,
  produces a document-only experiment, and blocks replay.
- No usable primary evidence, cancellation or invalid writer output: the folder
  and diagnostic evidence are retained, but no generated catalog entry or
  document pair is published.

`Retry` keeps the same parent and member IDs, increments the attempt and reuses
verified members; only failed or limited members are re-fetched. The displayed
attempt and progress revision fence partial publication, so a stale or
concurrent action loses. After either publication path completes, Retry returns
the existing completed-job conflict. Up to eight jobs may be queued or active;
parked jobs do not consume that limit or lease recovery.

`EXPERIMENTS_IMPORT_SLOTS` (default 3) sets how many folders may run at once —
each running job holds one `worker-N.lock` slot in the store directory, so
raising it analyzes several folders in parallel and lowering it to 1 restores
strict machine-wide serialization. `EXPERIMENTS_IMPORT_CONCURRENCY` (default 2)
sets how many sources inside one folder are prepared at once; each source is
mostly waiting on the analyzer and writer subprocesses, so a small pool is safe.

The database insert is the publication boundary: the writer payload is staged
and validated first, one generated row is inserted in a fenced transaction, and
only then are the root exports materialized atomically. Missing or drifted root
documents are repaired from the committed payload on read.

Synthesis sends the merged finding ledger, every observation and every member's
title, description, transcript and analyzer draft. The prompt budget follows the
provider (1.2M characters for the Command Code CLI, 300k for the API providers)
and `EXPERIMENTS_GENERATION_CONTEXT_CHARS` overrides it. A folder whose merged
evidence still exceeds the budget has its longest transcripts and drafts cut
proportionally per member — each cut is marked inside the text and recorded in
the provenance as `context_trimmed`, so nothing is dropped silently and the full
text stays in the member artifacts. If the evidence cannot fit even then, the job
blocks instead of generating from partial input.

Folder layout for a mixed experiment:

```text
sources/<job-id>/
  writeup.md
  33ai-integration.md
  source.json                  # Published record, document/finding hashes
  findings.json               # Merged findings, citations, conflicts, gaps
  rules.json                  # Only when the daily replay contract passes
  evidence/s01/               # Video
    manifest.json, evidence.json, video.mp4, video.description,
    transcript.json, transcript.txt, frames/, video-analysis.md, findings.json
  evidence/s02/               # TradingView publication
    manifest.json, metadata.json, source.pine, findings.json
```

Each member `manifest.json` lists logical relative paths, media types, byte
lengths and SHA-256 values. The experiment evidence digest is derived from
member IDs, identities, outcomes and manifest hashes; it is independent of the
generated documents. A single-video submission keeps its historical flat layout
and still records an `s01` manifest.

Open **Source & plan** to watch the saved video
beside the writeup and integration plan, select dates/market and click
**Start selected experiment**. Generating an experiment does not start a
historical run. **All folders** remains available for the original batch flow.
Saved batches retain frozen source lists and documents when new URLs are added.

## Delete or hide a folder

Select a folder and click **Delete** in its header. A URL-generated folder is
deleted permanently: its catalog entry, saved video, generated documents,
workspace, revisions and PostgreSQL writeup versions are removed, together with
the import job that produced it. A folder that ships with the app
(`core/experiments/sources.json`) cannot be deleted, so **Delete** hides it
instead; it stays out of the sidebar and catalog until it is restored.
`POST /api/experiments/sources/<id>/restore` unhides an archived folder.

Saved batches keep their frozen source list and results after a delete, so old
batch views and exports continue to work. A folder that is still generating must
be cancelled before it can be deleted. Deletion requires the same web login as
the rest of the page.

## Edit a writeup and compare versions

Open **Source & plan → Writeup → Edit**. Enter your name and an optional change
note, then save the Markdown. **Version history** lists the newest version first.
Select a version to read it, use **From** and **To** to compare any pair, or choose
**Restore as new version** to save an earlier body with a new version number. The
diff shows line numbers on both sides and marks an unterminated final line.

Before using the Experiments page with this release, apply the PostgreSQL
migration using the same database configuration as the web process.

```bash
.venv/bin/python scripts/setup_experiment_writeups_db.py
```

The `experiment_writeups` schema stores the edit history per source ID. Each
save or restore appends metadata and reuses an existing body for the same SHA-256
within that source. The manifest in `core/experiments/sources.json` and the
published generated-source payload supply version 1 and its provenance.
`ExperimentService.source()` resolves the latest PostgreSQL row and uses
version 1 when the source has zero rows. On-disk `writeup.md` exports retain
the original publication. Back up the PostgreSQL schema alongside the source
and workspace stores.

Each strategy revision retains its writeup SHA-256 and version ID. Older pins
without an ID resolve version 1. Coding inputs, strategy validation, and
revision replay use the pinned body. Saved run exports retain their frozen
documents. The Writeup pane shows the current document by default, including
when opened from a saved run.

The catalog checks adapter approval against the current writeup and integration
plan. A changed hash blocks the previously reviewed adapter until re-review.
Preserve the original entry in `core/experiments/reviewed_sources.json` and add
`versions[writeup_sha256]` under the experiment number with the approved
`writeup_sha256` and `plan_sha256`. For a native evaluator, its checked
descriptor also needs the approved writeup hash. Generated rules use the
published writeup as their initial review basis. To explicitly approve the
existing rules for an edited writeup, record
`reviewed_sources[source_id].versions[writeup_sha256]` with the reviewed
`plan_sha256` and `rule_spec_sha256`. Restoring previously approved content
uses the existing approval for that hash.

For local PostgreSQL integration tests, set `EXPERIMENT_WRITEUPS_TEST_DSN` to
a test database whose role can create schemas. The tests create and remove an
isolated schema per test.

### Automatically runnable scope

Complete sources can generate `rules.json`, a validated data-only specification
consumed by `core/experiments/rules.py`. It supports explicit daily-equity EMA,
SMA, rolling high/low and Wilder ATR features, nonnegative lags, comparisons,
fresh crosses, and bounded AND/OR combinations. Entries and exits must both be
defined, with source evidence. There is no `eval`, generated Python, dynamic
import or shell command in this contract.

The execution book uses completed daily signals, next-session-open fills,
independent fixed-notional positions, one position per symbol/variant and
signal-condition exits. Existing fees, liquidity, PH ticks/lots, borrow policy,
holdout and end handling apply. This declared research account does not become
the source's portfolio sizing or a human-reviewed adapter. Brackets, intrabar
orders, trailing stops, risk-based sizing, intraday/derivative/profile/external
inputs, proprietary/repainting signals and discretionary patterns are outside
this compiler. A source that requires them gets its documents and a specific
blocker. Unsupported source filters or exits are never silently discarded.

Source/plan and rule hashes are checked before new runs. The batch stores the
full specification and its evidence alongside the original source interpretation.
Changing a generated rule or document without matching integrity records blocks
it, while previously saved runs retain their frozen version.

### Server setup

The analyzer defaults to the sibling checkout `../video-analyzer`. Set
`EXPERIMENTS_VIDEO_ANALYZER_DIR` to use a different trusted checkout. Install
its base dependencies in its own `.venv` with Python 3.11–3.13. The web worker
uses that interpreter and the analyzer's Python library directly. It reuses
verified local evidence with the Command Code backend. Install `commandcode`
on the web worker PATH or set `COMMAND_CODE_BIN`, then run `commandcode login`
as the worker user. Chapter extraction and summarization use Command Code.
The configured experiment provider still checks the draft and produces the
final documents and rules. If it fails, the
import stops and can be retried. Archived matches keep their existing writeups.

The downloader/transcriber is isolated from the main application:

```bash
python3 -m venv .venv-experiments
.venv-experiments/bin/pip install -r requirements-experiments.txt
.venv-experiments/bin/python scripts/experiment_media.py --check
```

`EXPERIMENTS_MEDIA_PYTHON` defaults to `.venv-experiments/bin/python`.
`EXPERIMENTS_GENERATION_PROVIDER` defaults to `command_code`, using the local
Command Code CLI in headless plan mode. Its default model is used unless
`EXPERIMENTS_GENERATION_MODEL` selects a Command Code model. The optional
`deepseek` provider reuses the existing
`DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` and vision-capable `DEEPSEEK_MODEL` (Flash).
[DeepSeek documents native frame/image support](https://api-docs.deepseek.com/guides/vision/)
through its Anthropic-compatible API; Pro is rejected because it does not read
images. Selecting `anthropic` instead uses `ANTHROPIC_API_KEY` and the existing
Claude vision model, independently of `VISION_CONFIRMATION_ENABLED`. There is
no silent provider fallback after an error. The optional vision-model override is
`EXPERIMENTS_GENERATION_MODEL` (blank uses the selected provider's model);
`EXPERIMENTS_GENERATION_TIMEOUT_SECONDS` defaults to 900 seconds for each
final writeup pass. The separate Video Analyzer draft has a one-hour limit.
Model/request identity and usage are retained in each generation record.
The analyzer receives no experiment provider key.
No key is returned to the browser or passed to the download/transcription worker. Settings
are exposed under **URL experiments**; changing storage requires a restart.

The worker accepts recorded videos up to one hour and 512 MiB. Downloads prefer
720p video (1080p and then any media are the fallbacks) because frames are still
images, and the post-download check decodes the first 20 seconds plus the
whole-file SHA-256 instead of decoding every frame twice. Speech weights
are downloaded into the experiment source cache on first use;
`EXPERIMENTS_WHISPER_MODEL` (default `small`) and `EXPERIMENTS_WHISPER_THREADS`
(default `min(8, cpus)`) tune transcription, which uses greedy decoding. Public HTTP(S)
requests, extractor redirects and DNS results are checked; local/private
addresses, credentials in URLs, custom ports, playlists and live streams are
rejected. No browser cookies or account credentials are imported. Readable
errors retain the evidence and identify what must be retried or supplied.

All import, status, retry, cancel and file endpoints require the existing web
login. File paths are confined to that job's directory. New URLs do not modify
`list.md`, the archived source bundle, history, Paper books or the immutable
pattern registry.

The generation API is `POST /api/experiments/imports` with `{"url":"…"}`;
poll `GET /api/experiments/imports/{id}`. New historical runs optionally accept
`source_ids` to run only selected experiments; an empty selection means all.

Validation:

```bash
.venv/bin/pytest -q core/test_experiment_imports.py core/test_experiments.py web/test_experiments_api.py
node web/test_experiments.cjs
```

## Archived experiments

Open **Experiments**, select US or PH, supply inclusive start/end session dates
and click **Start all folders**. A batch creates a separate result record for
each of the 449 archived writeups. Search or filter folders, then click one to
view positions, closed trades, signals, performance, trigger outcomes, logs and
**Source & plan**. Completed folders show their variant's **Net P&L** in the
sidebar and are sorted by it, highest first; folders with multiple variants
report their best variant and name it. Folders without trading metrics keep
catalog order below them. That tab plays the folder's saved video, with
the writeup and integration plan beside it. Click a symbol to open the same
chart viewer used by Paper, using this batch's frozen data and saved record
levels. The chart shows signal and fill dates, execution prices and the exit
reason. Expand **Saved signal evidence** to inspect the values recorded at the
decision. Native price indicators such as EMA pairs and breakout channels
are drawn when their decision-day readings match the saved evidence. VWAP,
RSI and DII can be toggled as optional chart overlays.
Complete folder evidence is downloadable as JSON Lines once the folder
finishes; failed/cancelled/interrupted folders export their explicitly labeled
retained partial results.

Each runnable folder uses a trade simulation. A run can finish with zero
fills if it has no executable entries in the selected window. In US runs,
048, 056, 110, 145 and 353 use intraday fills and the execution conventions
listed in their folder details. In PH runs these five use their daily rules
because the intraday history reader serves US symbols. Earlier batches display
the results saved under their original rules.

For independent fixed-notional books the sidebar also shows net P&L as a
percentage of peak concurrent entry cost measured at session closes. This
denominator includes the entry fees of positions held at each close.

The folder card and the header **Win rate** pool every closed trade in the
folder's trade variants (total wins / total closed trades), so a folder with
several books weights each trade once instead of averaging variant percentages.
The denominator is the **Closed trades** figure beside it, open positions never
count, and a folder with no closed trades reports no win rate rather than 0%.
The Performance tab keeps each variant's own win rate, matching its Trades rows.

**Performance → Cash-limited long portfolio** applies the batch's starting
cash to each completed fixed-notional variant separately. At each signal
close it reserves one full position budget per queued BUY, in alphabetical
symbol order. A skipped order stays skipped. An unfilled order releases its
reservation at the next session. A filled order uses its saved quantity,
price and fees, with unused cash available for subsequent decisions. Exit
proceeds become available for decisions at the exit session's close. Ending
equity includes cash and the saved marks of accepted open positions.
Training and holdout each start with fresh cash. The original research
book supplies the entry opportunities and exits, including its usual
suppression of additional entries while it holds a symbol.

## Source fidelity and current coverage

The catalog includes explicit daily research trading rules for 19 indicator-based folders.
Readiness is an explicit reviewed registry in `core/experiments/adapters.py`;
Markdown is never executed or converted into guessed trading rules.

| Folder | Implemented scope |
| --- | --- |
| 040 | Visible SPY daily example: prior-20-session high breakout, prior-10-session low or 2.5 Wilder ATR trail exit, next-open fills, 0.5% equity risk, finite cash, long-only. US only. |
| 406 | Separate 10/50, 8/21, 20/50 and literal 10/50-cross **OR** price-above-100-EMA panels. Cross-down exits, next-open fills, independent fixed-notional positions. |
| 115 | Short at the next US session open after daily resistance consolidation and bearish engulfing. The weekly/daily interpretation uses confirmed weekly swings, a stop above the rejection high, and a target at the next lower support. Assumed borrow is required. |
| 048, 184 | Three-candle outer-wick gap geometry and midpoint. Folder 184 uses the writeup’s additional geometric definition. |
| 056, 145 | Rolling Z-score extremes and trend context. |
| 353, 368 | Fresh bullish EMA alignment (353), SMA crosses and prior-range breaks (368). |
| 414, 431 | EMA arming or context crosses. Retest and structural confirmation remain unresolved. |
| 004, 025, 110 | EMA34 channel, EMA9/20/50 layout, and previous-day range and midpoint respectively. |
| 120, 167 | Stochastic 5/3/3 readings from the same tutorial. Trendline anchors and extreme bands remain discretionary. |
| 258, 311, 394, 400 | DEMA200, MACD12/26/9, or SMA9 as specified in each folder. Additional source filters remain unresolved. |
| 385, 433 | Daily candle body, wicks, and range. |

Of the 449 archived folders, 427 have catalog blockers. Two implement specified trading rules, 115 trades a documented daily-equity adaptation, and 19 trade indicator-based research rules. These 19 use fixed notional, enter at the next eligible open, and schedule an exit after 20 sessions. Each catalog entry identifies its trigger. Folder 431 buys a bullish EMA50/200 cross and can short a bearish cross when borrow is enabled. The Trade DNA parameters freeze a 12-week lookback, two overlapping consolidation candles closing within 1% of resistance, a daily engulfing body at least as large as the prior 20-body mean, a 0.1% stop buffer, and at least 1R of room at confirmation and fill. A same-bar stop/target ambiguity resolves to the stop. These thresholds and the weekly/daily pairing are research choices.

The UI exposes each adapter's exact scope, parameters, operational assumptions
and remaining limitations before a run. Unknown/default-only formulas,
intraday/tick sequences, profiles/footprints, options, external positioning
feeds, repainting outputs and non-trading sources stay blocked as applicable.

## Execution and data

Daily data always comes through `data/history.py`, as described in
[daily-bars-api.md](daily-bars-api.md): the history owner reads local PostgreSQL;
other processes use the existing authenticated HTTP client. There is no CSV,
Yahoo or TradingView fallback and no ingestion/repair. Symbol enumeration is a
current market snapshot; historical membership/delistings and provider
corporate-action adjustments are unverified. PH storage keys retain `.PS`.

Each symbol is loaded once per batch without a newest-N cap, validated, cut at
the selected end session/last completed session, then shared among eligible
folder adapters. Earlier bars warm indicators only. A same-timestamp
conflict, a non-finite value, a transport failure, or a symbol with no
usable bar fails that symbol and is reported. A folder that still evaluated
other symbols stays complete, with those symbol failures counted in
coverage. An invalid print drops that
session only. Identical copies collapse. When a 09:30 daily bar shares a
session with a local-midnight or other extra print, the 09:30 bar is kept.
An empty enumeration is treated as an unavailable/empty-universe error because
the existing facade folds enumeration failures into an empty list.

Close signals fill at the next observed open within the requested range.
The last signal is unfilled if no later eligible bar exists. Positions can
remain marked open at the end or be liquidated at the last observed close,
with an explicit liquidation reason. Fees and slippage apply to actual fills;
open-position marks include entry fees, without claiming an unobserved closing
fill. PH quantities use historical board-lot dates. Cross-only EMA strategies
do not receive invented stops or targets. Their independent fixed-notional
accounting does not model finite portfolio cash or exposure; the SPY example
uses its own finite-cash risk model. Variant capital/results are never pooled.

In historical revisions, neutral studies record measurements and directional event studies report 5- and 20-session outcomes from the next open through the horizon close. Missing sessions and unfinished windows are censored. Historical batches keep their original frozen policy, including the old 20-session proxy and its P&L.

## Storage and lifecycle

`EXPERIMENTS_STORE_DIR` defaults to `logs/experiments`, resolved against the
repository root. This independent SQLite run store contains compressed source
snapshots, requests, validated OHLCV snapshots/digests, per-folder records and
paginated evidence. SQLite stores experiment artifacts; it does **not** replace
PostgreSQL as the history provider. Live Paper books, the pattern registry and
history data are not written by the experiment service.

Hidden folders are recorded in the same SQLite store
(`experiment_hidden_sources`), so hiding an archived folder does not edit the
committed manifest. Deleting a generated folder removes its `generated_sources`
row, its `sources/url-*` and `harness/url-*` directories, and its workspace,
revision, validation, coding and comparison rows. Saved batches are never
rewritten by a delete.

One batch runs at a time across processes sharing this store. A dedicated
heartbeat renews its lease; expired work is marked interrupted, retaining
partial evidence. Cancellation is checked between symbols/adapters and inside
replays. An explicit new Start retries with a fresh request key; automatic
replays against changed data do not occur. Idempotency keys deduplicate an
identical submission and reject reuse with different inputs. Browsers reconnect
to saved runs by ID. Storage and batch coordination are local to one web host;
multi-host run coordination is not implemented.

`core/experiments/sources.json` bundles all writeups/plans because
`indicator-vides/` is gitignored. Rebuild it after source edits:

```bash
.venv/bin/python scripts/build_experiment_catalog.py
```

Existing run manifests retain their original source text/hashes. Engine and
dataset hashes, costs, market, date range and universe are recorded with each
batch. No schema setup or new dependency is required. Deploy/restart the normal
web application to expose the new route; no systemd/cron files are changed.
`reviewed_sources.json` pins each runnable adapter to its reviewed writeup and
plan revisions. Rebuilding a changed source bundle blocks that adapter until
its implementation, tests and pins are reviewed together; it cannot silently
reinterpret an existing strategy.

## Adjust an experiment

Open a folder and choose **Adjustments**. DeepSeek Harness opens that folder's
workspace and resumes its latest active session. Use the harness sidebar to
open another session for the same folder or start a new one. Each folder keeps
its own workspace and conversations across reloads.

The first visit copies the selected experiment revision's strategy and notes,
along with its pinned writeup and integration plan, into the folder's working
directory. Later visits reuse those files. A folder with a standalone evaluator
also gets a copy of its Python and Pine source, when available, under `native/`.
Those files can be edited in the workspace for review. Production native runs
continue to use the engine's registered evaluator.

Update `writeup.md` and `plan.md` in Adjustments alongside strategy changes.
**Source & plan** reads the workspace edits when opened. Use **Show published
documents** to view the original source records and their writeup history. Saved
batches open with the published view and offer the same workspace toggle.
Workspace document edits live alongside the strategy while published source
hashes and saved run manifests retain their existing provenance.

**Backtest strategy** snapshots `notes.md` and either `strategy.py` or
`rules.json`, then validates and replays that exact revision using the dates,
universe, and execution settings in the batch form. Open the result tabs to
inspect the run. The backtest action uses the daily strategy contract.
[DeepSeek Harness setup](deepseek-harness.md)

### Verify Python isolation

The Python evaluator uses the Bubblewrap, `prlimit`, libseccomp and delegated cgroup v2 setup shared with the pattern editor. Configure `PATTERN_EDIT_CGROUP_ROOT` and `PATTERN_EDIT_WORKER_PYTHON` for the web process. Install the application’s NumPy and pandas dependencies in that worker environment. Verify a reviewed Python seed with **Backtest strategy** on the configured host before relying on Python drafts there. The data-only rule compiler remains available when isolation is unavailable. [Pattern editor sandbox setup](pattern-editor-operations.md)

### Legacy revision export API

Run the web process from a writable checkout on a named local branch, with `git`, `user.name` and `user.email` available to its service account. A copied deployment without Git metadata displays the capability error. A saved revision needs passing validation and a completed, uncancelled run under its exact bundle hash. Zero-trade runs qualify when the replay completed.

The workspace, coding, comparison, and Git export APIs still serve existing
callers and retain their saved records. The harness keeps its own conversations
and working files. The revision export API writes the strategy, notes and
provenance manifest under `experiment_strategies/<source-id>/`.

## Adding a source adapter

Resolve that folder's gaps first. Register its reviewed definition and causal
feature/order logic in `adapters.py`, with exact scope, parameters, warm-up,
assumptions, market/universe eligibility and remaining limitations. Add numeric
fixtures and prefix-invariance tests. Stateful sequences must retain the
availability time of pivots/zones, and synthetic prices must not become fills.
Reuse math only after checking its formula against the source. Intraday,
profile, derivative and external-data branches require their own historical
input contracts rather than a daily-price approximation.

Validation commands:

```bash
.venv/bin/pytest -q core/test_experiments.py web/test_experiments_api.py
node web/test_experiments.cjs
```


### Daily execution capacity

The research proxy caps entries at 1% of the mean of up to 20 prior daily volumes and the corresponding mean traded value divided by prior close, using the tighter limit. A smaller entry cancels its remainder. Exits require sufficient capacity for the remaining position and retry at subsequent opens. The recorded full-day volume can invalidate an impossible fill after the fact, but never determines order size. The model has no auction depth or bid/ask history. Fees and slippage are explicit assumptions.


PH execution rounds buys up and sells down to a valid price tick before applying the dated board lot. The default broker scenario uses 0.3006% per leg before seller tax (0.25% commission plus VAT and exchange, regulatory and clearing charges). Seller tax is 0.5% before 2018, 0.6% through June 2025 and 0.1% thereafter. An explicit per-side override replaces this schedule. [PSE example](https://www.pse.com.ph/investing-at-pse/) · [2018 tax regulation](https://elibrary.judiciary.gov.ph/thebookshelf/showdocs/10/89788) · [2025 PSE circular](https://documents.pse.com.ph/CircularOPSPDF/CN-2025-0026.pdf)
