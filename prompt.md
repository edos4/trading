# Make experiment Writeups editable with version history and diffs

## Context
On `/experiments`, each experiment has a "Source & plan" tab with a "Writeup"
sub-tab. Today it renders `writeup.md` as read-only content (`<pre id="exp-writeup">`
in web/templates/experiments.html:115), sourced from either `core/experiments/sources.json`
(embedded text + `writeup_sha256`) or `sources/<id>/writeup.md` /
`indicator-vides/<id>/writeup.md`.

Make the Writeup content editable, keep every edit as an immutable version, and let
me compare any two versions with a real line diff.

## Requirements

### 1. Editable writeup
- In the Writeup sub-tab, add an "Edit" action that puts the document body into a
  Markdown textarea (monospace, full height), plus Save and Cancel.
- Save with an optional short change note ("what changed") and the editor's name.
- Saving creates a NEW immutable version; it never mutates an existing version.
- Show the current version number/label and who saved it + when.
- Preserve the existing read view, find-in-document, and provenance line.

### 2. Version history
- A version list for each experiment's writeup: newest first, each row showing
  version number, timestamp, author, change note, and size (chars/lines).
- Only one version is "current"; selecting an old version shows it read-only with
  a "Restore as new version" action (restore = new version, never a rewrite).
- Versions are per experiment (`source_id`), never global.

### 3. Diff between versions
- From the version list, select two versions (default: chosen version vs current)
  and render a unified line diff (added/removed highlighted, line numbers,
  "no newline at end of file" handled).
- Reuse the existing unified-diff formatting already used in
  `ExperimentService.workspace_revision` (diffutils, `a/` `b/` headers) so styling
  is consistent.

## Design constraints (read the code before changing it)
- Do NOT mutate a version that any revision is pinned to. Revisions pin
  `writeup_sha256` in `SourcePins` (core/experiments/contracts.py:76) and it is
  verified in core/experiments/catalog.py:21, coding_context.py:235 and
  strategy_validation.py:214. Decide explicitly how an edit interacts with:
    - the catalog `sources.json` entry and its `writeup_sha256`,
    - `reviewed_sources.json` adapter/rule pins (catalog.py:40-45 sets
      availability="blocked" when the writeup changes),
    - already-pinned revisions (they must stay pinned to the version they were
      created against, not silently fail the integrity check).
- Resolve the "source of truth" question: embedded manifest text vs on-disk
  `writeup.md`. State where the current version is stored and how the read path
  (`ExperimentService.source` / `_source_record`) returns it.
- Persistence MUST use PostgreSQL, not SQLite — even though core/experiments/store.py
  is SQLite. Store writeup versions in the existing PostgreSQL server under a
  dedicated schema, using the repo's established psycopg migration stack (new
  migration file under migrations/). Do not add a new SQLite table or fall back to
  the SQLite experiments store. Reuse the existing psycopg connection/settings
  pattern; keep the schema and every query parameterized.
- All new endpoints require login (Depends(require_login)), consume/emit
  `application/json` with input validation (length caps, reject empty/no-op saves),
  and live under `/api/experiments/sources/{source_id}/writeup...`.
- Follow existing patterns: `from __future__ import annotations`, type hints,
  loguru logging, module docstrings, tests alongside the code (core/test_*.py)
  plus web tests in web/test_experiments_api.py.

## API sketch (adjust names to fit conventions)
- GET  /api/experiments/sources/{id}/writeup/versions           -> list versions
- GET  /api/experiments/sources/{id}/writeup/versions/{vid}     -> one version body
- POST /api/experiments/sources/{id}/writeup/versions           -> create new version {content, note, author}
- POST /api/experiments/sources/{id}/writeup/versions/{vid}/restore -> new version from vid
- GET  /api/experiments/sources/{id}/writeup/diff?from={vid}&to={vid} -> unified diff

## Acceptance criteria
- I can edit, save, and immediately see the new version as current.
- I can see the full version list and open any version read-only.
- I can pick two versions and see a correct, colored unified line diff.
- Old revisions pinned to older writeup versions still validate; editing a writeup
  does not crash the catalog, coding-context freeze, or strategy validation.
- New endpoints covered by tests (auth required, 400 on invalid input, 404 on
  unknown version/source, diff correctness for add/remove/no-final-newline).
- `.venv/bin/pytest` passes (unit + web).

## Deliverables
- Backend (migration + service/store + routes) and frontend (Edit UI, version
  list, diff view) implemented, tested, and documented in docs/experiments.md and
  a short README entry.

## Answers (verified against the code)

