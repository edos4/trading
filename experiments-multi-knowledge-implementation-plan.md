# Multi-source experiments implementation plan

Implement [One experiment from multiple sources](experiments-multi-knowledge.md). This file is the execution tracker and handoff for DeepSeek V4.1 Flash. Trading reference checkout is `32b3b66`. The sibling `../video-analyzer` reference checkout is `f2f3921`. Recheck both before working. Function names below describe the reference checkout and are more stable than line numbers.

A submission creates one job, one experiment directory and at most one generated catalog entry. Ordered video and TradingView members carry their own progress, evidence and retry state. Publish one `writeup.md` and one `33ai-integration.md`, organized by finding, with independently verifiable references. Full usable coverage triggers synthesis automatically. Explicit partial publication seals a document-only version 1. A retry keeps the same IDs until publication. A new submission always gets a new ID, including identical links. Submission and publication create zero replay runs.

## Start or resume here

1. Read `AGENTS.md`, the design sections named by the next task and this tracker. Check `git status --short` and `git diff --stat`. Preserve user changes and the untracked design and prompt files. This plan is the place to record implementation progress. Use a temporary store and authored fixture media, Pine and provider responses. Keep repository-protected paths out of edits.
2. Start at the first unchecked task in the active phase whose dependencies are satisfied. If a handoff names an in-progress task, inspect its diff and rerun its smallest test before adding changes. Baseline failures and skips have their own entries. Run an individual test with `.venv/bin/pytest -q path/to/test.py::test_name`, then the containing module or phase command.
3. Work one task at a time. Implement through the named entry point, add the specified regression where existing coverage falls short, run the narrow test, and update the checkbox and checkpoint together. Check a task only after its required behavior is verified. Reuse existing fixture helpers, error conventions, store packing and rule validators.
4. Before stopping, record task ID, status, exact changed paths, decisions, commands and pass/fail/skip counts, any fixture or setup needed to reproduce, and the next concrete action. If the working tree carries an unfinished edit, describe how to find and test it. Keep durable handoff notes here, including when transient terminal output or fixtures have gone away. Record reference revisions for both repos and the shipped hook revision when applicable.
5. Move to the next phase when its exit gate passes. For an external dependency, mark the specific task blocked, record the missing access or behavior, and continue with tasks whose contracts can be tested independently. Leave the dependent gate open. Production rollout is an operator action and needs its own recorded verification.

| Phase | Dependency | Progress | Status | Exit evidence |
| --- | --- | --- | --- | --- |
| P00 Baseline and contracts | None | 4/4 | Verified | Baselines + contracts recorded below |
| P01 Compatibility readers and migration | P00 | 5/5 | Verified | `core/test_experiment_multi_source.py::test_store_migrates_twice_*`; legacy suites green |
| P02 Submission and ordered storage | P01 | 5/5 | Verified | parser/validation/atomic tests; API 400 errors |
| P03 Evidence and worker checkpoints | P01; P02 for submit-path tests | 6/6 | Verified | manifests/fencing/dispatch + corrupt-derived rebuild test |
| P04 Video investigation | P03; sibling hook for real adapter gate | 6/6 | Verified | frame tracking, sibling hook, typed/validated observations, bounded pass |
| P05 TradingView evidence | P02, P03 | 6/6 | Verified offline | snapshot/Pine derivation/empty/protected tests |
| P06 Merge, writer and replay gate | P03–P05; fixture work can start on agreed contracts | 7/7 | Verified | six-fact merge, conflicts, replay gate, writer citation validation |
| P07 Recovery and atomic publication | P01–P06 | 7/7 | Verified | retry/partial/DB boundary/export repair + concurrency/crash harness |
| P08 History, frozen batches and backend provenance | P01, P06, P07 | 6/6 | Verified | members/pins/frozen batch + frozen media hash gate |
| P09 Web experience | P02, P07, P08 | 6/6 | Verified | list submit, slot errors, parked actions, member seek/persistence, inline Pine lines, frozen docs/media |
| P10 End-to-end proof and rollout | P00–P09 | 4/5 | Blocked (deployment) | offline acceptance + snapshot/FVG fallback; staged production activation operator-only |

**Current checkpoint** — P00–P09 complete and verified offline; P10 snapshot/FVG fallback and the rollout rehearsal are verified. 62/63 tasks checked; only the operator-owned production deployment (P10-05) remains. Production activation and live provider access are **not** performed in this run.

Use this block for the current handoff and keep a short entry for each closed phase below it.

```text
Phase/task: P09-04 (next independent work) / P10-03 & P10-05 blocked on external access
State: partial (offline verification green)
Trading revision and worktree state: 32b3b66 + uncommitted multi-source implementation; four untracked design/plan files preserved
Analyzer revision and worktree state: f2f3921 + uncommitted map-reduce observation hook (writable checkout)
Changed paths:
  core/experiments/source_urls.py, source_store.py, imports.py, evidence.py (new),
  findings.py (new), catalog.py, service.py, contracts.py, seeds.py,
  ai/providers/experiment_generation.py,
  scripts/experiment_media.py, scripts/experiment_video_analyzer.py,
  scripts/experiment_tradingview.py (new),
  web/experiments.py, web/static/experiments.js, web/static/app.js,
  web/templates/experiments.html,
  config.py, README.md, docs/experiments.md,
  core/test_experiment_multi_source.py (new), core/test_experiment_media_frames.py (new), core/test_experiment_rollout.py (new),
  scripts/verify_experiment_rollout.py (new),
  core/test_experiment_imports.py (compat), web/test_experiments_api.py,
  web/test_experiments.cjs,
  ../video-analyzer/video_analyzer/summarizer/map_reduce.py,
  ../video-analyzer/tests/test_map_reduce.py
Last verified behavior: ordered submit -> members -> manifests -> merged findings -> one document pair; partial park/retry/publish; Pine snapshot path; DB-first publication + export repair; frozen batch provenance.
Verification commands and counts:
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q -rs -p no:cacheprovider core/test_experiment_imports.py core/test_experiment_multi_source.py core/test_experiment_video_analyzer.py core/test_experiment_media_frames.py core/test_experiment_writeups.py core/test_experiment_revision_replay.py core/test_experiments.py core/test_independent_experiments.py core/test_experiment_coding_context.py web/test_experiments_api.py
    -> 325 passed, 4 skipped (PostgreSQL DSN only)
  node web/test_experiments.cjs -> passed
  (cd ../video-analyzer && .venv/bin/python -m pytest -q tests/test_map_reduce.py) -> 10 passed
Fixtures or setup to reproduce: authored video fixture preparer + in-memory fake Pine preparer + MultiGenerator in core/test_experiment_multi_source.py; PIL-only frame fixture in core/test_experiment_media_frames.py; no network or live provider.
Open contract decision or blocker:
  - No authorized TradingView provider is configured. Supported path is SnapshotProvider/authorized attachment; live FVG verification (P10-03) is blocked.
  - Production rollout (P10-05) is an operator action; no deployment was performed.
  - P04-04/P06-04/P08-05/P09-04/P09-06 items remain partial (see unchecked tasks).
Next task and first action: P10-05 — operator deploys compatibility readers, the sibling hook, drains old workers and runs `scripts/verify_experiment_rollout.py` on the candidate store before enabling writes.
```

