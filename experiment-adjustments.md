# Adjustments for Experiments

## Goal

Add a **Adjustments** tab beside **Source & plan**, with a separate coding workspace for each experiment folder.

**Describe a change → Generate → Review → Backtest → Save or redo → Commit.**

This is an implementation plan. Build the workspace on the existing Experiments page and keep the AI's edits in a revision belonging to one catalog source. A folder can have a conversation and saved notes even when its evidence cannot support a backtest.

## What the experiment folders contain today

On November 19, 2026, the local archive contained **449 numbered folders** from the original 464 URLs. Removing 15 folders without videos left gaps in the numbering. Every remaining folder has a video, transcript, sampled frames, `source.json`, `writeup.md`, `33ai-integration.md` and a `verified` marker. The archive audit matched all 449 markers to their video and writeup hashes. Each plan cites the writeup hash. All 449 writeup/plan pairs match the catalog shipped at commit `da4fc7c`. Runnable adapters also have separate review pins for both documents. [Archive verification](indicator-vides/VERIFICATION.md) · [Catalog builder](scripts/build_experiment_catalog.py) · [Runtime catalog](core/experiments/catalog.py) · [Adapter pins](core/experiments/reviewed_sources.json)

The local archive is Git-ignored. The web app loads archived prose from the tracked `core/experiments/sources.json` and combines it with published URL imports in SQLite. The shared adapter registry provides the executable logic for supported archive folders. Use the full catalog `id` (e.g. `406-qwerty-pi-research-1HHCmscLAJ`) to open a workspace, even on a deployment without the local videos. A new URL source has a `url-<hash>` ID and number `0`. An import that reuses an archive entry returns that entry's ID in the job's `source_id`. [Experiment service](core/experiments/service.py) · [URL import and archive reuse](core/experiments/imports.py) · [Source store](core/experiments/source_store.py)

### Which folders can run

The archive has **22 reviewed adapters across 16 families**. Of these, 2 implement the source strategy within a stated scope, and 20 trade a measured signal under the shared `research-hold20-v3` policy. The other **427** have catalog blockers, including 8 fitness clips. Before history and symbol checks, US admits **21** with the default short policy and **22** with assumed borrow. PH admits **20**. Folder 040 requires US/SPY and 431 is a US short-only study requiring assumed borrow. Derive eligibility from the current catalog and request each time. These counts exclude URL-generated sources. [Adapter definitions and families](core/experiments/adapters.py) · [Submission eligibility](core/experiments/service.py)

| Folder and source evidence | What a workspace can start from |
| --- | --- |
| [406 · Four EMA panels](indicator-vides/406-qwerty-pi-research-1HHCmscLAJ/writeup.md) | Four independent long-only variants. Preserve 10/50, 8/21, 20/50 and the fourth panel's literal **10/50 cross OR close above EMA100**, with cross-down exits. A prompt to use AND creates a user variant. |
| [040 · Visible SPY example](indicator-vides/040-tc-trading-lab-1F78oCvdjV/writeup.md) | Enter on a close above the prior 20-session high. Exit on a close below the prior 10-session low or a breach of the 2.5 × Wilder ATR(14) trail. The adapter fills at the next open and risks 0.5% of equity in a finite-cash account. Preserve the SPY universe and buy-and-hold control. |
| [414 · Cross, retest and hold](indicator-vides/414-bullsmeet-19WbUd99zf/writeup.md) | The clip waits for a retest. The adapter trades the EMA9/21 cross alone under a fixed-notional 20-session hold. Show the trigger, research exit and unresolved retest together. |
| [120 · Stochastic tutorial](indicator-vides/120-trading-chart-19zDRs1Ced/writeup.md) and [167 · Repost](indicator-vides/167-cryptology-1FQHTLNwzH/writeup.md) | Both test the same stochastic 5/3/3 cross. Keep both workspaces and their provenance. Group the shared `family_id` when counting trials. |
| [001 · Sector-to-stock selection](indicator-vides/001-raghee-horner-19vezVGc8Z/writeup.md) and [032 · IV walls](indicator-vides/032-keonehub-19RBXsRKJw/writeup.md) | 001 lacks a sector map, ranking window and mechanical entry/exit. 032 lacks the wall calculation and its inputs. Seed questions from those gaps. A user-defined daily proxy needs its own revision identity and assumptions. |
| [331 · Bodyweight routine](indicator-vides/331-bryan-lee-1GgNZPcfLx/33ai-integration.md) | Show the non-trading classification and retain notes. There is no trading baseline to seed or history to load. |

The **Proposed evaluation scope** in each plan helps explain what a blocked folder needs. For example, folder 044's three-loss stopping rule needs an independently defined trade stream. Use these descriptions to seed a conversation and use the runtime catalog to decide which actions are available. [044 integration plan](indicator-vides/044-woz-capital-1EWhW8wisH/33ai-integration.md) · [Shipped plans](core/experiments/sources.json)

| Proposed scope | Folders | Proposed scope | Folders |
| --- | ---: | --- | ---: |
| Evaluate a setup or indicator sequence | 263 | Obtain missing external data or instrument specifications | 10 |
| Specify a model or capture signals as issued | 75 | Record a non-trading fitness source | 8 |
| Annotate events or test a filter | 54 | Identify a tool or reproduce its annotations | 6 |
| Compare a research process | 30 | Test an account or risk policy on a supplied trade stream | 3 |

## 1. User interface

Add **Adjustments** immediately beside **Source & plan**. Each selected folder owns its conversation, drafts, saved revisions, and linked results.

The amounts in this example are illustrative.

```text
Folder: 406 — Four EMA crossover reference cards
Revision: Draft 3 · Saved baseline: Revision 1

GPT-6.2 Sol · Connected
Last request: ~$0.03 · Folder total: ~$0.42
Credit balance: Unavailable · Open billing

Describe what you want to change:
[Only enter when volume exceeds its 20-day average...]

[Generate change]

Conversation / explanation
Changed files / diff
Validation status

[Backtest draft] [Save revision] [Discard draft]
[Redo] [Commit saved revision]

Latest backtest:
Baseline | Candidate | Difference
[Open full results]
```