### 1. Where the writeup body lives, and the authoritative store after this change

There are two origins, and the *running* read path never reads the `.md` files:

- **Archived/bundled sources** (`core/experiments/sources.json`, ~244 entries):
  the full text is embedded as `entry["writeup"]` with `entry["writeup_sha256"]`.
  `catalog.sources()` (`core/experiments/catalog.py:13`, `@lru_cache`) loads this
  manifest and self-verifies the hash (`catalog.py:21`). A copy exists on disk at
  `indicator-vides/<id>/writeup.md` (`source_path`), but it is only an export
  artifact — `source_by_id` (`catalog.py:77`) returns the manifest dict, not the file.
- **URL-generated sources**: the generated text is stored in the SQLite
  `generated_sources` table as a packed payload (`core/experiments/source_store.py:125`,
  `sources()`), written at generation time alongside `sources/<id>/writeup.md` and
  `source.json` (`core/experiments/imports.py:123-125`). `SourceStore.sources()` is
  merged in as `additional` and `source_by_id(id, additional)` resolves it.

So today the effective read is:
`ExperimentService._source_record` (`service.py:83`) → `source_by_id(source_id,
imports.jobs.sources())` → dict with a `writeup` string. `checked_source`
(`service.py:86`) joins that to the catalog's runtime entry. **Disk files are not
authoritative at read time.**

**After the change:** PostgreSQL is the authoritative store for writeup versions.
- Manifests (`sources.json`, `generated_sources`) stay as the immutable **baseline
  (v1)** seed and provenance — never mutated by an edit.
- The read path resolves the writeup as: *latest `writeup_versions` row for
  `source_id` in PostgreSQL*, falling back to the manifest/baseline text only when
  no version rows exist yet (so a source that is never edited behaves exactly as now).
- `source["writeup"]` returned to the UI must be the current version's content, and
  `writeup_sha256` must be recomputed from that content so downstream hash checks
  stay consistent.
- `sources/<id>/writeup.md` / `indicator-vides/<id>/writeup.md` become **exports**:
  optionally re-materialized on save, but never the source of truth. Do not try to
  write back into `sources.json` (it is `lru_cache`d and shipped in git).

### 2. How catalog pinning and `reviewed_sources.json` should react to an edit

Current mechanics:
- `sources.json` self-check: manifest text vs its own `writeup_sha256` (`catalog.py:21`).
- `reviewed_sources.json` (number → `{writeup_sha256, plan_sha256}`) is the human/agent
  adapter-review pin. `catalog.py:40-45` compares the manifest sha to the reviewed sha;
  a mismatch sets `availability="blocked"` with "re-review the adapter and its source
  pins before running".
- Revisions pin `writeup_sha256` in `SourcePins` (`contracts.py:76`); that hash is
  verified against the source body in `coding_context.py:235` and
  `strategy_validation.py:214`. Editing the text in place would make **every** pinned
  revision fail with "Source documents changed after this revision was pinned".

Required semantics (this is the decision):
1. **Never mutate a version.** An edit inserts a new `writeup_versions` row
   (content-addressed by `sha256`; identical content dedupes). No in-place rewrite of
   manifest text or an existing version.
2. **Pin by version id, not just hash.** Add `writeup_version_id` to `SourcePins`
   (nullable; absent = baseline/manifest v1). A revision records the version it was
   created against. Validation and coding-context verification must look up the
   **pinned version's** stored content by id and compare against *that*, not against
   the live "current" text. This preserves reproducibility and stops the false
   "documents changed" breakage.
3. **Review gate stays closed until re-reviewed.** `reviewed_sources.json` remains the
   parser/adapter review record. Drive the `blocked` check off the **current version's**
   sha vs the reviewed sha: if they differ, keep `availability="blocked"` ("writeup
   edited since review; re-review the adapter and rules"). Editing must NOT auto-clear
   the block. The only way to clear it is an explicit re-review step that records the
   new sha (append a reviewed entry keyed to the new version). Anything whose
   `rule_spec` embeds `Source writeup SHA-256` (`imports.py:103`) follows the same
   rule: edited prose invalidates it until regenerated/re-reviewed.
4. **Two distinct notions, never conflated.** *Current version* drives the UI, the
   diff, and the blocked check. *Pinned version per revision* drives reproducibility.
   Never compare a pinned revision's sha to the current version's sha to decide whether
   the revision is valid.

Net effect: editing is additive and safe — old revisions keep validating against the
writeup they were built on, generated rules get flagged for re-review rather than
silently running against changed prose, and the catalog keeps its integrity guarantee.