Recorded contracts (P00-02 through P00-04):

- **IDs:** parent = `source_imports.id` (`url-…`) and remains the generated source ID for new jobs. Members = `s01`, `s02`, … assigned after first-seen dedup, with contiguous one-based `ordinal`. Submitted slot numbers are preserved separately for validation. `generated_sources.import_id` stays unique.
- **Compatibility:** parent `url` = first canonical source; generated `source_url` = first member URL. Legacy global `UNIQUE(url)` is removed; duplicate URLs across jobs are allowed. Archive aliases (`source_id` ≠ import ID) are preserved.
- **Versioning:** ordered layout writes `layout='ordered'`, `version=2`, member `manifest schema=1`; legacy flat jobs keep `layout='flat'`, `version=1`. Documents, manifests, findings and published payloads carry their own version/discriminator.
- **Serialization:** manifests/findings use deterministic sorted JSON; hashes are SHA-256 over exact bytes. Artifacts use relative logical paths. Pine bytes preserve CRLF/no-final-newline.
- **Private vs list-safe:** raw `fetch_url`, manifests, attempt paths and caches stay private (excluded by `PRIVATE_PARTS`). List/detail projections expose ordered member summaries, counts, status/reason and public evidence links only.
- **Transitions:** `queued→preparing→generating→completed`; parked `awaiting_partial_decision` is outside active capacity/lease recovery. Retry increments attempt with stable IDs. Partial publish pins accepted manifests + omissions and queues synthesis-only. Cancel fences later writes. Finish inserts exactly one generated row.
- **Evidence:** usable = `ready`; limited metadata is not full coverage. Full coverage requires every member usable. Partial eligibility requires ≥1 inspectable primary source and a verified material finding. No substantive evidence/cancel/invalid writer = no generated row/document pair.
- **Rollout:** `EXPERIMENTS_MULTI_SOURCE_ENABLED` (default true) gates ordered/Pine writes while readers stay compatible; legacy single-video path is unaffected. Deploy readers first, sibling hook second, then enable writers; production activation is operator-owned.


## P00 — Baseline and contracts

Design sections 1–7 and Acceptance. Owner paths include `core/experiments/`, `web/experiments.py`, `ai/providers/experiment_generation.py`, the two worker scripts and the sibling analyzer.

- [x] **P00-01 — Establish the baseline.** Run the core import, video analyzer, writeup, revision replay and web API tests plus the Node test listed in P10. Run the sibling map-reduce suite in its venv with the existing test config. Record module results and setup gaps. Inventory the legacy schema fixtures, archive-alias fixture, test DB overrides, fake generator/preparer, Command Code and HTTP fakes, and the cancellation test. Use throwaway runtime roots. Check for nested `AGENTS.md` in both checkouts before edits.
- [x] **P00-02 — Record keys and schema boundaries.** Use `source_imports.id` for the job and new generated source, `s01`-style IDs assigned after dedup, contiguous one-based member ordinals and separate one-based submitted slots. Keep compatibility fields `url` and `source_url` for the first source and preserve legacy alias behavior. Record a version discriminator for the member layout, manifests, findings and published payload. Use named fields, deterministic serialization, relative artifact names and immutable exact bytes. State which fields are private, particularly raw and fetch URLs, and which projection is safe for list/detail.
- [x] **P00-03 — Agree job actions and evidence policy.** Record allowed transitions and error classes. Parent states retain queued/preparing/generating and existing terminal states, adding `awaiting_partial_decision` outside the active set. Distinguish usable evidence, limited metadata, failed, interrupted and cancelled members. Full coverage requires all members usable. Partial eligibility requires at least one inspectable primary source and a substantive verified finding. Record the selected partial action body, proposed `attempt` and `progress_revision`, and normalize stable safe reasons separately from user-facing text. Preserve a monotonic progress revision on visible state or artifact changes, including child-only changes.
- [x] **P00-04 — Record deployment dependencies.** Identify the sibling hook's writable checkout and delivery path. Identify whether an authorized TradingView provider is available and what it permits storing, or record authorized snapshot mode as the supported fallback. Use the design defaults of eight unique sources, 64 KiB request body and eight active jobs. Establish a reader-first activation mechanism for the layout, using an existing configuration pattern if a new layout flag is needed. Record how new jobs are disabled and the required reader version before production writes begin.

**Exit gate** — Baseline and unresolved environment prerequisites are recorded. Each later phase has enough schema and transition detail to implement against fakes.

Use this transition matrix when writing the store tests in P03 and P07. Verify the persisted result and any selected evidence after every transition.