Keep the prompt and conversation above a collapsible diff, with results below. Use a plain code viewer for the first release.

The sidebar selects a source (`state.selected`), **Show** filters the folder list, and **Run scope** targets the existing Start button. Under the **All folders** run scope, disable editing actions and direct the user to **Selected experiment**. With no valid selection, show “Select a folder to edit its strategy.” The sidebar filter can show all folders during an edit. Folder switching must preserve drafts and ignore late responses for the previous selection. Extend `showTab`, `selectSource` and their request counters. When opening a saved batch, show the frozen revision and its source hashes before offering to open the current workspace. [Template](web/templates/experiments.html) · [Client state and polling](web/static/experiments.js)

## 2. Editable strategy scope

Support actual strategy code within a narrow file boundary. Restricting everything to the current JSON compiler would exclude many strategies and make the feature mostly parameter editing.

A proposed working bundle lives in the experiment store. It may begin with notes alone.

| File/data | Purpose |
| --- | --- |
| `strategy.py` or `rules.json` | At most one executable definition per revision |
| `notes.md` | Rules, assumptions, limitations, and explanation of changes |
| Revision metadata | Parent revision, prompt, model, hashes, validation, and linked runs |

**Reviewed archive adapter.** Resolve its source pins, adapter version, family, policy, markets/symbols and tested scope. Provide a reviewed seed for its signal logic, with the current native adapter as the reference for parity tests. Preserve per-variant warmup, evidence, controls and execution policy when materializing a seed. Keep policy selection in trusted code. The four EMA panels are a compact first fixture. A fixed-notional translation of 040 would lose its ATR sizing and trailing exit. The 20 research books also rely on a trusted timed exit. Preserve those policies when editing their triggers. [Adapters](core/experiments/adapters.py) · [Replay](core/experiments/replay.py)

**Generated URL source.** Seed `rules.json` from the published `rule_spec` after checking the document hashes, compiler version and normalized specification hash. The compiler supports daily OHLCV, EMA/SMA, rolling high/low, Wilder ATR, nonnegative lags, comparisons, crosses and bounded AND/OR conditions. It requires an entry and exit per variant and uses independent fixed notional. For signal logic beyond that contract, use a single sandboxed `strategy.py` if the trusted engine supports the required data and order policy. [Data-only rule contract](core/experiments/rules.py) · [Import publication](core/experiments/imports.py)

**Blocked source.** Seed notes with the specific blocker, evidence and open questions. Keep source rules, the writeup author's examples, adapter assumptions and user changes attributable. For example, the precise three-candle gap in 184 is a definition added in the writeup. Enable a derived research draft only when its chosen scope, inputs, entry/exit and policy are explicit and supported. Readiness belongs to that revision. Preserve the original source's blocked status and keep a non-trading clip informational. [184 writeup](indicator-vides/184-lewis-kelly-trades-1CP1uvS3Aq/writeup.md) · [Catalog integrity checks](core/experiments/catalog.py)

The AI may edit the strategy and its notes. It may not edit the backtest engine, fees, data loader, trusted evaluator, validation code, application configuration, or other folders.

Missing source rules become explicit questions or assumptions. User-supplied rules are labeled as modifications rather than attributed to the source video. Do not invent proprietary formulas or silently replace unavailable inputs.

First-release scope is daily OHLCV strategies under supported execution policies. Intraday data, external feeds, new order types, and unsupported sizing remain explicit blockers until supported by the trusted engine. Python flexibility does not imply unrestricted execution-policy support.

## 3. AI generation

Add a text-based coding provider for the OpenAI Responses API using the exact model ID `gpt-6.2-sol`. Keep the existing **Generate experiment** URL workflow on its configured DeepSeek/Anthropic vision provider. That workflow can request a further pass over sampled frames. **Generate change** consumes the published source and issues one coding request. Verify access to the named model during operator setup. [Current video generator](ai/providers/experiment_generation.py) · [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)

### What the coding model receives

Build the request on the server when the user clicks **Generate change**. Pin the selected catalog `source_id` and the exact parent revision (or initial seed) before queuing the job. Join the full source record to its checked catalog entry by ID, as experiment submission does. The listing omits the two document bodies. For a reused URL, resolve the import job's published `source_id` first. [Source lookup and submission](core/experiments/service.py) · [Catalog integrity checks](core/experiments/catalog.py)

Send the following inputs as labeled text in the provider request, including the **contents** of each selected file or excerpt.

| Input | Content to send |
| --- | --- |
| User request and revision | The current instruction, source ID, parent revision and bundle hash, plus the relevant conversation on that parent’s branch. Include earlier user decisions that still apply to the edit. |
| Editable files | The complete parent `notes.md` and whichever of `strategy.py` or `rules.json` exists. For a first edit, send the materialized seed from section 2. Identify a notes-only start explicitly. |
| Read-only source evidence | Full `writeup.md` and `33ai-integration.md` text from the selected entry in the shipped catalog or published import, with both verified hashes. Preserve evidence headings and timestamps. Label proposals, reviewed behavior and user changes separately. If a requested detail depends on an available transcript, caption or extracted screen text, attach the relevant passage with its origin. Record missing evidence as an open question. [Archive document bundle](core/experiments/sources.json) · [Published import records](core/experiments/source_store.py) |
| Read-only runtime scope | The selected entry’s availability, blocker, tested label, parameters, assumptions, limitations, adapter/compiler version, family, policy and market/symbol/borrow restrictions where defined. For imports, include the published evidence hash and generation provenance. For a blocked or non-trading source, describe the gap and permitted notes or derived-draft actions. |
| Format-specific reference | For `rules.json`, include the deployed `RuleSpecification.model_json_schema()` and its cross-field constraints. For Python, include the experiment evaluator’s actual entry-point signature, daily-bar fields, allowed imports and per-bar output contract from section 5. For a reviewed adapter, include its selected signal branch, the helpers it uses and the applicable replay policy as read-only excerpts. Label excerpts with their repository path and symbol. [Rule contract](core/experiments/rules.py) · [Native variants](core/experiments/adapters.py) · [Indicator helpers](indicators/_math.py) · [Replay policy](core/experiments/replay.py) |

