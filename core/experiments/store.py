"""Transactional, resumable-view storage for isolated historical experiments.

SQLite is local run storage, never a daily-bar provider or a fallback for the
history PostgreSQL database. One batch owns the worker lease across processes.
Expired work is interrupted, never silently rerun against changed history.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import threading
import uuid
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Literal, Sequence

from pydantic import TypeAdapter

from core.experiments.contracts import (
    CheckpointName, ExpectedParent, ExperimentRevision, ExperimentWorkspace,
    RevisionBundle, RevisionMessage, RevisionMessageInput, SourceId, SourcePins,
)
from core.independent_experiments.contracts import FrozenStream, Interval


TERMINAL = {"completed", "completed-with-blockers", "failed", "cancelled", "interrupted", "blocked"}
LEASE_SECONDS = 180
# Logs live once inside the packed result and are extracted on demand. Their
# paging cursors sit far above real evidence sequence numbers.
EVIDENCE_KINDS = ("signals", "trades", "positions", "outcomes")
LOG_CURSOR_BASE = 1_000_000_000_000_000
LOG_SYMBOL_SPAN = 10_000_000
PRUNE_CHUNK = 50_000
PRUNE_PAGE = 500


class Conflict(ValueError):
    """The requested experiment operation conflicts with current store state."""


_source_id = TypeAdapter(SourceId)
_checkpoint_name = TypeAdapter(CheckpointName)


def packed(value: object) -> bytes:
    return zlib.compress(json.dumps(value, allow_nan=False, separators=(",", ":")).encode())


def unpacked(value: bytes) -> object:
    return json.loads(zlib.decompress(value))


class ExperimentStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / "experiments.sqlite3"
        self._initialized = False
        self._schema_lock = threading.Lock()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.root.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        try:
            with self._schema_lock:
                if not self._initialized:
                    con.execute("PRAGMA journal_mode=WAL")
                    con.executescript("""
                CREATE TABLE IF NOT EXISTS batches (
                    id TEXT PRIMARY KEY, request_hash TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE, request BLOB NOT NULL,
                    manifest BLOB NOT NULL, state TEXT NOT NULL,
                    created REAL NOT NULL, updated REAL NOT NULL,
                    lease_until REAL NOT NULL, cancel INTEGER NOT NULL DEFAULT 0,
                    progress BLOB NOT NULL, error TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_experiment_batch
                    ON batches((1)) WHERE state IN ('queued','loading','processing');
                CREATE TABLE IF NOT EXISTS runs (
                    batch TEXT NOT NULL REFERENCES batches(id), source TEXT NOT NULL,
                    state TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0,
                    error TEXT, summary BLOB NOT NULL,
                    PRIMARY KEY(batch, source));
                CREATE TABLE IF NOT EXISTS datasets (
                    batch TEXT NOT NULL, symbol TEXT NOT NULL, payload BLOB NOT NULL,
                    digest TEXT NOT NULL, PRIMARY KEY(batch, symbol));
                CREATE TABLE IF NOT EXISTS experiment_streams (
                    batch TEXT NOT NULL REFERENCES batches(id), symbol TEXT NOT NULL,
                    interval TEXT NOT NULL, payload BLOB NOT NULL, digest TEXT NOT NULL,
                    PRIMARY KEY(batch, symbol, interval));
                CREATE TABLE IF NOT EXISTS quarantine (
                    batch TEXT NOT NULL, symbol TEXT NOT NULL, payload BLOB NOT NULL,
                    PRIMARY KEY(batch, symbol));
                CREATE TABLE IF NOT EXISTS results (
                    batch TEXT NOT NULL, source TEXT NOT NULL, symbol TEXT NOT NULL,
                    payload BLOB NOT NULL, PRIMARY KEY(batch, source, symbol));
                CREATE TABLE IF NOT EXISTS evidence (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL,
                    symbol TEXT NOT NULL, payload BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS evidence_dates (
                    batch TEXT, source TEXT, kind TEXT, day TEXT, seq INTEGER,
                    PRIMARY KEY(batch,source,kind,day,seq)) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS experiment_evidence_lookup
                    ON evidence(batch,source,kind,seq);
                CREATE TABLE IF NOT EXISTS experiment_workspaces (
                    source_id TEXT PRIMARY KEY, draft_id TEXT NOT NULL,
                    baseline_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS experiment_adjustment_sessions (
                    source_id TEXT NOT NULL, id TEXT NOT NULL, draft_id TEXT NOT NULL,
                    baseline_id TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(source_id,id));
                CREATE TABLE IF NOT EXISTS experiment_adjustment_session_jobs (
                    job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS experiment_adjustment_session_jobs_lookup
                    ON experiment_adjustment_session_jobs(session_id, job_id);
                CREATE TABLE IF NOT EXISTS experiment_revisions (
                    source_id TEXT NOT NULL, revision_id TEXT NOT NULL,
                    parent_id TEXT, notes_md BLOB NOT NULL, strategy_py BLOB,
                    rules_json BLOB, bundle_hash TEXT NOT NULL, pins BLOB NOT NULL,
                    created_at REAL NOT NULL, model TEXT,
                    PRIMARY KEY(source_id, revision_id));
                CREATE TABLE IF NOT EXISTS experiment_checkpoints (
                    source_id TEXT NOT NULL, revision_id TEXT NOT NULL, name TEXT NOT NULL,
                    PRIMARY KEY(source_id, revision_id));
                CREATE TABLE IF NOT EXISTS experiment_revision_messages (
                    message_id INTEGER PRIMARY KEY, source_id TEXT NOT NULL,
                    revision_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS experiment_revision_message_lookup
                    ON experiment_revision_messages(source_id, revision_id, message_id);
                CREATE TABLE IF NOT EXISTS experiment_strategy_validation (
                    source_id TEXT NOT NULL, revision_id TEXT NOT NULL, bundle_hash TEXT NOT NULL,
                    report BLOB NOT NULL, PRIMARY KEY(source_id, revision_id));
                CREATE TABLE IF NOT EXISTS experiment_coding_inputs (
                    source_id TEXT NOT NULL, input_id TEXT NOT NULL, revision_id TEXT NOT NULL,
                    payload BLOB NOT NULL, sha256 TEXT NOT NULL, PRIMARY KEY(source_id, input_id));
                CREATE TABLE IF NOT EXISTS experiment_coding_usage (
                    event_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, input_id TEXT NOT NULL,
                    account TEXT NOT NULL, started REAL NOT NULL, ended REAL,
                    estimated_usd REAL, payload BLOB NOT NULL);
                CREATE INDEX IF NOT EXISTS experiment_coding_usage_source
                    ON experiment_coding_usage(source_id, started);
                CREATE INDEX IF NOT EXISTS experiment_coding_usage_account
                    ON experiment_coding_usage(account, started);
                CREATE TABLE IF NOT EXISTS experiment_coding_account_salt (
                    id INTEGER PRIMARY KEY CHECK(id=1), salt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS experiment_coding_credit_snapshots (
                    account TEXT PRIMARY KEY, amount_usd REAL NOT NULL, recorded REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS experiment_comparisons (
                    candidate_batch TEXT NOT NULL, source_id TEXT NOT NULL,
                    baseline_batch TEXT PRIMARY KEY, baseline_revision TEXT NOT NULL,
                    created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS experiment_comparison_pair
                    ON experiment_comparisons(candidate_batch, source_id, created DESC);
                CREATE TABLE IF NOT EXISTS experiment_revision_runs (
                    source_id TEXT NOT NULL, revision_id TEXT NOT NULL, batch_id TEXT NOT NULL,
                    PRIMARY KEY(source_id, revision_id, batch_id));
                CREATE TABLE IF NOT EXISTS experiment_revision_commits (
                    source_id TEXT NOT NULL, revision_id TEXT NOT NULL, payload BLOB NOT NULL,
                    PRIMARY KEY(source_id, revision_id));
                CREATE TABLE IF NOT EXISTS experiment_coding_jobs (
                    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, input_id TEXT NOT NULL,
                    state TEXT NOT NULL, attempt INTEGER NOT NULL, lease_until REAL NOT NULL,
                    created REAL NOT NULL, updated REAL NOT NULL, candidate_id TEXT,
                    selected INTEGER NOT NULL DEFAULT 0, error TEXT);
                CREATE INDEX IF NOT EXISTS experiment_coding_jobs_source
                    ON experiment_coding_jobs(source_id, created DESC);
                CREATE TABLE IF NOT EXISTS experiment_hidden_sources (
                    source_id TEXT PRIMARY KEY, hidden_at REAL NOT NULL);
                    """)
                    self._initialized = True
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _workspace(con: sqlite3.Connection, source_id: str, session_id: str | None = None) -> ExperimentWorkspace:
        if session_id:
            row = con.execute("""SELECT source_id,draft_id,baseline_id FROM experiment_adjustment_sessions
                WHERE source_id=? AND id=?""", (source_id, session_id)).fetchone()
        else:
            row = con.execute("SELECT * FROM experiment_workspaces WHERE source_id=?", (source_id,)).fetchone()
        if row is None:
            raise KeyError("Experiment workspace not found")
        return ExperimentWorkspace(**dict(row))

    @staticmethod
    def _revision(con: sqlite3.Connection, source_id: str, revision_id: str) -> ExperimentRevision:
        row = con.execute("SELECT * FROM experiment_revisions WHERE source_id=? AND revision_id=?",
                          (source_id, revision_id)).fetchone()
        if row is None:
            raise KeyError("Experiment revision not found")
        fields = dict(row)
        files = {"notes.md": fields.pop("notes_md"), "strategy.py": fields.pop("strategy_py"),
                 "rules.json": fields.pop("rules_json")}
        bundle = RevisionBundle.from_files({name: content for name, content in files.items()
                                           if content is not None})
        if bundle.bundle_hash != fields.pop("bundle_hash"):
            raise ValueError("Stored experiment revision bundle hash does not match its files")
        fields["pins"] = unpacked(fields["pins"])
        return ExperimentRevision(bundle=bundle, **fields)

    @staticmethod
    def _insert_revision(con: sqlite3.Connection, source_id: str, parent_id: str | None,
                         bundle: RevisionBundle, pins: SourcePins, *, model: str | None = None,
                         messages: Sequence[RevisionMessageInput] = (),
                         revision_id: str | None = None) -> ExperimentRevision:
        revision = ExperimentRevision(source_id=source_id, revision_id=revision_id or uuid.uuid4().hex,
                                      parent_id=parent_id, bundle=bundle, pins=pins,
                                      created_at=time.time(), model=model)
        con.execute("""INSERT INTO experiment_revisions
            (source_id, revision_id, parent_id, notes_md, strategy_py, rules_json,
             bundle_hash, pins, created_at, model) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (source_id, revision.revision_id, parent_id, bundle.notes_md,
                     bundle.strategy_py, bundle.rules_json, revision.bundle_hash,
                     packed(pins.model_dump()), revision.created_at, model))
        con.executemany("""INSERT INTO experiment_revision_messages
            (source_id, revision_id, role, content) VALUES (?,?,?,?)""",
                        [(source_id, revision.revision_id, message.role, message.content)
                         for message in messages])
        return revision

    def initialize_workspace(self, source_id: str, bundle: RevisionBundle,
                             pins: SourcePins) -> ExperimentWorkspace:
        """Materialize the seed once, including when two browsers open it together."""
        _source_id.validate_python(source_id)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM experiment_workspaces WHERE source_id=?", (source_id,)).fetchone():
                return self._workspace(con, source_id)
            seed = self._insert_revision(con, source_id, None, bundle, pins)
            con.execute("INSERT INTO experiment_workspaces VALUES(?,?,?)",
                        (source_id, seed.revision_id, seed.revision_id))
            con.execute("INSERT INTO experiment_checkpoints VALUES(?,?,?)",
                        (source_id, seed.revision_id, "Source seed"))
            return self._workspace(con, source_id)

    def upgrade_proxy_seed(self, source_id: str, bundle: RevisionBundle, pins: SourcePins) -> ExperimentWorkspace:
        """Offer the new source seed once, preserving edited drafts and named baselines."""
        revision_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{source_id}/{pins.execution_policy}/{bundle.bundle_hash}").hex
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM experiment_revisions WHERE source_id=? AND revision_id=?",
                           (source_id, revision_id)).fetchone():
                return self._workspace(con, source_id)
            self._insert_revision(con, source_id, None, bundle, pins, revision_id=revision_id)
            con.execute("INSERT INTO experiment_checkpoints VALUES(?,?,?)", (source_id, revision_id, "Reviewed source rules"))
            # Only an untouched system seed can be advanced automatically.
            workspace = self._workspace(con, source_id)
            for previous_id in {workspace.draft_id, workspace.baseline_id}:
                seed = con.execute("""SELECT 1 FROM experiment_checkpoints
                    WHERE source_id=? AND revision_id=? AND name IN ('Source seed', 'Reviewed source rules')""",
                                   (source_id, previous_id)).fetchone()
                previous = self._revision(con, source_id, previous_id)
                if seed and previous.parent_id is None and previous.pins.adapter_version != pins.adapter_version and previous.pins.adapter_version in {"experiments-v3", "experiments-v4", "experiments-v5"}:
                    con.execute("""UPDATE experiment_workspaces SET
                        draft_id=CASE WHEN draft_id=? THEN ? ELSE draft_id END,
                        baseline_id=CASE WHEN baseline_id=? THEN ? ELSE baseline_id END WHERE source_id=?""",
                                (previous_id, revision_id, previous_id, revision_id, source_id))
            return self._workspace(con, source_id)

    def workspace(self, source_id: str, session_id: str | None = None) -> ExperimentWorkspace:
        with self.connect() as con:
            return self._workspace(con, source_id, session_id)

    def adjustment_sessions(self, source_id: str) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("""SELECT s.id,s.created,(
                    SELECT substr(m.content,1,320) FROM experiment_adjustment_session_jobs sj
                    JOIN experiment_coding_jobs j ON j.id=sj.job_id
                    JOIN experiment_revision_messages m ON m.source_id=j.source_id AND m.revision_id=j.candidate_id
                    WHERE sj.session_id=s.id AND j.source_id=s.source_id AND j.selected=1 AND m.role='user'
                    ORDER BY m.message_id LIMIT 1
                ) AS title FROM experiment_adjustment_sessions s
                WHERE s.source_id=? ORDER BY s.created, s.id""", (source_id,))]

    def create_adjustment_session(self, source_id: str, from_session: str | None = None) -> str:
        session_id = uuid.uuid4().hex
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            baseline = self._workspace(con, source_id, from_session).baseline_id
            con.execute("INSERT INTO experiment_adjustment_sessions VALUES(?,?,?,?,?)",
                        (source_id, session_id, baseline, baseline, time.time()))
        return session_id

    def adjustment_messages(self, source_id: str, revision_id: str,
                            session_id: str | None = None) -> list[RevisionMessage]:
        if session_id is None:
            return self.branch_messages(source_id, revision_id, exclude_sessions=True)
        with self.connect() as con:
            rows = con.execute("""SELECT m.message_id,m.revision_id,m.role,m.content
                FROM experiment_adjustment_session_jobs s
                JOIN experiment_coding_jobs j ON j.id=s.job_id
                JOIN experiment_revision_messages m ON m.source_id=j.source_id AND m.revision_id=j.candidate_id
                WHERE j.source_id=? AND s.session_id=? AND j.selected=1 ORDER BY m.message_id""",
                (source_id, session_id))
            return [RevisionMessage(**dict(row)) for row in rows]

    def revision(self, source_id: str, revision_id: str) -> ExperimentRevision:
        with self.connect() as con:
            return self._revision(con, source_id, revision_id)

    def revision_messages(self, source_id: str, revision_id: str) -> list[RevisionMessage]:
        with self.connect() as con:
            self._revision(con, source_id, revision_id)
            rows = con.execute("""SELECT message_id, revision_id, role, content
                FROM experiment_revision_messages WHERE source_id=? AND revision_id=?
                ORDER BY message_id""", (source_id, revision_id))
            return [RevisionMessage(**dict(row)) for row in rows]

    def branch_messages(self, source_id: str, revision_id: str, *, exclude_sessions: bool = False) -> list[RevisionMessage]:
        with self.connect() as con:
            rows = con.execute("""WITH RECURSIVE lineage(revision_id, parent_id) AS (
                SELECT revision_id, parent_id FROM experiment_revisions WHERE source_id=? AND revision_id=?
                UNION ALL
                SELECT r.revision_id, r.parent_id FROM experiment_revisions r
                    JOIN lineage ON r.revision_id=lineage.parent_id WHERE r.source_id=?
            ) SELECT message_id, messages.revision_id, role, content
            FROM experiment_revision_messages messages JOIN lineage USING (revision_id)
            WHERE messages.source_id=? AND (NOT ? OR NOT EXISTS (
                SELECT 1 FROM experiment_coding_jobs j JOIN experiment_adjustment_session_jobs s ON s.job_id=j.id
                WHERE j.source_id=messages.source_id AND j.candidate_id=messages.revision_id))
            ORDER BY message_id""", (source_id, revision_id, source_id, source_id, exclude_sessions))
            return [RevisionMessage(**dict(row)) for row in rows]

    def save_strategy_validation(self, report: dict) -> None:
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._save_strategy_validation(con, report)

    def _save_strategy_validation(self, con: sqlite3.Connection, report: dict) -> None:
        revision = self._revision(con, report["source_id"], report["revision_id"])
        if revision.bundle_hash != report["bundle_hash"]:
            raise Conflict("Validation belongs to a different revision bundle")
        con.execute("""INSERT INTO experiment_strategy_validation VALUES(?,?,?,?)
            ON CONFLICT(source_id, revision_id) DO UPDATE SET report=excluded.report""",
                    (revision.source_id, revision.revision_id, revision.bundle_hash, packed(report)))

    def strategy_validation(self, source_id: str, revision_id: str) -> dict | None:
        with self.connect() as con:
            row = con.execute("SELECT report FROM experiment_strategy_validation WHERE source_id=? AND revision_id=?",
                              (source_id, revision_id)).fetchone()
            return unpacked(row["report"]) if row else None

    def freeze_coding_input(self, expected: ExpectedParent, bundle_hash: str, payload: dict) -> str:
        data = packed(payload)
        identity = uuid.uuid4().hex
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            parent = self._revision(con, expected.source_id, expected.revision_id)
            if parent.bundle_hash != bundle_hash:
                raise Conflict("Coding input belongs to a different revision bundle")
            con.execute("INSERT INTO experiment_coding_inputs VALUES(?,?,?,?,?)",
                        (parent.source_id, identity, parent.revision_id, data, hashlib.sha256(data).hexdigest()))
        return identity

    def coding_input(self, source_id: str, input_id: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT payload,sha256 FROM experiment_coding_inputs WHERE source_id=? AND input_id=?",
                              (source_id, input_id)).fetchone()
            if row is None:
                raise KeyError("Frozen coding input not found")
            data = row["payload"]
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError("Frozen coding input failed its integrity check")
            return unpacked(data)

    def checkpoints(self, source_id: str) -> dict[str, str]:
        with self.connect() as con:
            self._workspace(con, source_id)
            rows = con.execute("SELECT revision_id,name FROM experiment_checkpoints WHERE source_id=? ORDER BY rowid",
                               (source_id,))
            return {row["revision_id"]: row["name"] for row in rows}

    def publish_candidate(self, expected: ExpectedParent, bundle: RevisionBundle, *,
                          model: str | None = None,
                          messages: Sequence[RevisionMessageInput] = ()) -> tuple[ExperimentRevision, bool]:
        """Keep every complete candidate and select it only if its parent is still current."""
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            return self._publish_candidate(con, expected, bundle, model=model, messages=messages)

    def snapshot_harness_strategy(self, source_id: str, parent_id: str, bundle: RevisionBundle) -> ExperimentRevision:
        """Freeze a Harness working copy for replay without moving saved revision pointers."""
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            parent = self._revision(con, source_id, parent_id)
            if parent.bundle_hash == bundle.bundle_hash:
                return parent
            row = con.execute(
                """SELECT revision_id FROM experiment_revisions WHERE source_id=? AND parent_id=?
                   AND bundle_hash=? AND model='deepseek-harness' LIMIT 1""",
                (source_id, parent_id, bundle.bundle_hash),
            ).fetchone()
            if row:
                return self._revision(con, source_id, row["revision_id"])
            return self._insert_revision(con, source_id, parent_id, bundle, parent.pins, model="deepseek-harness")

    def _publish_candidate(self, con: sqlite3.Connection, expected: ExpectedParent, bundle: RevisionBundle, *,
                           model: str | None = None, messages: Sequence[RevisionMessageInput] = (),
                           revision_id: str | None = None, session_id: str | None = None) -> tuple[ExperimentRevision, bool]:
        parent = self._revision(con, expected.source_id, expected.revision_id)
        candidate = self._insert_revision(con, parent.source_id, parent.revision_id, bundle, parent.pins,
                                          model=model, messages=messages, revision_id=revision_id)
        selected = self._move_workspace(con, expected, "draft_id", candidate.revision_id, session_id)
        return candidate, selected

    @staticmethod
    def _move_workspace(con: sqlite3.Connection, expected: ExpectedParent, field: Literal["draft_id", "baseline_id"],
                        revision_id: str, session_id: str | None) -> bool:
        if session_id:
            updated = con.execute(f"""UPDATE experiment_adjustment_sessions SET {field}=?
                WHERE source_id=? AND draft_id=? AND id=?""",
                (revision_id, expected.source_id, expected.revision_id, session_id))
        else:
            updated = con.execute(f"""UPDATE experiment_workspaces SET {field}=?
                WHERE source_id=? AND draft_id=?""", (revision_id, expected.source_id, expected.revision_id))
        return updated.rowcount == 1

    def _current_workspace(self, con: sqlite3.Connection, expected: ExpectedParent, session_id: str | None = None) -> ExperimentWorkspace:
        workspace = self._workspace(con, expected.source_id, session_id)
        if workspace.draft_id != expected.revision_id:
            raise Conflict("The selected experiment draft changed. Reload the workspace to continue.")
        return workspace

    def save_revision(self, expected: ExpectedParent, name: str, *, session_id: str | None = None) -> ExperimentWorkspace:
        """Name the exact selected revision and advance the saved baseline."""
        name = _checkpoint_name.validate_python(name.strip())
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            workspace = self._current_workspace(con, expected, session_id)
            con.execute("""INSERT INTO experiment_checkpoints VALUES(?,?,?)
                ON CONFLICT(source_id, revision_id) DO UPDATE SET name=excluded.name""",
                        (workspace.source_id, workspace.draft_id, name))
            self._move_workspace(con, expected, "baseline_id", workspace.draft_id, session_id)
            return self._workspace(con, workspace.source_id, session_id)

    def discard_draft(self, expected: ExpectedParent, session_id: str | None = None) -> ExperimentWorkspace:
        """Select the saved baseline while retaining the draft and its history."""
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            workspace = self._current_workspace(con, expected, session_id)
            self._move_workspace(con, expected, "draft_id", workspace.baseline_id, session_id)
            return self._workspace(con, workspace.source_id, session_id)

    def select_candidate(self, expected: ExpectedParent, revision_id: str, *, session_id: str | None = None) -> ExperimentWorkspace:
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            workspace = self._current_workspace(con, expected, session_id)
            self._revision(con, workspace.source_id, revision_id)
            job = con.execute("""SELECT j.id,s.session_id FROM experiment_coding_jobs j
                LEFT JOIN experiment_adjustment_session_jobs s ON s.job_id=j.id
                WHERE j.source_id=? AND j.candidate_id=?""", (workspace.source_id, revision_id)).fetchone()
            if (job["session_id"] if job else None) != session_id:
                raise KeyError("Candidate not found in this adjustment session")
            self._move_workspace(con, expected, "draft_id", revision_id, session_id)
            if session_id and job:
                con.execute("UPDATE experiment_coding_jobs SET selected=1 WHERE id=?", (job["id"],))
            return self._workspace(con, workspace.source_id, session_id)

    def restore_revision(self, expected: ExpectedParent, checkpoint_id: str, *, session_id: str | None = None) -> ExperimentRevision:
        """Branch a new draft from an existing checkpoint, keeping the saved baseline."""
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            workspace = self._current_workspace(con, expected, session_id)
            if not con.execute("SELECT 1 FROM experiment_checkpoints WHERE source_id=? AND revision_id=?",
                               (workspace.source_id, checkpoint_id)).fetchone():
                raise KeyError("Saved experiment revision not found")
            checkpoint = self._revision(con, workspace.source_id, checkpoint_id)
            draft = self._insert_revision(con, checkpoint.source_id, checkpoint.revision_id,
                                          checkpoint.bundle, checkpoint.pins)
            validation = con.execute("""SELECT report FROM experiment_strategy_validation
                WHERE source_id=? AND revision_id=?""", (workspace.source_id, checkpoint_id)).fetchone()
            if validation:
                report = {**unpacked(validation["report"]), "revision_id": draft.revision_id}
                self._save_strategy_validation(con, report)
            self._move_workspace(con, expected, "draft_id", draft.revision_id, session_id)
            return draft

    @staticmethod
    def _recover(con: sqlite3.Connection) -> None:
        now = time.time()
        stale = con.execute("SELECT id,cancel FROM batches WHERE state IN ('queued','loading','processing') "
                            "AND lease_until < ?", (now,)).fetchall()
        for row in stale:
            state = "cancelled" if row["cancel"] else "interrupted"
            reason = "Cancelled by user; partial results are retained." if row["cancel"] else "Worker lease expired; start a new batch to retry."
            con.execute("UPDATE batches SET state=?, updated=?, error=? WHERE id=?",
                        (state, now, reason, row["id"]))
            con.execute("UPDATE runs SET state=?,error=? WHERE batch=? "
                        "AND state IN ('queued','processing')",
                        (state, reason, row["id"]))

    def create(self, request: dict, manifest: list[dict], *, comparison: tuple[str, str, str] | None = None) -> tuple[str, bool]:
        digest = hashlib.sha256(packed({k: v for k, v in request.items()
                                       if k != "idempotency_key"})).hexdigest()
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            old = con.execute("SELECT id,request_hash FROM batches WHERE idempotency_key=?",
                              (request["idempotency_key"],)).fetchone()
            if old:
                if old["request_hash"] != digest:
                    raise Conflict("This request key was already used with different inputs")
                if comparison and not con.execute("""SELECT 1 FROM experiment_comparisons
                    WHERE baseline_batch=? AND candidate_batch=? AND source_id=? AND baseline_revision=?""",
                                                  (old["id"], *comparison)).fetchone():
                    raise Conflict("This request key was already used outside this comparison")
                return old["id"], False
            if con.execute("SELECT 1 FROM batches WHERE state IN ('queued','loading','processing')").fetchone():
                raise Conflict("An experiment batch is already running; cancel it or wait for completion")
            batch_id, now = uuid.uuid4().hex, time.time()
            con.execute("INSERT INTO batches VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (batch_id, digest, request["idempotency_key"], packed(request),
                         packed(manifest), "queued", now, now, now + LEASE_SECONDS, 0,
                         packed({"stage": "queued", "completed_symbols": 0,
                                 "total_symbols": None}), None))
            for source in manifest:
                state = "blocked" if source["availability"] == "blocked" else "queued"
                con.execute("INSERT INTO runs VALUES(?,?,?,0,?,?)",
                            (batch_id, source["id"], state,
                             source.get("blocker") if state == "blocked" else None,
                             packed({})))
                if revision := source.get("revision"):
                    con.execute("INSERT INTO experiment_revision_runs VALUES(?,?,?)",
                                (source["id"], revision["revision_id"], batch_id))
            if comparison:
                con.execute("""INSERT INTO experiment_comparisons
                    (candidate_batch,source_id,baseline_revision,baseline_batch,created) VALUES(?,?,?,?,?)""",
                            (*comparison, batch_id, now))
            return batch_id, True

    def latest_comparison(self, candidate_batch: str, source_id: str) -> dict | None:
        with self.connect() as con:
            row = con.execute("""SELECT * FROM experiment_comparisons WHERE candidate_batch=? AND source_id=?
                ORDER BY created DESC LIMIT 1""", (candidate_batch, source_id)).fetchone()
            return dict(row) if row else None

    def latest_revision_run(self, source_id: str, session_id: str | None = None) -> dict | None:
        with self.connect() as con:
            row = con.execute("""SELECT r.batch_id,r.revision_id,b.state FROM experiment_revision_runs r
                JOIN batches b ON b.id=r.batch_id LEFT JOIN experiment_comparisons c ON c.baseline_batch=b.id
                WHERE r.source_id=? AND c.baseline_batch IS NULL AND (? IS NULL OR r.revision_id IN (
                    SELECT draft_id FROM experiment_adjustment_sessions WHERE source_id=r.source_id AND id=?
                    UNION SELECT baseline_id FROM experiment_adjustment_sessions WHERE source_id=r.source_id AND id=?
                    UNION SELECT j.candidate_id FROM experiment_coding_jobs j
                        JOIN experiment_adjustment_session_jobs s ON s.job_id=j.id
                        WHERE j.source_id=r.source_id AND s.session_id=? AND j.selected=1
                )) ORDER BY b.created DESC LIMIT 1""",
                (source_id, session_id, session_id, session_id, session_id)).fetchone()
            return dict(row) if row else None

    def completed_revision_runs(self, source_id: str, revision_id: str) -> list[str]:
        with self.connect() as con:
            rows = con.execute("""SELECT b.id FROM experiment_revision_runs r JOIN batches b ON b.id=r.batch_id
                JOIN runs run ON run.batch=b.id AND run.source=r.source_id
                WHERE r.source_id=? AND r.revision_id=? AND b.cancel=0
                    AND b.state IN ('completed','completed-with-blockers') AND run.state='completed'
                ORDER BY b.created DESC""", (source_id, revision_id))
            return [row["id"] for row in rows]

    def revision_commit(self, source_id: str, revision_id: str) -> dict | None:
        with self.connect() as con:
            row = con.execute("SELECT payload FROM experiment_revision_commits WHERE source_id=? AND revision_id=?",
                              (source_id, revision_id)).fetchone()
            return unpacked(row["payload"]) if row else None

    def save_revision_commit(self, source_id: str, revision_id: str, record: dict) -> None:
        with self.connect() as con:
            con.execute("""INSERT INTO experiment_revision_commits VALUES(?,?,?)
                ON CONFLICT(source_id,revision_id) DO UPDATE SET payload=excluded.payload""",
                        (source_id, revision_id, packed(record)))

    def batch(self, batch_id: str, *, manifest: bool = False) -> dict:
        with self.connect() as con:
            self._recover(con)
            row = con.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
            if row is None:
                raise KeyError("Experiment batch not found")
            out = dict(row)
            out["request"] = unpacked(out["request"])
            out["progress"] = unpacked(out["progress"])
            if manifest:
                out["manifest"] = unpacked(out["manifest"])
            else:
                out.pop("manifest")
            for key in ("request_hash", "idempotency_key", "lease_until"):
                out.pop(key)
            return out

    def listing(self, limit: int = 30) -> list[dict]:
        with self.connect() as con:
            self._recover(con)
            rows = con.execute("SELECT id,state,created,updated,error,request,progress FROM batches "
                               "ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
            return [{**dict(r), "request": unpacked(r["request"]),
                     "progress": unpacked(r["progress"])} for r in rows]

    def runs(self, batch_id: str, *, summaries: bool = True) -> list[dict]:
        with self.connect() as con:
            if summaries:
                rows = con.execute("SELECT * FROM runs WHERE batch=? ORDER BY source", (batch_id,)).fetchall()
                return [{**dict(row), "summary": unpacked(row["summary"])} for row in rows]
            rows = con.execute("SELECT source,state,progress,error FROM runs WHERE batch=? ORDER BY source",
                               (batch_id,)).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def _pages(con: sqlite3.Connection, sql: str, params: tuple, delete: str) -> int:
        """Delete in short transactions so a lease heartbeat is never starved."""
        total = 0
        while True:
            rows = con.execute(sql, (*params, PRUNE_PAGE)).fetchall()
            if not rows:
                return total
            keys = [row[0] for row in rows]
            marks = ",".join("?" for _ in keys)
            total += max(con.execute(delete.format(marks=marks), (*params, *keys)).rowcount, 0)
            con.commit()

    def prune(self, keep: int, *, protect: str | None = None) -> dict:
        """Delete every batch older than the newest ``keep``; ``protect`` is never removed."""
        with self.connect() as con:
            ordered = [row["id"] for row in con.execute("SELECT id FROM batches ORDER BY created DESC")]
            retained = set(ordered[:max(1, keep)])
            if protect:
                retained.add(protect)
            dropped = [batch for batch in ordered if batch not in retained]
            if not dropped:
                return {"batches": 0, "rows": 0, "freelist_bytes": 0}
            page_size = con.execute("PRAGMA page_size").fetchone()[0]
            rows = 0
            for batch in dropped:
                for source, kind in con.execute(
                        "SELECT source,kind FROM evidence WHERE batch=? GROUP BY source,kind",
                        (batch,)).fetchall():
                    lower = -1
                    while True:
                        bound = con.execute(
                            "SELECT seq FROM evidence WHERE batch=? AND source=? AND kind=? AND seq>? "
                            "ORDER BY seq LIMIT 1 OFFSET ?",
                            (batch, source, kind, lower, PRUNE_CHUNK - 1)).fetchone()
                        if bound is None:
                            rows += max(con.execute(
                                "DELETE FROM evidence WHERE batch=? AND source=? AND kind=? AND seq>?",
                                (batch, source, kind, lower)).rowcount, 0)
                            con.commit()
                            break
                        rows += max(con.execute(
                            "DELETE FROM evidence WHERE batch=? AND source=? AND kind=? AND seq>? AND seq<=?",
                            (batch, source, kind, lower, bound[0])).rowcount, 0)
                        lower = bound[0]
                        con.commit()
                for source, kind in con.execute(
                        "SELECT source,kind FROM evidence_dates WHERE batch=? GROUP BY source,kind",
                        (batch,)).fetchall():
                    lower = ("", -1)
                    while True:
                        bound = con.execute(
                            "SELECT day,seq FROM evidence_dates WHERE batch=? AND source=? AND kind=? "
                            "AND (day,seq)>(?,?) ORDER BY day,seq LIMIT 1 OFFSET ?",
                            (batch, source, kind, lower[0], lower[1], PRUNE_CHUNK - 1)).fetchone()
                        if bound is None:
                            rows += max(con.execute(
                                "DELETE FROM evidence_dates WHERE batch=? AND source=? AND kind=? AND (day,seq)>(?,?)",
                                (batch, source, kind, lower[0], lower[1])).rowcount, 0)
                            con.commit()
                            break
                        rows += max(con.execute(
                            "DELETE FROM evidence_dates WHERE batch=? AND source=? AND kind=? "
                            "AND (day,seq)>(?,?) AND (day,seq)<=(?,?)",
                            (batch, source, kind, lower[0], lower[1], bound[0], bound[1])).rowcount, 0)
                        lower = (bound[0], bound[1])
                        con.commit()
                for table in ("results", "datasets", "experiment_streams", "quarantine"):
                    rows += self._pages(con, f"SELECT symbol FROM {table} WHERE batch=? ORDER BY symbol LIMIT ?",
                                        (batch,), f"DELETE FROM {table} WHERE batch=? AND symbol IN ({{marks}})")
                rows += max(con.execute("DELETE FROM runs WHERE batch=?", (batch,)).rowcount, 0)
                rows += max(con.execute("DELETE FROM experiment_revision_runs WHERE batch_id=?",
                                        (batch,)).rowcount, 0)
                rows += max(con.execute(
                    "DELETE FROM experiment_comparisons WHERE baseline_batch=? OR candidate_batch=?",
                    (batch, batch)).rowcount, 0)
                rows += max(con.execute("DELETE FROM batches WHERE id=?", (batch,)).rowcount, 0)
                con.commit()
            free = con.execute("PRAGMA freelist_count").fetchone()[0]
            return {"batches": len(dropped), "rows": rows, "freelist_bytes": free * page_size}

    def heartbeat(self, batch_id: str, stage: str, progress: dict) -> bool:
        with self.connect() as con:
            now = time.time()
            changed = con.execute("UPDATE batches SET state=?,progress=?,updated=?,lease_until=? "
                                  "WHERE id=? AND state IN ('queued','loading','processing')",
                                  (stage, packed(progress), now, now + LEASE_SECONDS, batch_id)).rowcount
            row = con.execute("SELECT cancel FROM batches WHERE id=?", (batch_id,)).fetchone()
            return bool(changed and row and not row["cancel"])

    def cancelled(self, batch_id: str) -> bool:
        with self.connect() as con:
            row = con.execute("SELECT cancel,state FROM batches WHERE id=?", (batch_id,)).fetchone()
            return row is None or bool(row["cancel"]) or row["state"] in TERMINAL

    def cancel(self, batch_id: str) -> None:
        with self.connect() as con:
            row = con.execute("SELECT state FROM batches WHERE id=?", (batch_id,)).fetchone()
            if row is None:
                raise KeyError("Experiment batch not found")
            if row["state"] not in TERMINAL:
                con.execute("UPDATE batches SET cancel=1,updated=? WHERE id=?", (time.time(), batch_id))

    def finish(self, batch_id: str, state: str, error: str | None = None) -> None:
        if state not in TERMINAL:
            raise ValueError("Expected a terminal batch state")
        with self.connect() as con:
            # An expired worker cannot overwrite the replacement/interrupted state.
            con.execute("UPDATE batches SET state=?,error=?,updated=? WHERE id=? "
                        "AND state IN ('queued','loading','processing')",
                        (state, error, time.time(), batch_id))
            unfinished = "cancelled" if state == "cancelled" else "failed"
            con.execute("UPDATE runs SET state=?,error=? WHERE batch=? AND state IN ('queued','processing')",
                        (unfinished, error or "Batch ended before this folder finished", batch_id))

    def update_run(self, batch_id: str, source: str, state: str,
                   progress: int, summary: dict, error: str | None = None) -> None:
        with self.connect() as con:
            con.execute("UPDATE runs SET state=?,progress=?,summary=?,error=? WHERE batch=? AND source=?",
                        (state, progress, packed(summary), error, batch_id, source))

    def save_quarantine(self, batch_id: str, symbol: str, issues: list[dict]) -> None:
        with self.connect() as con:
            con.execute("INSERT INTO quarantine VALUES(?,?,?)", (batch_id, symbol, packed(issues)))

    def quarantined(self, batch_id: str) -> Iterator[dict]:
        with self.connect() as con:
            for row in con.execute("SELECT symbol,payload FROM quarantine WHERE batch=? ORDER BY symbol", (batch_id,)):
                for issue in unpacked(row["payload"]):
                    yield {"symbol": row["symbol"], **issue}

    def dataset(self, batch_id: str, symbol: str, rows: list[dict]) -> str:
        payload = packed(rows)
        digest = hashlib.sha256(payload).hexdigest()
        with self.connect() as con:
            con.execute("INSERT INTO datasets VALUES(?,?,?,?)", (batch_id, symbol, payload, digest))
        return digest

    def save_stream(self, batch_id: str, symbol: str, stream: FrozenStream) -> str:
        payload = packed(stream.model_dump(mode="json"))
        digest = stream.digest
        with self.connect() as con:
            written = con.execute(
                "INSERT INTO experiment_streams SELECT id,?,?,?,? FROM batches "
                "WHERE id=? AND state IN ('loading','processing') AND cancel=0 AND lease_until>? "
                "ON CONFLICT(batch,symbol,interval) DO NOTHING",
                (symbol, stream.interval, payload, digest, batch_id, time.time()),
            ).rowcount
            if not written:
                saved = con.execute(
                    "SELECT digest FROM experiment_streams WHERE batch=? AND symbol=? AND interval=?",
                    (batch_id, symbol, stream.interval),
                ).fetchone()
                if not saved or saved["digest"] != digest:
                    raise Conflict(f"Cannot save frozen {stream.interval} history for {symbol}")
        return digest

    def frozen_stream(self, batch_id: str, symbol: str, interval: Interval, *,
                      expected_digest: str | None = None) -> FrozenStream | None:
        with self.connect() as con:
            row = con.execute(
                "SELECT payload,digest FROM experiment_streams WHERE batch=? AND symbol=? AND interval=?",
                (batch_id, symbol, interval),
            ).fetchone()
        if row is None and expected_digest is None:
            return None
        if row is None or (expected_digest is not None and row["digest"] != expected_digest):
            raise ValueError(f"Missing or changed frozen {interval} digest for {symbol}")
        stream = FrozenStream.model_validate(unpacked(row["payload"]))
        if stream.interval != interval or stream.digest != row["digest"]:
            raise ValueError(f"Frozen {interval} history failed its digest check for {symbol}")
        return stream

    def frozen_inputs(self, batch_id: str) -> dict:
        batch = self.batch(batch_id)
        progress = batch["progress"]
        if (batch["state"] not in {"completed", "completed-with-blockers"} or not progress.get("symbols")
                or not progress.get("effective_last_session") or not progress.get("history_closed_through")
                or not progress.get("dataset_sha256") or not progress.get("engine_sha256")):
            raise ValueError("This batch has no complete reproducible input manifest")
        symbols = progress["symbols"]
        errors = {error["symbol"]: error["reason"] for error in progress["data_errors"]}
        with self.connect() as con:
            digests = {row["symbol"]: row["digest"] for row in con.execute(
                "SELECT symbol,digest FROM datasets WHERE batch=?", (batch_id,))}
        if (len(symbols) != len(set(symbols)) or len(errors) != len(progress["data_errors"])
                or digests.keys() & errors.keys() or digests.keys() | errors.keys() != set(symbols)):
            raise ValueError("Saved input coverage does not match the resolved symbol universe")
        manifest = hashlib.sha256()
        for symbol in symbols:
            if symbol in digests:
                manifest.update(f"{symbol}:{digests[symbol]}\n".encode())
        if manifest.hexdigest() != progress["dataset_sha256"]:
            raise ValueError("Saved dataset digest does not match the resolved symbol inputs")
        return {"request": batch["request"], "progress": progress, "digests": digests, "errors": errors}

    def frozen_symbol(self, batch_id: str, symbol: str, expected_digest: str | None) -> tuple[list[dict] | None, list[dict]]:
        with self.connect() as con:
            tape = con.execute("SELECT digest,payload FROM datasets WHERE batch=? AND symbol=?", (batch_id, symbol)).fetchone()
            quarantine = con.execute("SELECT payload FROM quarantine WHERE batch=? AND symbol=?", (batch_id, symbol)).fetchone()
        rows = None
        if expected_digest is not None:
            if tape is None or tape["digest"] != expected_digest or hashlib.sha256(tape["payload"]).hexdigest() != expected_digest:
                raise ValueError(f"Frozen dataset failed its digest check for {symbol}")
            rows = unpacked(tape["payload"])
        elif tape is not None:
            raise ValueError(f"Unexpected dataset for absent symbol {symbol}")
        return rows, unpacked(quarantine["payload"]) if quarantine else []

    def variant_coverage(self, batch_id: str, source_id: str, *, holdout: bool = False) -> dict[str, set[str]]:
        evaluated = {}
        with self.connect() as con:
            for row in con.execute("SELECT symbol,payload FROM results WHERE batch=? AND source=?", (batch_id, source_id)):
                result = unpacked(row["payload"])
                if holdout:
                    result = result.get("holdout", {})
                for name, variant in result.get("variants", {}).items():
                    if variant.get("status") == "completed":
                        evaluated.setdefault(name, set()).add(row["symbol"])
        return evaluated

    def save_result(self, batch_id: str, source: str, symbol: str, result: dict, *, fenced: bool = False) -> None:
        with self.connect() as con:
            if fenced:
                con.execute("BEGIN IMMEDIATE")
                owns_lease = con.execute(
                    "SELECT 1 FROM batches WHERE id=? AND state IN ('loading','processing') AND cancel=0 AND lease_until>?",
                    (batch_id, time.time()),
                ).fetchone()
                if owns_lease is None:
                    raise Conflict("Batch stopped before the result could be saved")
            con.execute("INSERT INTO results VALUES(?,?,?,?)", (batch_id, source, symbol, packed(result)))
            # One statement per page instead of two per row: evidence rows keep
            # the caller's order without a round trip for every insert.
            seq = con.execute("SELECT COALESCE(MAX(seq),0) FROM evidence").fetchone()[0]
            rows, dates = [], []
            for prefix, sample in (("", result), ("holdout-", result.get("holdout", {}))):
                for kind in EVIDENCE_KINDS:
                    for row in sample.get(kind, []):
                        seq += 1
                        rows.append((seq, batch_id, source, prefix + kind, symbol, packed(row)))
                        day = row.get("exit_date") or row.get("mark_date") or row.get("date") or ""
                        stamp = row.get("exit_time") or row.get("mark_time") or row.get("timestamp")
                        if stamp is not None:
                            day = f"{day}T{stamp + 10_000_000_000:012d}"
                        dates.append((batch_id, source, prefix + kind, day, seq))
            if rows:
                con.executemany(
                    "INSERT INTO evidence(seq,batch,source,kind,symbol,payload) VALUES(?,?,?,?,?,?)", rows)
                con.executemany("INSERT INTO evidence_dates VALUES(?,?,?,?,?)", dates)

    @staticmethod
    def _lazy_logs(con: sqlite3.Connection, batch_id: str, source: str, kind: str, *,
                   after: int, limit: int, symbol: str | None) -> dict:
        """Page log records out of the packed results saved for each symbol."""
        holdout = kind.startswith("holdout-")
        query, args = "SELECT symbol FROM results WHERE batch=? AND source=?", [batch_id, source]
        if symbol:
            query += " AND symbol=?"
            args.append(symbol)
        symbols = [row["symbol"] for row in con.execute(query + " ORDER BY symbol", args)]
        index, skip = 0, 0
        if after >= LOG_CURSOR_BASE:
            index, skip = divmod(after - LOG_CURSOR_BASE, LOG_SYMBOL_SPAN)
            skip += 1
            if skip >= LOG_SYMBOL_SPAN:
                index, skip = index + 1, 0
        rows, last_cursor = [], None
        for position in range(index, len(symbols)):
            payload = con.execute(
                "SELECT payload FROM results WHERE batch=? AND source=? AND symbol=?",
                (batch_id, source, symbols[position])).fetchone()
            if payload is None:
                continue
            sample = unpacked(payload["payload"])
            if holdout:
                sample = sample.get("holdout") or {}
            logs = sample.get("logs") or []
            first = skip if position == index else 0
            for offset, row in enumerate(logs[first:], start=first):
                if len(rows) == limit:
                    return {"rows": rows, "next": last_cursor, "total": None}
                rows.append(row)
                last_cursor = LOG_CURSOR_BASE + position * LOG_SYMBOL_SPAN + offset
        return {"rows": rows, "next": None, "total": None}

    def evidence(self, batch_id: str, source: str, kind: str, *, after: int = 0,
                 limit: int = 100, symbol: str | None = None, chronological: bool = False) -> dict:
        with self.connect() as con:
            if kind.removeprefix("holdout-") == "logs":
                stored = con.execute("SELECT 1 FROM evidence WHERE batch=? AND source=? AND kind=? LIMIT 1",
                                     (batch_id, source, kind)).fetchone()
                if stored is None:
                    return self._lazy_logs(con, batch_id, source, kind, after=after, limit=limit, symbol=symbol)
            clause, params = "batch=? AND source=? AND kind=? AND seq>?", [batch_id, source, kind, after]
            if symbol:
                clause += " AND symbol=?"
                params.append(symbol)
            if chronological:
                query = ("SELECT e.seq,e.symbol,e.payload FROM evidence_dates d JOIN evidence e ON e.seq=d.seq "
                         "WHERE d.batch=? AND d.source=? AND d.kind=?")
                args = [batch_id, source, kind]
                if after:
                    cursor = con.execute("SELECT day FROM evidence_dates WHERE batch=? AND source=? AND kind=? AND seq=?",
                                         (batch_id, source, kind, after)).fetchone()
                    if cursor is None:
                        self.record(batch_id, source, after)
                        raise ValueError("Cursor belongs to a different table")
                    query += " AND (d.day,d.seq)>(?,?)"
                    args.extend([cursor["day"], after])
                if symbol:
                    query += " AND e.symbol=?"
                    args.append(symbol)
                rows = con.execute(query + " ORDER BY d.day,d.seq LIMIT ?", [*args, limit+1]).fetchall()
            else:
                rows = con.execute(f"SELECT seq,symbol,payload FROM evidence WHERE {clause} ORDER BY seq LIMIT ?",
                                   [*params, limit + 1]).fetchall()
            count_clause = clause.replace(" AND seq>?", "")
            count_params = [batch_id, source, kind] + ([symbol] if symbol else [])
            total = con.execute(f"SELECT COUNT(*) FROM evidence WHERE {count_clause}", count_params).fetchone()[0]
            return {"rows": [{"cursor": r["seq"], **unpacked(r["payload"])} for r in rows[:limit]],
                    "next": rows[limit - 1]["seq"] if len(rows) > limit else None,
                    "total": total}

    def chart(self, batch_id: str, symbol: str) -> list[dict]:
        with self.connect() as con:
            row = con.execute("SELECT payload FROM datasets WHERE batch=? AND symbol=?",
                              (batch_id, symbol)).fetchone()
            if row is None:
                raise KeyError("No frozen history for this symbol")
            return unpacked(row["payload"])

    def result(self, batch_id: str, source: str, symbol: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT payload FROM results WHERE batch=? AND source=? AND symbol=?",
                              (batch_id, source, symbol)).fetchone()
        if row is None:
            raise KeyError("No saved result for this symbol")
        return unpacked(row["payload"])

    def results(self, batch_id: str, source: str) -> Iterator[dict]:
        """Read a folder's packed results one symbol at a time."""
        with self.connect() as con:
            for row in con.execute("SELECT payload FROM results WHERE batch=? AND source=? ORDER BY symbol",
                                   (batch_id, source)):
                yield unpacked(row["payload"])

    def trade_decisions(self, batch_id: str, source: str, position: dict) -> tuple[dict, dict]:
        """Recover entry evidence and the exit trigger from the holding's frozen sample."""
        entry = position.get("evidence") or {}
        exit_trigger = position.get("exit_trigger") or {}
        if entry and exit_trigger:
            return entry, exit_trigger
        with self.connect() as con:
            row = con.execute("SELECT payload FROM results WHERE batch=? AND source=? AND symbol=?",
                              (batch_id, source, position["symbol"])).fetchone()
        if row is None:
            return entry, exit_trigger
        sample = unpacked(row["payload"])
        if position["record_kind"].startswith("holdout-"):
            sample = sample.get("holdout", {})
        last_day = position.get("exit_date") or position["date"]
        for event in sample.get("signals", []):
            if event["variant"] != position["variant"]:
                continue
            if event["status"] == "entry-queued" and event["date"] == position.get("signal_date"):
                entry = entry or event.get("evidence") or {}
            if (event["status"] == "exit-queued" and not exit_trigger
                    and position["entry_date"] <= event["date"] <= last_day):
                exit_trigger = event
        return entry, exit_trigger

    def record(self, batch_id: str, source: str, cursor: int) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT payload,kind FROM evidence WHERE batch=? AND source=? AND seq=?",
                              (batch_id, source, cursor)).fetchone()
            if row is None:
                raise KeyError("Saved experiment record not found")
            return {**unpacked(row["payload"]), "record_kind": row["kind"]}

    def hidden_sources(self) -> set[str]:
        with self.connect() as con:
            return {row[0] for row in con.execute("SELECT source_id FROM experiment_hidden_sources")}

    def hide_source(self, source_id: str) -> None:
        """Suppress a folder that ships with the catalog without editing its manifest."""
        with self.connect() as con:
            con.execute("INSERT INTO experiment_hidden_sources VALUES(?,?) ON CONFLICT(source_id) DO NOTHING",
                        (source_id, time.time()))

    def unhide_source(self, source_id: str) -> None:
        with self.connect() as con:
            con.execute("DELETE FROM experiment_hidden_sources WHERE source_id=?", (source_id,))

    def delete_source(self, source_id: str) -> dict:
        """Remove every store record owned by one generated source folder."""
        tables = ("experiment_workspaces", "experiment_adjustment_sessions", "experiment_revisions",
                  "experiment_checkpoints", "experiment_revision_messages", "experiment_strategy_validation",
                  "experiment_coding_inputs", "experiment_coding_usage", "experiment_coding_jobs",
                  "experiment_revision_runs", "experiment_revision_commits", "experiment_comparisons")
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            removed = {}
            for table in tables:
                removed[table] = max(con.execute(f"DELETE FROM {table} WHERE source_id=?", (source_id,)).rowcount, 0)
            con.execute("""DELETE FROM experiment_adjustment_session_jobs WHERE job_id NOT IN
                (SELECT id FROM experiment_coding_jobs)""")
            con.execute("DELETE FROM experiment_hidden_sources WHERE source_id=?", (source_id,))
            return removed