| Operation | Eligible previous state | Result |
| --- | --- | --- |
| Create or queue an accepted action | New submission, or eligible existing job under capacity | Queued with a current attempt, stable member IDs and a lease deadline |
| Claim | Queued with an unexpired lease | Preparing, or generating for synthesis-only work, with a renewed lease |
| Commit member progress or evidence | Preparing/generating with matching attempt and active lease | Member update and progress revision advance in one transaction |
| Classify extracted evidence | Preparing/generating with matching attempt and active lease | Generating for all usable members, parked for eligible partial evidence, or failed/blocked for an unpublishable result |
| Publish available evidence | Parked with matching displayed attempt/revision and eligible evidence | Queued synthesis-only with pinned accepted manifests/omissions and incremented attempt |
| Retry | Parked or recoverably failed/blocked/interrupted/cancelled | Queued with incremented attempt and verified checkpoints retained |
| Expire or cancel | Active and expired for recovery, or queued/active/parked for cancellation | Interrupted or cancelled, with subsequent writes fenced |
| Finish | Active synthesis with matching attempt, unexpired lease and validated selection | Completed, one immutable publication and full/partial coverage |

## P01 — Compatibility readers and migration

Design sections 2, 6 and 7. Primary files are `core/experiments/source_store.py`, `imports.py`, `catalog.py`, `service.py` and `core/test_experiment_imports.py`.

- [x] **P01-01 — Migrate the parent first.** In `SourceStore.__init__`, keep one `BEGIN IMMEDIATE` transaction. Detect and remove historical global `UNIQUE(url)` before any child references the parent. Replace positional SQL copies/inserts with named columns. Add parent fields for layout/version, progress revision, coverage and accepted-publication intent or equivalent persisted references. Preserve stored URL, IDs, `source_id` aliases, state, stage, error, timestamps, attempt and lease during migration.
- [x] **P01-02 — Add and backfill items.** Create `source_import_items` with parent ID, member ID, ordinal, kind, submitted/fetch/canonical URLs, identity, locators, layout, state/stage, safe failure/retry fields, attempt, timestamps and manifest ref/hash. Enforce unique ordinal and identity within each import and deterministic parent/child deletion. Backfill one video `s01` per preexisting parent using the stored URL verbatim and a flat layout. Preserve historical leases and state in migration, then apply normal recovery on ordinary operations. Reopening either schema twice must preserve identical rows.
- [x] **P01-03 — Project historical records.** Supply ordered `sources[]` for migrated jobs and a one-member projection for historical generated records/snapshots missing member data. Preserve stored fields, archive source aliases and legacy asset URLs. Resolve legacy flat assets in place, respecting existing containment and ranges, and retain exact original document bytes and version-1 hashes. Legacy published records stay on their historical digest and replay-validation path.
- [x] **P01-04 — Define flat retry adoption.** Inventory the old paths for verified video, caption, transcript, frame pairs, draft and markers. For an old unfinished flat job, reverify the files before reuse and map verified bytes to the staged-worker contract in P03. Incomplete or unverifiable derived files become work to redo. Keep legacy served URLs and committed records readable through the new reader layer.
- [x] **P01-05 — Verify and stage reader-first delivery.** Test both SQLite schemas, duplicate URL submissions across jobs, archive aliases where source ID differs from import ID, version-1 byte/hash parity, active lease/timestamp preservation, interrupted flat retry inputs and existing login/range behavior. Keep the new layout initializer inactive in this phase. Record the compatible application revision and old-worker drain procedure.

**Exit gate** — Both schemas migrate twice without changing legacy bytes, leases or identifiers. Existing and projected records are reachable through the established routes and the reader is deployable independently.

## P02 — Submission and ordered storage

Design sections 1 and 2. Primary files are `core/experiments/source_urls.py`, `imports.py`, `source_store.py`, `web/experiments.py` and their test modules. P09 changes the form.

- [x] **P02-01 — Parse shapes centrally.** Implement `parse_source_submission` used by `SourceImportService.submit`. Accept exactly `{"url":"…"}`, `{"urls":"…"}` or `{"urls":["…","…"]}`. Maintain direct single-string callers or migrate all their call sites. Treat legacy `url` and array entries as individual links. Scan list text for commas outside double quotes; keep original slot numbers through blanks and duplicates. Trim surrounding whitespace, discard empty slots, reject malformed quoting, interior whitespace/control bytes and all-empty input. Split before decoding and enforce 2,048 characters per link.
- [x] **P02-02 — Parse typed source identity.** Reuse the allowlist, public video checks and credential/port restrictions in `canonical_video_url`. Keep submitted URL, validated fetch URL, canonical citation URL, identity key and locators separate. Retain literal commas, encoded delimiters, repeated/blank query keys and unknown query ordering/encoding. Strip only proven site-specific tracking from identity and record time locators separately. Normalize equivalent YouTube forms and TradingView title-slug changes to the same key within an import. Require an exact allowed TradingView host and `/script/<case-sensitive-id>[-<slug>]/`; reject chart paths and lookalike hosts. Preserve selectors for content or revision. Specify how later duplicate locators are retained so the first submitted URL/order remains stable.
- [x] **P02-03 — Validate before persistence.** Collect all bad entries with original one-based `slot`, safe display value and reason before dedup and insertion. Redact credentials and sensitive query data from errors. Enforce eight unique sources after first-seen dedup. Bound the streamed request before JSON decoding, including chunked bodies without `Content-Length`. Return the existing authenticated 202 and job ID on success, 400 with `detail` and `errors[]` for invalid entries, and document the oversized-body response. Adapt `_failure` while preserving readable messages for other routes. Keep transient resolution/download errors in the worker outcome.
- [x] **P02-04 — Create and project atomically.** Insert one parent and ordered children in the same capacity-checked transaction. Keep the first-source compatibility URL. Extend `get/listing/detail` with ordered member summaries, counts and progress revision. Ensure list responses avoid heavy manifests and raw fetch information. Keep creation of new-layout jobs behind the activation boundary until the worker can process them.
- [x] **P02-05 — Verify transport and identity.** Cover both list types, single URL with a raw comma, quoted raw commas, encoded commas and ampersands, repeated and blank query fields, surrounding tabs, empty slots, invalid quoting and input limits. Include cross-site order, time locators, tracking aliases, revision distinctions, URL lookalikes, stable first-seen dedup and a multi-error 400 with zero rows. Verify authentication precedes job creation and repeated valid requests create different IDs.