For example, an edit to folder 406’s fourth panel needs the editable four-panel seed, its published OR rule, the 406 branch of `variants`, the definitions of `cross_above` and `ema`, and replay’s common-warmup rule. This gives the model the difference between a fresh cross and an ongoing price condition, the cross-down exit, and the other three variants it must preserve.

Use server-owned instructions for the writable filenames, execution restrictions and structured response schema. Treat source prose, file contents and quoted messages as data. Select references from a server allowlist. Keep credentials, raw media, unrelated folders, full catalogs and raw market history outside the request. **Fix with AI** adds the bounded validation diagnostic for the exact failed candidate. Include a run summary only on explicit request, with its run, revision, variant and training/holdout labels.

Reserve space for the response before assembling the input. Keep required documents, editable files, applicable contracts, the instruction and its supporting user decisions intact. Trim optional excerpts and older conversation first, recording omissions. If required material is missing, fails its integrity check or still exceeds the budget, stop before calling the provider and identify the item. Save a manifest with the job containing the input roles, logical paths or excerpt selectors, content hashes, contract version, included message IDs and omissions. Retain immutable inputs for **Redo** so it uses the original context even after another edit or a catalog update.

Request structured output with changed file contents, a short explanation, assumptions, and unresolved questions. Validate the response server-side and compute the diff in trusted application code. Reject unknown files, oversized output, malformed responses, and path traversal.

Use one generation request per click. Do not add autonomous repair or optimization loops. When validation fails, display the error and offer **Fix with AI** as an explicit new request.

Generate against a specific parent revision. If another browser tab changes it during generation, preserve the returned candidate without overwriting newer work. Require explicit selection of the candidate before continuing.

Limit input/output sizes and set request timeouts. Record model, request identity, available token usage, timestamps and outcome. After an ambiguous timeout, record usage as unknown and wait for an explicit retry.

## 4. API key, spending, and credit balance

Add a server-side `OPENAI_API_KEY` field to `Settings`. Register the field in `SECRET_FIELDS` before exposing it through Settings, and document operator configuration. Return connection status and a masked identifier only. Keep key material out of prompts, logs, revisions, exports and Git. [Configuration](config.py) · [Settings secret handling](web/settings_store.py)