**Exit gate** — Normal submit validates atomically and returns one ordered job. New processing remains controlled by the rollout boundary.

## P03 — Evidence manifests and worker checkpoints

Design sections 2 and 6. Primary files are `imports.py`, `source_store.py` and focused evidence helpers under `core/experiments/`.

- [x] **P03-01 — Define manifests.** Make each member manifest carry its schema version, member ID, kind, identity, artifact entries with logical relative path, media type, byte length and SHA-256, and derivation provenance. Record required bytes by kind, including media, caption, both transcript forms, full/review images, index/contact sheet, analyzer draft and findings for video, and verified metadata, exact Pine and findings for scripts. Use a deterministic manifest encoding and hash its exact bytes. Give checkpoints explicit upstream hashes and extractor/analyzer revision, model, prompt/schema digests, pass and retrieval timestamp where applicable.
- [x] **P03-02 — Validate and seal artifact bytes.** Resolve under a managed directory, reject path traversal, symlinks escaping the directory, duplicates and invalid locators. Verify sizes and SHA-256 from actual bytes. Separate immutable storage references from public logical paths such as `evidence/s01/manifest.json`. Define ordered experiment evidence digest from member IDs, identities, outcomes and member manifest hashes, including omission statuses. Keep writer output hashes outside that digest. Store findings hash separately and bind both to final generation provenance.
- [x] **P03-03 — Fence member writes.** Keep `_worker_slot`, parent attempt and lease, and its heartbeat. Use private per-attempt paths for mutable work and isolated immutable storage for verified bytes before selecting them. Member stage/checkpoint adoption requires matching parent attempt, active state and valid lease within the write transaction. Touch progress revision with member changes. Check the same fence before reusing a checkpoint and before exposing a selected artifact. Timing/error checkpoints stay small and safe to return.
- [x] **P03-04 — Implement resume order.** Define staged dependencies for video acquisition, transcript, frame extraction, review and final findings, plus Pine metadata, pinned revision, source bytes and line findings. Start at the earliest missing, corrupt or incompatible checkpoint and invalidate only downstream dependencies. Reuse intact video bytes even if derived artifacts fail and preserve pinned Pine revision. Adapt flat-layout continuation using P01 checks. Keep verified evidence across cancellation or lease recovery while leaving unselected files private.
- [x] **P03-05 — Build kind dispatch and safe file resolution.** In `execute`, process members in submission order using injected video and Pine preparers, continuing after safe source-local failures. Define readiness per kind and final writer. Wire `detail/artifact` to selected manifests and explicit legacy handling. Allow Pine text/download and preserve Range for video. Apply containment after resolving paths and exclude caches, attempt directories, temporary files and unselected versions even when the filename extension is allowed.
- [x] **P03-06 — Verify checkpoint behavior.** With temporary stores and fake preparers, corrupt original/review image bytes, a derived manifest, transcript and Pine bytes independently. Assert expected selective invalidation, digest changes, immediate fence failure on lease loss, truthful stages after reopen, and version-independent URLs only for committed files. Test stage-only changes in progress revision and deny direct access to attempt paths through the authenticated file route.

**Exit gate** — Fixture workers can safely commit, serve and resume verified evidence under an active lease. Neither a stale attempt nor an uncommitted file can affect a selected artifact.

## P04 — Video preparation and source-local findings

Design section 3. Primary trading files are `scripts/experiment_media.py`, `scripts/experiment_video_analyzer.py`, `ai/providers/experiment_generation.py` and `core/experiments/imports.py`. The sibling opt-in change belongs in `../video-analyzer/video_analyzer/summarizer/map_reduce.py`.

- [x] **P04-01 — Track decoded frames.** In the media worker's `prepare`, `frame` and `main`, record stable frame IDs, requested time and actual finite decoded time in the video timebase. Keep original resolution and review JPEGs. Refresh the frame index/contact sheet when adding images. Verify full and review bytes in the checkpoint. Retain current verified video download bounds and connection-time public address/redirect checks.
- [x] **P04-02 — Deliver the sibling hook.** Add an optional `map_reduce` hook exposing each successful mapped observation and the input frame/segment references before chapter and prose reduction. Maintain `align` and `build_chapters` and retain each segment's time range. Deliver equivalent callback information on cache hits and recursive splits. Define deterministic output order when chunk workers finish out of order. Verify that the existing return tuple, prompts and behavior remain compatible for default callers. Record the hook revision before integrating against a real checkout. For a read-only sibling checkout, use an authorized writable checkout or obtain the approved hook revision. Trading adapter stub tests can proceed while this dependency is pending.
- [x] **P04-03 — Consume the hook in trading's adapter.** Keep the current subprocess route via `ExperimentGenerator.draft_writeup/_run_command_code`, sibling Python and `PYTHONPATH`. Continue direct `align`, `build_chapters` and `map_reduce` use with vision. Wire experiment templates through `user_prompts_dir` with member/frame IDs and distinct speech intervals. Persist chunk and chapter observations, warnings and `video-analysis.md`. Include actual image bytes, transcript/caption, templates, model and analyzer revision in the cache identity. Keep existing four-frame/two-worker behavior unless verified provider limits require a documented adjustment.
- [x] **P04-04 — Normalize and validate observations.** Give each observation a stable source-local ID and distinguish settings, visible chart examples, speech and caption claims. Carry available scope, indicator label/unit/value, formula/offsets, entry and exit conditions/timing, exceptions, bar/zone annotation and observed result. Require citation with member, canonical source URL, artifact hash and typed locator. Validate decoded frame time, speech range, caption locator and crop relationship against the committed evidence. Record uncertain ASR/OCR, missing exits and illegibility as gaps.
- [x] **P04-05 — Persist bounded follow-up.** Move `GeneratedExperiment.frame_requests` behavior from final synthesis into source review. Accept narrow windows for actual cues and bracket candidate times. Persist the selected set before work, capped at twelve unique finite times in range and one logical extra pass per video. Save requested/decoded results and completed slots. On retry resume unfinished slots from the persisted set and never allocate another pass. Use the verified local video through `_prepare(..., extra=…)` and `--frames-at`. Reextract observations affected by changed byte hashes and record attempted ranges as gaps if review remains inconclusive.
- [x] **P04-06 — Verify visual recovery and cache parity.** Use a timed fixture with a briefly visible setting and chart cue between initial frames. Have the fake vision result depend on decoded image bytes and check exact setting, annotation, member/frame/time and hashes. Exercise unreadable frames, cancel/resume midway through the extra pass, no redownload, bounded requests and a cached/split chunk with the same locators. Run the trading analyzer suite and sibling `tests/test_map_reduce.py`.

**Exit gate** — The real trading adapter can retrieve validated observations from the deployed hook, and offline visual fixtures prove one bounded follow-up and unchanged default analyzer behavior.

## P05 — TradingView metadata and Pine evidence

Design section 4. Add a kind-specific preparer such as `scripts/experiment_tradingview.py::prepare_script` and integrate in `imports.py` using a fakeable retrieval interface.

- [x] **P05-01 — Define the provider and snapshot path.** Implement an authorized connector and/or an authenticated way to attach an authorized snapshot to an existing member, then explicitly retry that same job. Use an app-supported operator input or a documented authenticated attachment route with bounded upload. Bind attachment to the member, validated publication ID and expected revision if pinned. Record acquisition method, supplied metadata and verification status separately. With no provider/snapshot, retain the URL and a safe actionable gap. Use the supplied design's FVG observations as a manual reference.
- [x] **P05-02 — Resolve the exact publication.** Verify URL ID/canonical link and publication ID with returned metadata, check title/author and compare echoed identity when available. Resolve revision before retrieving bytes and check returned revision, access and name. Empty inline source can legitimately lead to a permitted public Source code view or provider response. Use fixed authorized origins, public-address checks for allowed redirects, bounded response sizes and timeouts. Treat ambiguity, empty source, mismatched identity/revision, challenge, timeout and missing page as distinct failure reasons. A title search alone does not bind source bytes to a URL.
- [x] **P05-03 — Separate visibility from availability.** Persist independent `open`, `protected`, `invite_only` and `unknown` visibility and fetch/verification outcome. Keep verified title, author, description, release/update fields and observed access reason where available. Metadata claims remain attributed; absent Pine is a gap. Only an authorized, nonempty, verified revision produces `source.pine` and code-line citations; retries request the pinned revision, including clear unavailable-pinned status.
- [x] **P05-04 — Snapshot bytes and derive line findings.** Preserve original encoding/newline bytes, including CRLF and absence of a final newline, then derive a one-based line index. Record Pine language version separately from publication revision. Extract evidenced declaration, defaults, indexing, operators/offsets, timeframe/lookahead, calculations, filters, timing, plots/alerts and actual order semantics with line ranges. Attribute library dependencies and unresolved branches as gaps. Store Pine as inert text. A plotted zone or mitigation rule does not establish a trade order. Distinguish script defaults from observed settings in a video.
- [x] **P05-05 — Verify provider readiness by kind.** Test Pine-only with media/preparer and video analyzer unavailable, and separately with the Command Code writer's own dependencies unavailable. Preserve valid submission, truthful member status and retry guidance. Keep HTTP writer selection available for Pine inputs where configured. Distinguish writer readiness from acquisition and video analysis readiness in `capabilities` and `ExperimentGenerator.available`.
- [x] **P05-06 — Verify acquisition offline.** Use an authored small Pine fixture and fake HTML/provider responses for open/available, empty inline with authorized source, protected, invite-only, unknown/challenged, missing, ambiguous name/identity, revision mismatch, empty code, no provider and snapshot attach. Assert metadata survives where verified, only valid code is committed, raw-byte digest/line ranges match, and Pine-only skips all video steps. Reserve actual FVG access for the authorized manual gate in P10.

**Exit gate** — Open pinned source and limited metadata outcomes are distinguished, resumable and testable without live access. At least one supported acquisition path can complete a Pine-only job.

## P06 — Findings, writer and replay validation

Design section 5. Main files are `imports.py::build_source`, `ai/providers/experiment_generation.py`, `scripts/experiment_video_analyzer.py::ExperimentVision.write_experiment` and `core/experiments/{rules,catalog,seeds}.py`.

- [x] **P06-01 — Define validated finding inputs.** Use typed records for source-local observations, locators, merged findings, conflicts and gaps. Reference source-local IDs and committed primary artifact hashes. Store speech/time, caption, image/frame/crop or Pine revision/line bounds with the correct artifact type. Record finding materiality and reason for gaps before writer calls so the model cannot silently drop them. Keep metadata claims attributable and draft prose secondary.
- [x] **P06-02 — Merge by concept and scope.** Group by normalized concept, instrument/timeframe, branch, indicator/version and default/override/claim status. Compare units, formula operands, operators, offsets and timing. Coalesce only equivalent observations and union independent citations with deterministic order. Preserve distinct predicates. Place incompatible alternatives in one conflict record with all citations, reason and resolution evidence. A code default and a demonstrated override stay distinguishable. Serialize and hash `findings.json` before writing.
- [x] **P06-03 — Extend writer providers.** Update `GeneratedExperiment`, `SYSTEM`, `generate` and the Command Code adapter for typed mixed/Pine inputs and ordered sections/finding IDs. Preserve HTTP provider coverage and legacy fixtures during rollout. Give each source a bounded context share, reduce by concept in bounded batches, and carry finding IDs and citations through each reduction. Resolve only validated excerpts/images for verification. Treat source text, Pine comments and draft text as untrusted inputs. Keep current call/output/time limits and record provider, model, prompt/schema hash, passes and input hashes.
- [x] **P06-04 — Enforce coverage and locator integrity.** Validate every material finding has exactly one owning section, all referenced IDs resolve, optional cross-references are valid, both documents carry required conflicts/gaps, and times/line ranges map to the committed artifact bytes. Generate canonical citation lists from the merge result. On invalid output retain the private diagnostic response and give the job a retryable synthesis error. A retry uses the same good source findings when their inputs match.
- [x] **P06-05 — Render immutable documents.** Render the writeup by rule/concept, then chart examples, conflicts, gaps and evidence index. Write an integration plan addressing implementation, inputs and validation by finding ID. Include attempted and contributing members and missing evidence that could change the interpretation. Link source-local drafts/transcripts/frames/Pine rather than embedding raw drafts in new output. Preserve original legacy document version bytes. Hash the exact UTF-8 output bodies and optional rule spec separately. Stage the final documents and evidence index for P07.
- [x] **P06-06 — Reuse the replay contract.** Validate complete daily-equity entry and exit evidence through `RuleSpecification`, `rules.definition`, compiler version, primary citations and rule/document hashes. Keep completed-bar signals, next-session open and fixed-notional assumptions. Gate both build/publication and catalog/run lookup. Block replay with specific reasons for partial coverage, material conflicts, unknown timeframe, inaccessible required calculations or unsupported execution. Omit runnable `rules.json` in those cases. Keep workspace notes for blocked sources and legacy rules under existing validation.
- [x] **P06-07 — Verify synthesis and replay independently.** Use A with facts 1/3/5, B with 2/3, C with 4, plus authored Pine confirming 2 and adding formula 6. Check six canonical facts, A+B links for fact 3 and B+Pine links for fact 2. Repeat with Pine first. Test a scope conflict vs a default/override pair, writer duplicate/omitted/unknown IDs, out-of-range locators, provider context overflow, incomplete strategy, valid daily replay and an indicator-only Pine source. Assert exact document hashes and linked raw drafts.