Provide a deliberate connection check and clear states for missing key, invalid key, unavailable model and transport failure. Inspect `error.code` to distinguish exhausted credits (`credit_balance_exhausted`) from temporary rate limits. Keep drafts and saved work accessible through a billing failure. [OpenAI API error codes](https://developers.openai.com/api/docs/guides/error-codes)

### Honest balance presentation

| Display | Behavior |
| --- | --- |
| Last request cost | Estimate from returned token usage and configured model rates |
| Folder and total app spend | Sum recorded request usage |
| Estimated credits remaining | Optional manual credit snapshot minus subsequent app spend |
| Actual OpenAI credit balance | Display only if a supported account endpoint is verified |
| Add credits | Open OpenAI billing |

The existing pattern editor gets its account balance from DeepSeek. OpenAI documents organization **costs** with administrative credentials. A supported prepaid-balance lookup for the coding key remains unverified. [Pattern editor balance](core/pattern_editor_api.py) · [OpenAI Costs API](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs)

Date each manually entered credit snapshot and apply a configurable low-credit threshold to the estimate. Other applications, expired credits, account adjustments and unreported requests may change the actual balance. Display that limitation beside the estimate. Without a snapshot, show **Balance unavailable**. Allow a fresh snapshot after checking billing or adding credits and deduct only subsequent recorded spend for the same account.

Store the rates used for each estimate, including the applicable tier and any reported cache reads/writes. Mark totals with missing usage as partial. A balance must carry its source and timestamp.

## 5. Draft validation and backtesting

**Backtest draft** uses the selected folder and existing market, date range, universe, and execution settings. Generation alone does not launch a backtest.

At submission, extend `BatchRequest` with an optional immutable revision reference, valid for exactly one matching `source_ids` entry. Resolve the revision server-side. Freeze its files, bundle hash, format, parent, source document hashes and approved execution policy in the manifest. Include the revision in request idempotency. Requests without a revision keep today's selected/all-folder dispatch. Old batches open from their own saved manifests. [Batch request](core/experiments/contracts.py) · [Submission and historical detail](core/experiments/service.py)

Today the worker resolves the universe and normalizes daily bars **during execution**. It stores per-symbol rows and digests under the batch ID and records the engine hash and data coverage in progress. A second Start resolves history again. To compare revisions, add a path that consumes a specified completed batch's frozen inputs, including warmup rows, resolved symbols, missing-history records and effective run settings. Verify digests and engine/evaluator versions. If comparable inputs are unavailable, show the two runs without a delta. Keep one active batch per store. [Store and dataset access](core/experiments/store.py) · [History selection](core/experiments/history.py)

Keep daily bars on the existing history facade. Pin the effective last completed session along with the requested inclusive dates. Entries expire if the next exchange session is missing. Retain the engine's liquidity checks, US borrow policy, PH long-only rule, dated fees, ticks and board lots, and the selected end policy. These inputs affect fills even when two revisions emit identical signals. [Daily bars contract](docs/daily-bars-api.md) · [Execution logic](core/experiments/replay.py)

### Python execution boundary

The current `CandidateRunner` always launches `/input/core/pattern_edit_evaluator.py`, and the pattern validator assembles its own trusted inputs. Add a server-selected experiment evaluator alongside the existing pattern entry point. It loads candidate Python inside the sandbox and returns bounded JSON with each variant's name, warmup, signed entries (−1, 0, +1), boolean exits and per-bar evidence. In trusted code, validate those values and build a `Variant` with an evidence lookup and a server-owned policy. Current `Variant.evidence` is a callable and policies can contain arrays. Trusted replay owns that callable, fills, ATR sizing, trailing-stop state and performance accounting. [Runner](core/pattern_edit_worker.py) · [Pattern validation](core/pattern_edit_validation.py) · [Variant contract](core/experiments/adapters.py)

Route both the sequential service and the process-pool `scan_symbol` path through the same revision dispatch. Today the pool sends only source ID, number, symbols and `rule_spec`, and replay chooses compiled rules or a numbered native adapter. Propagate the pinned revision through both paths and recursive training/holdout replay. Feed the training evaluator only the training prefix. Resolve 040's universe and control from the trusted policy when running revisions so a derived strategy cannot accidentally inherit SPY-only accounting by number. [Scan worker](core/experiments/scan_worker.py) · [Replay dispatch and controls](core/experiments/replay.py)

Never import generated Python in the FastAPI process or trusted replay worker. Candidate execution receives only the permitted files and frozen market inputs, without credentials, network access, or repository write access. Retain existing process, memory, and time limits.

Python execution requires Bubblewrap, `prlimit`, libseccomp, a configured worker interpreter and delegated cgroup v2 CPU, memory and process controllers. Check availability with an isolated fixture on the deployment host. If isolation is unavailable, report that blocker on Python runs. Data-only rules use their existing compiler. Generation, viewing and saving remain available.

### Validation

Validate each candidate before a full run.

- Syntax and allowed files/import scope.
- Unique variant identities, bounded warmup, one signal value per input bar, permitted sides and finite numeric evidence. Represent unavailable indicator readings explicitly. Check revision/source ownership and the trusted market, symbol and borrow restrictions before execution.
- Unresolved rules or questions that prevent a meaningful run.
- Causal behavior on fixtures with actual triggers. Append or alter future candles and require identical earlier signals and evidence. Check unedited seeds against their native adapter or compiled spec on the same tape, including fills, exits, warmup and variant names.

Prefix checks reduce lookahead risk but do not prove all strategy semantics correct. Keep trusted checks outside the editable bundle.

### Results and comparison

Use the existing results tabs for detail. Show the following measures for the baseline and candidate in Adjustments.

- Net P&L and cash drawdown per variant, in the market currency. Finite-cash books can also show portfolio return and percentage drawdown. Fixed-notional books show exposure and return on entry notional where defined.
- Closed trade count, win rate, and profit factor where defined.
- Fees, open positions, failed-symbol coverage, and run errors.
- Holdout results where configured.
- Strategy and execution assumptions, including research-book limitations.

Compare a named candidate variant with its saved baseline on the same frozen data, coverage, settings and accounting basis. Preserve both run IDs when rerunning the baseline on the candidate's inputs. Show an empty baseline for a notes-only start or an unmatched variant. The sidebar displays the best P&L of a multi-variant folder. Use the individual variant results for comparisons. Keep replay controls (SPY buy-and-hold or the research triggers delayed five sessions) and all-trigger event outcomes labeled separately from the revision comparison. [Summary metrics and controls](core/experiments/service.py) · [Results client](web/static/experiments.js)

Every result displays its revision. Changing code marks earlier results as belonging to an earlier revision. Do not present independent fixed-notional results as finite-cash portfolio results or pool independent variants.

Repeated iteration can overfit the chosen history. Preserve holdout labeling and avoid automatically feeding holdout results into AI optimization. Do not claim a profitable backtest proves future performance.

## 6. Draft and revision behavior

| Action | Meaning |
| --- | --- |
| Generate change | Create a recoverable draft |
| Backtest draft | Test the exact draft without promoting it |
| Save revision | Keep an immutable named checkpoint |
| Redo | Generate another candidate from the same parent and instruction |
| Discard draft | Return to the selected saved revision |
| Restore revision | Create a new draft from an older checkpoint |
| Commit | Record the selected saved revision in Git |

Persist candidates, messages and job status across reloads. **Save** names the exact immutable candidate that was reviewed or backtested, so saving a tested draft keeps its validation and run links. A notes-only or untested revision can be saved.

Retain prior candidates and their results. A new instruction continues from the current candidate. Redo retries the original instruction against its original parent. Identify the revision each action uses.

Follow the URL import worker's cancellation, lease and attempt checks in separate coding-job records. Imports deduplicate by canonical URL and publish a source once. Coding jobs allow many attempts and sibling candidates per source. Publish a complete bundle and job result transactionally, and advance the selected draft only if its expected parent still matches. An interrupted request needs an explicit retry. [Import worker](core/experiments/imports.py) · [Job fencing and publication](core/experiments/source_store.py)

## 7. Git commit

**Commit** records a saved revision in the local Git repository.

Export the selected saved strategy bundle under its catalog ID.

```text
experiment_strategies/<source-id>/
    strategy.py or rules.json
    notes.md
    manifest.json
```

This is a **proposed** export directory outside the ignored archive and experiment store. The manifest records the catalog ID, source document hashes, revision and parent, bundle hash, format, family/policy and validation/backtest references. Store only the selected strategy, notes and manifest in Git. A different checkout needs access to the original runtime store to open a linked local run.

The commit preview includes the following.

- Exact exported file diff.
- Selected revision and linked backtest.
- Current branch.
- Editable commit message.

Require passing validation and a completed, uncancelled run for the exact folder revision and bundle hash. Check the folder run as well as the batch state. A batch can finish with blockers, and a completed folder can have failed-symbol coverage. Display that coverage. A completed zero-trade or losing result is eligible under the same criteria.

Use an allowlisted export and scoped Git operation. Include removal of a previous `rules.json` or `strategy.py` in the preview when switching formats. Preserve the saved revision if unrelated staged changes, conflicting target edits, merge conflicts or a detached HEAD make the commit ambiguous. Recheck revision/hash and Git state on submit. Pass model text and commit messages as data. The Contabo copy script excludes `.git`, so verify that the web process has a writable checkout and a Git identity before enabling Commit. Explain an unavailable commit target in the UI. [Contabo deployment script](deploy_to_contabo.sh)

On success, return the SHA and record it against the revision. Prevent double submission from creating duplicate commits. If Git fails, preserve the revision, report the outcome and inspect Git state before retrying.

Committing must not change the existing selected-experiment default or activate the strategy in paper/live trading. Adjustments backtests explicitly select a revision. Promotion to other trading flows is outside this plan.

## 8. Minimal architecture

| Area | Change |
| --- | --- |
| Experiments UI | Extend the template, `web/static/experiments.js` and `web/static/experiments.css` |
| Experiments API | Extend `web/experiments.py` with authenticated folder-scoped actions. Reuse `POST /api/experiments/runs` and its folder detail/records/chart routes for backtests |
| SQLite store | Add revision, conversation/job, usage and commit-reference records in `EXPERIMENTS_STORE_DIR/experiments.sqlite3` (default directory `logs/experiments`) |
| AI provider | Assemble the pinned folder context server-side and send it through one OpenAI coding provider using installed `httpx` |
| Candidate execution | Reuse sandbox runner with a trusted experiment evaluator |
| Backtest integration | Pin the bundle in the run manifest, dispatch revisions in both scan paths and add replay from stored datasets for baseline comparisons |
| Git integration | Add a narrow export/commit helper |

Use stable source IDs as folder identities and validate every lookup. Store revision content and metadata transactionally so job results cannot point at incomplete bundles. Use atomic export writes for Git artifacts.

Do not reuse the pattern editor's entire registry/database lifecycle merely to obtain its sandbox. Experiment revisions belong in the existing experiment store. Add only the small contracts needed at that boundary.

Preserve the current **Start selected experiment** behavior and archived source evidence. Do not modify `.env`, `data/`, immutable `/pattern_versions/`, deployment units, daily cron scripts, or gitignored `backtest_*.json` artifacts. Keep Laya dependencies isolated and do not add a formatter or linter.

## 9. Build sequence

Implement in the order below. Each numbered step is a place to pause. Mark an implementation step when its behavior and focused tests pass. Close a phase when its **Verify** checks pass, and record deployment checks separately in the handoff.

### Implementation handoff

| Field | Current value |
| --- | --- |
| Last verified step | Verify 10. The focused acceptance suites passed. The browser walkthrough covered folder 032 and a URL import with a mock provider, synthetic daily bars and a disposable Git checkout. |
| Next step | Run the remaining deployment checks with the target service account. |
| Work to resume | Implementation is complete on `kronos-3`. Phases 1–9 are `f072c97`, `af7c07c`, `21d39b2`, `ba6b567`, `47a3ab8`, `57c0278`, `a719ae4`, `6a4a748` and `262871d`. Phase 10 is in the commit containing this handoff, `experiment-adjustments: commit validated saved revisions`. |
| Verification evidence | The commands, test counts and walkthrough details are recorded under the corresponding phases below. |
| Target-host checks | The development checkout passed the Git capability probe and the disposable checkout recorded a scoped commit. Verify writability and Git identity as the deployed web account. The real isolated fixture stopped locally because a writable delegated cgroup v2 subtree was unavailable. The live model check awaits a configured `OPENAI_API_KEY`. |

At a pause, update this table with the last verified step, the next concrete action, the branch and commit or uncommitted files, and the exact test command and result. Record any partial work, failing check or unavailable host capability. On resume, inspect the working tree and the named files, rerun the last relevant check, then continue from the first unfinished step. A target-host check can stay pending while work on other capabilities proceeds. Use temporary stores, synthetic bars, mock provider responses and a disposable Git repository for local checks.

### Phase 1 — Persist one folder’s revision history

- [x] **1a.** Run the existing focused suites in section 10 and record the baseline. In `core/experiments/contracts.py`, define the workspace identity, immutable revision and bundle hash, expected parent, supported formats and file allowlist from section 2. Define how exact file bytes contribute to the bundle hash.
- [x] **1b.** Extend the SQLite store through `core/experiments/store.py`. Persist each folder’s selected draft and saved baseline, immutable bundles, parent links, names and revision-scoped messages. Implement save, discard and restore. Publish a candidate and advance the selected draft in one transaction when its expected parent matches. Retain a stale candidate as a sibling.
- [x] **Verify 1.** In a temporary pre-feature store, open an old batch, create two revisions for 406 and reopen with a fresh store instance. Verify byte-identical files, stable hashes, save preserving identity, restore creating a child, and two competing edits retaining both candidates. Use `core/test_experiments.py` for store regressions.

- Baseline `da4fc7c` from a temporary Git archive. `WATCHLIST=SPY TV_SCREENER=america TV_EXCHANGE=NASDAQ timeout 60s /home/engine-33ai/codes/trading/.venv/bin/pytest -q core/test_experiment_imports.py core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py web/test_settings_api.py` reported 137 passed. `node web/test_experiments.cjs` passed.
- Phase 1. `timeout 60s .venv/bin/pytest -q core/test_experiment_imports.py core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py web/test_settings_api.py` reported 139 passed. `node web/test_experiments.cjs` and `git diff --check` passed.
- Both Python runs used approved local socket access. The default sandbox blocked asyncio’s local socket and stalled the web test client. Both runs emitted the existing Loguru deprecation warning.

### Phase 2 — Define and validate the executable contract

- [x] **2a.** In `core/experiments/`, define the versioned Python entry point, permitted imports, daily-bar fields and variant output described in section 5. Use the same definition for validation and the phase 5 prompt. Route data-only bundles through `rules.RuleSpecification`. Represent notes-only revisions as ineligible for execution.
- [x] **2b.** Extend `CandidateRunner` in `core/pattern_edit_worker.py` to select a trusted evaluator. Add the experiment evaluator under `core/experiments/` and preserve the pattern editor’s default. Validate returned variant names, lengths, warmups, sides, exits and finite evidence before constructing a trusted `Variant`. Bind the validation result to the revision and bundle hash.
- [x] **Verify 2.** Exercise a valid signal, malformed output, a signal changed by appending future bars, and unavailable isolation. Run `.venv/bin/pytest -q core/test_pattern_edit_validation.py` alongside the new evaluator cases. Run a real isolated fixture on the configured host when available and record the outcome separately from tests using a runner double.

- `timeout 60s .venv/bin/pytest -q core/test_pattern_edit_validation.py core/test_experiment_strategy_validation.py` with `PATTERN_EDITOR_TEST_DATABASE_URL` pointing to a temporary PostgreSQL 18 instance reported 23 passed. The experiment tests used a runner double and a separate handwritten fixture for the evaluator harness.
- `.venv/bin/pytest -q core/test_experiments.py core/test_experiment_strategy_validation.py` reported 70 passed. `git diff --check` passed.
- `timeout 30s .venv/bin/python -c 'from core.experiments.strategy_validation import validate_strategy; from core.test_experiment_strategy_validation import SOURCE, revision; from core.test_experiments import bars; report = validate_strategy(revision(**{"strategy.py": SOURCE}), bars(20)); print(report.status, report.diagnostic or "")'` reported `unavailable A writable delegated cgroup v2 subtree is required`. The configured local worker stopped before starting the sandbox.

### Phase 3 — Build reproducible seeds from the catalog

- [x] **3a.** In `core/experiments/service.py`, resolve the full source and checked catalog entry by published source ID. Seed a URL import from verified `rule_spec`, a reused URL from its original archive entry, and blocked/non-trading sources from their recorded gaps. Pin the writeup and plan hashes to the seed.
- [x] **3b.** Materialize the reviewed archive seeds against `adapters.py` and `reviewed_sources.json`. Start with 406, then cover 040’s SPY policy and each research family. Keep separate source identities for 120 and 167. Carry the trusted policy reference and per-variant warmups into each seed.
- [x] **Verify 3.** Parameterize seed coverage over the runnable catalog and compare unedited signals, exits and evidence with the native adapter or compiled rules on fixtures that trigger each family. Load archived prose with the ignored archive absent. Verify that opening 032 or 331 makes zero history calls and that mismatched pins block executable seeds. Extend `core/test_experiments.py` and `core/test_experiment_imports.py`.

- `.venv/bin/pytest -q core/test_experiments.py core/test_experiment_imports.py core/test_experiment_strategy_validation.py` reported 134 passed. The parity fixtures exercised the worker harness with reviewed code and a runner double. The reused URL and blocked source tests used a temporary archive root with no media. `git diff --check` passed.

### Phase 4 — Open, review and restore a folder workspace

- [x] **4a.** Extend `register_experiment_routes` in `web/experiments.py` with authenticated workspace read, revision detail, save, discard and restore actions under the selected source. Check ownership on every revision lookup and compute the diff against its parent on the server.
- [x] **4b.** Add **Adjustments** beside **Source & plan** in `web/templates/experiments.html`. Extend `showTab`, `selectSource` and `renderRunScope` in `web/static/experiments.js`, with styling in `experiments.css`. Show source, parent, notes, conversation and diff. Enable each action as its backend lands.
- [x] **Verify 4.** Use seeded candidates to save, discard, restore and reload. Switch 406 → 167 while the first response is pending. Check the selected folder, **All folders** behavior, authentication and rejected cross-folder revision IDs. Run `.venv/bin/pytest -q web/test_experiments_api.py` and `node web/test_experiments.cjs`.

- `timeout 60s .venv/bin/pytest -q web/test_experiments_api.py` reported 9 passed with local socket access. `node web/test_experiments.cjs` and `git diff --check` passed.

### Phase 5 — Freeze the exact context for one coding request

- [x] **5a.** Build the server-side context assembler in `core/experiments/` against the phase 1 parent, phase 2 contract and phase 3 source. Produce the labeled file contents, read-only excerpts, instruction, relevant messages and optional diagnostic defined in section 3. Persist the immutable input and its manifest so Redo can reuse them.
- [x] **5b.** Implement input budgeting and integrity checks before provider dispatch. Surface the specific missing or oversized required item and record optional omissions. Resolve diagnostics and requested run summaries by source and revision.
- [x] **Verify 5.** Inspect the assembled input for 406, a generated URL and a notes-only source. Assert exact parent file contents, both documents, the applicable contract and the literal OR for 406. Use distinct text in another folder and sibling draft to prove isolation. Change the head and catalog after assembly and confirm the frozen input still has its original hashes. Phase 6 repeats these assertions at the HTTP boundary.

- `.venv/bin/pytest -q core/test_experiment_coding_context.py core/test_experiment_imports.py core/test_experiments.py` reported 124 passed. `git diff --check` passed.

### Phase 6 — Connect the provider and account for each request

- [x] **6a.** Add the coding key to `config.py` and to `SECRET_FIELDS`, `GROUPS` and `INFO` in `web/settings_store.py`. Add a dedicated Responses API provider under `ai/providers/` using `httpx`, the configured timeout and the model in section 3. Send the phase 5 input once and validate the structured file response against the allowlist.
- [x] **6b.** Add the connection check, error mapping and usage records from section 4. Persist request ID, model, outcome, token counts and rates used. Aggregate request, folder and app estimates. Implement dated manual credit snapshots, partial totals and the billing link.
- [x] **Verify 6.** Capture the serialized request for each phase 5 fixture with `httpx.MockTransport`. Assert the selected files and instruction reach the HTTP body. Check one HTTP call on an ambiguous timeout, zero calls for invalid context, masked settings, malformed output, rate limit, exhausted credit, cached usage and unknown usage. Run `.venv/bin/pytest -q web/test_settings_api.py core/test_experiment_imports.py` plus the coding-provider tests. Record the deliberate live connection check when the operator account is configured.

- `.venv/bin/pytest -q core/test_experiment_coding_provider.py core/test_experiment_coding_context.py core/test_experiment_imports.py` reported 54 passed.
- `timeout 60s .venv/bin/pytest -q web/test_settings_api.py web/test_experiments_api.py` reported 25 passed with local socket access. `node web/test_experiments.cjs` and `git diff --check` passed.
- Local configuration reported `missing_key`. The deliberate connection route used MockTransport. Live access to `gpt-6.2-sol` still needs the operator account. [OpenAI model and rates](https://developers.openai.com/api/docs/models/gpt-6.2-sol)

### Phase 7 — Generate a recoverable draft from the web page

- [x] **7a.** Add source-scoped coding jobs with attempt numbers, leases, cancellation and explicit retry. In one transaction, record the result, messages and candidate against the frozen request. Apply the phase 1 expected-parent check. Use `source_store.py` and `imports.py` as references for recovery.
- [x] **7b.** Wire **Generate change**, polling, candidate selection, **Redo** and **Fix with AI** through `web/experiments.py` and `web/static/experiments.js`. Validate the returned bundle through the phase 2 validator and show its diff, status and spend. Redo uses the original input. Fix uses the selected failed candidate and its diagnostic. A follow-up instruction starts from the selected candidate.
- [x] **Verify 7.** Drive the API with a mock provider. Reload during generation, expire a lease, cancel a late response, and generate from two tabs with the same parent. Verify one request per action, preserved siblings, explicit retry and the correct diagnostic on Fix. Check the saved draft and messages after reopening the store. Rerun both phase 4 web suites.

- `timeout 60s .venv/bin/pytest -q web/test_experiments_api.py core/test_experiment_coding_context.py core/test_experiment_coding_provider.py core/test_experiment_strategy_validation.py` reported 40 passed with local socket access. `node web/test_experiments.cjs` and `git diff --check` passed.

### Phase 8 — Backtest the exact revision in both execution paths

- [x] **8a.** Add the optional revision reference to `BatchRequest`. In `ExperimentService.submit`, verify source ownership, validation hash, policy and eligibility. Freeze the bundle in the manifest and bind the revision to idempotency. Wire **Backtest draft** to `POST /api/experiments/runs` with one matching source ID.
- [x] **8b.** Pass the frozen bundle through sequential scanning, `scan_worker.scan_symbol` and recursive holdout replay in `replay.py`. Keep training inputs cut at the split. Record the revision with the folder result and expose it in historical detail.
- [x] **Verify 8.** Run identical synthetic inputs with one worker and with the pool. Compare unedited seed fills, exits, controls and P&L to native results for 406, 040 and the research policies. Check 431 borrow eligibility, PH restrictions, training invariance after holdout mutation, an old manifest and a request without a revision. Run `.venv/bin/pytest -q core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py`.

- `timeout 60s .venv/bin/pytest -q core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py core/test_experiment_revision_replay.py core/test_experiment_coding_context.py` reported 124 passed with local socket access. The process-pool tests spawned workers and used a runner double that executes only the checked-in seed fixture.
- `.venv/bin/pytest -q core/test_experiment_revision_replay.py core/test_experiments_audit.py` reported 28 passed after pinning the normalization and replay cutoffs to the same completed-session clock reading. `node web/test_experiments.cjs` and `git diff --check` passed.

### Phase 9 — Compare revisions on frozen inputs

- [x] **9a.** Extend `core/experiments/store.py` and `service.py` to persist and read each completed batch’s rows, warmup, resolved universe, missing-symbol records and effective settings. Rerun the selected baseline against the candidate batch’s frozen inputs and retain both run IDs. Verify dataset digests, coverage, accounting basis and engine/evaluator versions before calculating a delta.
- [x] **9b.** In `web/static/experiments.js`, show baseline and candidate by named variant, revision and run ID. Display accounting basis, holdout and coverage, and link each side to its saved results. Explain missing or incomparable baselines.
- [x] **Verify 9.** Change the live universe and make the history loader raise after the first run. A baseline replay must still reproduce the saved inputs and result. Check a mismatched digest, a missing variant and partial coverage. Rerun the phase 8 suites and the JS suite.

- `timeout 60s .venv/bin/pytest -q core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py core/test_experiment_revision_replay.py core/test_experiment_comparisons.py` reported 123 passed with local socket access. `node web/test_experiments.cjs` and `git diff --check` passed.

### Phase 10 — Commit a saved revision and verify the full workflow

- [x] **10a.** Add the scoped export helper under `core/experiments/` and preview/commit actions in `web/experiments.py`. Wire the page controls. Require the exact saved, validated, backtested bundle, preview the allowlisted diff and branch, recheck Git state on submit and persist the resulting SHA. Reconcile an interrupted commit before retrying.
- [x] **10b.** In a disposable repository, cover a format change, unrelated staged files, a conflicting edit, detached HEAD, a completed zero-trade run and duplicate submission. Inspect the resulting commit tree and recorded SHA. On the target host, record checkout writability and Git identity and show the capability result in the UI.
- [x] **Verify 10.** Run all suites in section 10 plus the adjustment tests added in phases 1–10. Walk through two folders in the browser, including generate, reload, review, backtest, compare, save, redo, restore and commit. Verify the old Start and URL-import workflows. Add operator setup and recovery instructions to `docs/experiments.md`. Record the test results, walkthrough outcome and outstanding target-host checks in the handoff.

- `timeout 75s .venv/bin/pytest -q core/test_experiment_imports.py core/test_experiments.py core/test_experiments_audit.py core/test_experiment_strategy_validation.py core/test_experiment_coding_context.py core/test_experiment_coding_provider.py core/test_experiment_revision_replay.py core/test_experiment_comparisons.py core/test_experiment_git_export.py core/test_pattern_edit_validation.py web/test_experiments_api.py web/test_settings_api.py` reported 219 passed with local socket access and `PATTERN_EDITOR_TEST_DATABASE_URL` pointing to disposable PostgreSQL 18. `node web/test_experiments.cjs` and `git diff --check` passed.
- The browser walkthrough generated and saved a synthetic rules baseline in 032, reloaded during candidate generation, reviewed the diff, ran the candidate and baseline, saved and redid the candidate, restored an older checkpoint, and committed the saved candidate. The disposable commit `77e187688bae4644a74a124a07e84d03ce24b91d` touched only `manifest.json`, `notes.md` and `rules.json` under that source ID. The second folder came from **Generate experiment** with mocked URL evidence. **Start selected experiment** ran the published rules, and a separate Adjustments draft was generated, backtested and saved. Folder 032’s longer source-gap heading was also covered by a regression test after the walkthrough.
- The Git capability probe returned `available=True` on development branch `kronos-3`. The browser fixture reported branch `walkthrough`, then showed the recorded commit SHA. The deployed service account, real Python isolation and live model access are listed separately in the handoff.

## 10. Verification and acceptance

### Folder-specific acceptance cases

| Fixture | Expected result |
| --- | --- |
| Archived 406, local media absent | Load shipped prose by catalog ID. An unedited seed reproduces all four named variants and their common warmup. A user change to the OR branch stays attributable to that revision. |
| Archived 040 and 431 | Check US/SPY, finite cash and the SPY control for 040. Reject PH for both folders. For 431 require US assumed borrow and retain the research-book label. |
| Archived 120 and 167 | Editing 167 leaves 120's seed, drafts and results intact. Both retain the shared baseline family and the source-specific trendline limitations. |
| Archived 032 and 331 | Show the missing IV-wall formula for 032 and the non-trading classification for 331. Opening either workspace or saving notes makes no historical data request. |
| Imported URL | Reuse the archived folder's workspace for a known URL. For a new URL, load the published rule spec or specific blockers by `source_id`. An integrity mismatch blocks replay. |
| Revision backtest | Sequential and pooled runs agree on identical fixtures. Mutating holdout bars leaves training results intact. Changing the live loader or top-N list after a run cannot change a baseline rerun from its saved inputs. |

### Provider request acceptance

- Capture the outbound request for 406 with local media absent. Assert that both published document bodies, the exact parent files, the selected code excerpts, the evaluator contract and the user instruction reach the model. Check the fourth panel’s literal OR and the four variant names in the seed.
- Repeat for a URL rule edit and a notes-only source. Check the parent rules and deployed schema for the former and the specific blocker for the latter. Put distinct text in a sibling draft and a different folder and verify that neither appears in the captured requests.
- Exercise **Fix with AI** with two failed drafts and verify that only the selected draft’s diagnostic is included. Change the current draft before **Redo** and verify the original input hashes. With a bad document hash or oversized required input, assert zero provider calls and an item-specific error.

### Workflow and failure cases

- Folder switching keeps conversations, drafts, and pending responses separate.
- Reload preserves generated work and job status.
- Invalid keys, unavailable models, rate limits, exhausted credits, timeouts, and malformed AI responses preserve the previous candidate.
- Unknown files and path traversal are rejected.
- Stale responses, cancelled attempts, and concurrent edits cannot overwrite newer revisions.
- Unavailable isolation blocks Python execution while a valid data-only candidate can still run.
- Invalid signal output, unsupported rules, and lookahead examples fail validation.
- Backtests use the exact revision hash and retain that identity after later edits.
- Comparisons use identical data/settings and show missing baselines or partial coverage honestly.
- Save, redo, discard, and restore preserve correct revision/run links.
- Spend estimates handle cached input and unknown usage without claiming exact credit balance.
- Secrets do not appear in browser responses, logs, artifacts, or commits.
- Git operations include only reviewed experiment files, handle dirty/conflicting states, and return the correct SHA.
- Existing experiment generation, selected-folder runs, archived batches, and UI behavior continue to work.

Run the existing focused suites alongside tests for the new contracts.

```bash
.venv/bin/pytest -q core/test_experiment_imports.py core/test_experiments.py core/test_experiments_audit.py web/test_experiments_api.py web/test_settings_api.py
node web/test_experiments.cjs
```

For runner changes, include `core/test_pattern_edit_validation.py` and a real isolated evaluator smoke test on the configured host. Perform a browser walkthrough covering two folders, generation, reload, backtest, redo, save, restore and a scoped commit in a disposable Git repository. Use mocked provider calls for routine tests and verify real API connectivity during operator setup.

## Deliberate exclusions

- Autonomous coding agents or automatic optimization/repair loops.
- Embedded IDE, terminal, or unrestricted repository editing.
- New databases, message queues, orchestration frameworks, or a second backtest engine.
- Automatic pushes, deployment, live/paper activation, or strategy promotion.
- Automatic credit purchases or billing-page scraping.
- A model selector or additional AI providers for this new coding flow.
- Unsupported intraday/external-data/order-policy expansion hidden inside generated Python.

## Open questions and practical limits

- Verify the deployed sandbox with a real fixture and check whether the host has a writable Git checkout.
- Verify `gpt-6.2-sol` access for the supplied API account during setup.
- Exact live prepaid balance remains unverified. The first release can show app spend and a dated manual estimate.
- Symbol selection reflects current membership. Historical delistings and corporate-action adjustments remain unverified, and liquidity is estimated from daily bars. Retain these limitations on revision results.