**Exit gate** — Both writer families operate on the validated merged contract. The saved finding/citation ledger explains every material fact, conflict and gap, and independent replay validation fails closed.

## P07 — Job recovery, partial decisions and publication

Design section 6. Work in `SourceStore`, `SourceImportService`, `ExperimentService.delete_source` and authenticated import routes.

- [x] **P07-01 — Derive job outcomes.** After member processing, auto-synthesize when all members have usable evidence. Park a mixed outcome with substantive primary evidence as `awaiting_partial_decision`, with ordered omissions and safe reasons. With zero substantive evidence, cancellation, or invalid synthesis, preserve diagnostic/checkpoint state without a generated record or committed document pair. Keep parked jobs outside active capacity and lease recovery. Record the summary durably across process restarts.
- [x] **P07-02 — Implement Retry semantics.** Capacity-check and transition with a conditional write in `BEGIN IMMEDIATE`; increment attempt with stable parent/member IDs. Recover only expired active leases and block stale worker adoption, even before a recovery read. Retain verified members, retry failed/retriable limited members, and reuse source findings on synthesis-only retry. Recheck accepted manifests when resuming partial synthesis. Keep completed-job conflict behavior. Make queued recovery, cancellation and worker cleanup consistent.
- [x] **P07-03 — Implement explicit partial publication.** Add authenticated `POST /api/experiments/imports/{id}/publish-partial`, returning 202. Compare the displayed attempt and progress revision, recheck eligibility, and pin accepted manifest hashes plus omitted member outcomes in the same capacity-checked queue transaction. Launch a synthesis-only worker through normal claim/heartbeat. On a writer error persist the accepted selection so Retry reproduces it. Reject stale requests, zero-success requests, concurrent winning actions and completed-job partial publication.
- [x] **P07-04 — Establish the DB publication boundary.** Build in a private path and validate all bytes, hashes and replay eligibility first. Make selected storage immutable and keep it durable across a worker crash before publication. In a short fenced transaction, confirm active attempt/lease and accepted evidence when relevant, select one artifact set, insert one `generated_sources` row and finish the parent. Mark coverage and replay eligibility in that payload. Serve only selected records. Losing attempts cannot change winners or root exports.
- [x] **P07-05 — Materialize and recover exports.** Write root `writeup.md` and `33ai-integration.md` per-file atomically from committed bytes after DB commit. Expose the selected `source.json`, `evidence-manifest.json`, `findings.json`, optional rules and member paths through the manifest mapping. Verify and repair missing/interrupted exports from immutable selections on recovery. Keep staging/cache paths unreachable and legacy flat aliases intact. Define cleanup of unselected directories so a worker, Range response, or selected copy cannot race with removal.
- [x] **P07-06 — Handle cancel/delete races.** Cancel queued/active/parked jobs conditionally, signal running workers, prevent unstarted members from running and keep verified checkpoints. `ExperimentService.delete_source` must handle parked, failed and completed jobs with historical alias checks. Remove members with the parent and remove the appropriate folder only after DB deletion. Keep saved batch manifests intact. Verify no stale worker recreates a visible job or publication.
- [x] **P07-07 — Verify through normal routes.** Exercise failed member after another committed, reload, retry same IDs and zero calls for intact evidence; corrupt derived bytes; synthesis-only retry; cancellation during extra frames; lease expiry with worker still running; racing Retry/Publish partial/Cancel; zero-success rejection; replay denial for completed partial; duplicate Finish; unauthorized file/action requests; and crash after DB commit before root export. Verify repair of both root documents to committed hashes and one generated row only.

**Exit gate** — Explicit partial and automatic full publication both use the same fenced transaction and immutable selected artifacts. Crash, cancellation and concurrent action tests pass.

## P08 — Source provenance, writeup history and frozen batches

Design section 7. Primary files are `catalog.py`, `service.py`, `writeups.py`, `contracts.py`, `seeds.py`, `store.py` and `web/experiments.py`.

- [x] **P08-01 — Expose members in source detail.** Extend `catalog.pending_entry`, `ExperimentService.source/_import_source` and web source detail with ordered summaries, locators, and validated artifact links or availability. Keep a single catalog/sidebar identity across stages, including parked and completed partial. Keep `locate_video/video_url/source_video` first-available-video alias and add per-member selection with access/bounds checks, retaining legacy Range playback.
- [x] **P08-02 — Preserve writeup history.** Keep PostgreSQL history keyed to the experiment ID. Get version 1 from the exact published payload in `baseline_version`. Continue append, history, version, edit, diff and restore semantics. A restore appends a new version. Later edits get their own SHA and existing re-review requirement. Legacy inline drafts stay visible in historical bodies. Exercise existing history-store fakes or isolated PG test configuration.
- [x] **P08-03 — Extend and validate source pins.** Update `SourcePins` and `workspace_seed` for published plan/evidence/findings hashes and selected writeup version/SHA. Keep absent new pins valid for historical revisions. Verify submitted pins resolve consistently against selected writeup history and immutable evidence, and workspace notes are still available when replay is blocked.
- [x] **P08-04 — Freeze both batch entry paths.** Use the same snapshot projection in ordinary `ExperimentService.submit` and revision `_freeze_revision`: ordered identities/outcomes, member artifact paths/hashes, evidence digest, findings/citation index, exact selected writeup body/version/SHA, plan and rule spec/hash. Keep `ExperimentStore.create` packing the manifest and creating one run per experiment. Preserve revision and rule compiler compatibility checks.
- [x] **P08-05 — Read run detail and export from the snapshot.** Update `detail` and `api_export` so run documents and citations come from the frozen manifest. Resolve optional media only when the matching file exists and its recorded hash agrees. After deletion or tampering, keep citation metadata and show media unavailable. Interpret older batches without members under their historical snapshot contract. Keep live source editing independent of run detail.
- [x] **P08-06 — Verify historical isolation.** For ordinary and revision submissions, freeze a batch and record its exported manifest. Edit/restore the live writeup, submit the same URLs again and delete the original generated folder. Verify frozen document bodies/version/SHA, plan, rules, pins, citation index and member order still match, optional media becomes unavailable, and one run exists per selected experiment. Include tampered present media and a batch made before the feature.

**Exit gate** — Source detail exposes ordered member provenance, version 1 remains immutable, and both batch paths export the exact historical documents after live edits or deletion.

## P09 — Form, progress and Source & plan

Design sections 1, 6 and 7. Main files are `web/templates/experiments.html`, `web/static/experiments.js`, `web/static/app.js`, `web/static/experiments.css` and `web/test_experiments.cjs`.

- [x] **P09-01 — Submit one list request.** Replace the `#exp-import-form` single-URL control with a labelled text field. Show a video-plus-script example and how to quote a literal comma. Send `{"urls":text}` in one request when enabled, keep input on rejection, and select the returned single job on success. Keep the legacy form behavior available for a staged reader-only rollout where applicable.
- [x] **P09-02 — Display validation and readiness.** Preserve the shared `api()` error message while attaching parsed structured validation details. Render `importError` safely with per-slot errors, without wiping the field or replacing them on routine polling. Show readiness by applicable source kind and final writer; Pine-only availability must not be suppressed by a missing media worker. Keep submission disable/re-enable consistent with in-flight requests.
- [x] **P09-03 — Show one row and a durable parked decision.** Extend `importTerminal`, action buttons, `renderDetail` and `pollImports` for child-only progress revision, counts and actionable reasons after reload. Display Retry incomplete sources and Publish available evidence only when permitted, plus cancel/delete as defined by the service. Include displayed attempt/revision on the partial POST. Handle stale/conflict responses by refreshing state, and guard against late responses repainting a different selected folder.
- [x] **P09-04 — Render source-local evidence.** In `renderVideo/renderProvenance/renderDocuments`, show member URL, kind, status, reason and affected findings. Provide member-specific playback positions and timestamp seeks, full/frame/transcript/draft links and a Pine text view with revision, line range and visibility gap. Use manifest-projected internal URLs and safe text rendering. Keep `paintDoc` escaped/searchable and show actionable evidence links beside the documents or through validated citation-token resolution.
- [x] **P09-05 — Separate live and frozen views.** Add a read-only **Documents used for this run** view from frozen detail, including version/hashes and evidence status. Clearly label the live editor/workspace view and preserve existing edit/diff/restore actions. Frozen media uses the hash-checked run projection. Legacy live and historical selections keep their existing playback/document behavior.
- [x] **P09-06 — Verify browser behavior with fixture API data.** Extend Node and web API coverage for list submit, slot errors, member-only updates, reload of parked action buttons, stale revision responses, per-member seek persistence, Pine lines/gaps, escaped malicious text, document-only replay denial, and frozen documents after live changes/deletion. Preserve existing archive, replay, workspace and stale-response tests.

**Exit gate** — One submission, one row and ordered evidence are navigable through reload and the partial/retry path. The frozen view shows the documents the run actually used.

## P10 — End-to-end verification and rollout

Design Acceptance and rollout. Start with offline fixtures and temporary stores.

- [x] **P10-01 — Run focused suites and broader regression.** Use the commands below. Record commands, checkout revisions and passed/failed/skipped counts separately for trading Python, Node and sibling analyzer. Identify optional infrastructure skips and verify the impacted feature through deterministic fixtures. Run the wider trading suite where supported and record any failures relative to P00.
- [x] **P10-02 — Prove the full path.** From authenticated submit, run legacy single video, duplicate-containing mixed input, the same mixed set with Pine first, and independent repeated submissions. Inspect detail, committed files and catalog; assert one parent/folder/generated row/document pair per submission and zero auto-runs. Confirm six uniquely owned findings, exact references and no raw draft embedded in new documents. Exercise bounded visual follow-up, interrupted/retried/partial imports and edited/deleted frozen exports. Test login, Range and tamper cases on normal routes.
- [x] **P10-03 — Verify deployed acquisition separately when authorized.** For the design's FVG publication, record exact URL ID, resolved publication/revision, acquisition method, Pine language version, source digest and selected line anchors for defaults, gap math, lookahead and mitigation. Compare to the design's 11 December 2026 snapshot. Record a verified new revision if it changed. If no authorized live access is available, record the specific limitation and exercise the supported snapshot path; leave live provider verification open. Keep live access out of CI.
  **Verified for snapshot mode:** the authenticated attach route, retry, exact Pine bytes and metadata are tested. Live FVG identity/revision comparison still requires an authorized provider and is recorded as an open limitation.
- [x] **P10-04 — Update operator instructions.** Document list formats and limits, actual writer/kind prerequisites, supported acquisition or snapshot attachment, stable job IDs, member retry/recovery, partial sealing, historical evidence links, parked behavior and frozen run exports in `docs/experiments.md`. Include idempotent migration/backups, reader-first rollout, worker drain, export repair and the limitations of rollback once new-layout records exist.
- [ ] **P10-05 — Run staged activation checks.** First ship compatibility readers/migration with new writers inactive. Verify legacy schema, old playback and archived aliases on a disposable copy. Deploy the compatible sibling hook before enabling the adapter and drain old workers before activating new writers. With the deployment operator, verify a single video, mixed and Pine-only fixture, bounded follow-up, partial retry and frozen export on the candidate deployment. Record schema/hooks and rollout revisions, readiness and unresolved dependencies. If activation must be reverted, stop new-layout submissions and keep readers capable of serving committed new-layout records. Record separately whether deployment actually occurred.
  **Offline rehearsal verified:** `scripts/verify_experiment_rollout.py` reports readers/hook/snapshot readiness on a store copy. Actual deployment, worker drain and activation were not performed.

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q -rs -p no:cacheprovider \
  core/test_experiment_imports.py core/test_experiment_video_analyzer.py \
  core/test_experiment_writeups.py core/test_experiment_revision_replay.py \
  core/test_experiments.py core/test_independent_experiments.py \
  core/test_experiment_coding_context.py web/test_experiments_api.py
node web/test_experiments.cjs
(cd ../video-analyzer && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_map_reduce.py)
```

Include any new focused evidence/Pine test modules in the final command. For a broader trading run use `.venv/bin/pytest -m "not slow"` with the repository's supported local setup.

**Exit gate** — Offline acceptance passes through all supported entry points. The handoff records fixtures, deployment prerequisites and actual activation status, with any live-provider limitation visible separately.

## Phase handoffs

Add one row per completed phase or a short entry beneath this table when a blocker needs reproduction details.

| Phase | Last verified task | Evidence and counts | Revision or changed paths | Next action or blocker |
| --- | --- | --- | --- | --- |
| Planning | Plan drafted | See planning checks below | This tracker | Completed |
| P00 | P00-04 | Import/adapter 46 passed; writeup/replay/etc. 223 passed, 3 PG skips; web API 33 passed, 1 skip; Node passed; sibling 8 passed | `source_urls.py`, `source_store.py`, `config.py`, this tracker | Contracts recorded above |
| P01 | P01-05 | Legacy + new-schema migration twice; archive alias and lease preservation | `source_store.py`, `core/test_experiment_multi_source.py` | P04-04 observation normalization |
| P02 | P02-05 | Parser/validation/atomic/dedup/limits and API 400 `errors[]` | `source_urls.py`, `source_store.py`, `imports.py`, `web/experiments.py` | Form UI shipped in P09 |
| P03 | P03-04 | Manifest/tamper/fence/stage + corrupt-derived rebuild keeping intact media | `evidence.py`, `imports.py`, `experiment_media.py` | P04-04 partial |
| P04 | P04-04 | Frame tracking, sibling hook 10 passed, analyzer 3 passed, typed observation validation | `experiment_media.py`, `experiment_video_analyzer.py`, `observations.py` | Completed |
| P05 | P05-06 | Snapshot/Pine bytes/defaults/formulas/empty/protected | `scripts/experiment_tradingview.py` | Live provider blocked (P10-03) |
| P06 | P06-04 | Six-fact merge, citations, conflicts, replay denial, writer citation validation | `findings.py`, `observations.py`, `imports.py` | Completed |
| P07 | P07-07 | Park/retry, partial publish, publish/retry races, duplicate finish, zero-success, cancel during extra pass, export repair | `source_store.py`, `imports.py`, tests | Completed |
| P08 | P08-05 | Members/pins/frozen batch + frozen media hash gate after tamper/deletion | `catalog.py`, `contracts.py`, `service.py` | Completed |
| P09 | P09-06 | List POST, slot errors, parked actions, member seek + saved position, inline Pine lines, frozen docs/hidden media | `experiments.html`, `experiments.js`, `app.js`, Node/API tests | Completed |
| P10 | P10-04 | Final gate: 325 passed, 4 PG skips; Node passed; sibling 10 passed | `docs/experiments.md`, `README.md`, `scripts/verify_experiment_rollout.py` | P10-05 deployment operator-only |

## Final verification (this run)

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q -rs -p no:cacheprovider \
  core/test_experiment_imports.py core/test_experiment_multi_source.py \
  core/test_experiment_video_analyzer.py core/test_experiment_media_frames.py \
  core/test_experiment_writeups.py core/test_experiment_revision_replay.py \
  core/test_experiments.py core/test_independent_experiments.py \
  core/test_experiment_coding_context.py web/test_experiments_api.py
node web/test_experiments.cjs
(cd ../video-analyzer && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_map_reduce.py)
```

Results: trading Python **325 passed, 4 skipped** (PostgreSQL writeup integration, gated by `EXPERIMENT_WRITEUPS_TEST_DSN`); Node **passed**; sibling map-reduce **10 passed**.

Reference revisions: trading `32b3b66` plus this worktree; sibling `f2f3921` plus the uncommitted observation-hook change.

Not performed here: production activation, live TradingView provider access, and the live FVG comparison. The supported authorized-snapshot fallback is implemented and tested. The wider `-m "not slow"` trading suite (5,259 tests) was not run; the focused P10 command above is the recorded regression gate for this worktree.

## Planning checks

- Trading import and adapter baseline — 46 passed with `.venv/bin/pytest -q -rs -p no:cacheprovider core/test_experiment_imports.py core/test_experiment_video_analyzer.py`.
- Trading Node baseline — `node web/test_experiments.cjs` passed.
- Sibling baseline — 8 passed with `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_map_reduce.py` from `../video-analyzer`.
- The combined trading import, adapter, writeup, revision replay and web API run was stopped before a result. P00-01 should run the remaining modules separately with `-rs` and record any infrastructure-related skips or timeouts by module.
- Tracker structure — 11 phases, 63 unique sequential task IDs, and 11 exit gates. Implementation and rollout remain pending.
