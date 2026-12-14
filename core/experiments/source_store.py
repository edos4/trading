"""Durable URL-generation jobs and their ordered sources and versioned documents."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from uuid import uuid4

from core.experiments.source_urls import SourceEntryError, SourceSpec, parse_source
from core.experiments.store import Conflict, ExperimentStore, packed, unpacked

ACTIVE = {"queued", "preparing", "generating"}
PARKED = {"awaiting_partial_decision"}
TERMINAL = {"completed", "failed", "blocked", "interrupted", "cancelled"}
USABLE = {"ready"}
LEASE = 90
MAX_ACTIVE = 8
_ITEM_COLUMNS = ("import_id", "member_id", "ordinal", "kind", "submitted_url", "fetch_url",
                 "canonical_url", "identity", "locators", "layout", "state", "stage",
                 "message", "error", "retry_reason", "attempt", "created", "updated",
                 "manifest_name", "manifest_sha256", "metadata")
_IMPORTS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS source_imports (
        id TEXT PRIMARY KEY, url TEXT NOT NULL,
        state TEXT NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL,
        created REAL NOT NULL, updated REAL NOT NULL, lease_until REAL NOT NULL,
        attempt INTEGER NOT NULL, source_id TEXT, error TEXT,
        layout TEXT NOT NULL DEFAULT 'flat', version INTEGER NOT NULL DEFAULT 1,
        progress_revision INTEGER NOT NULL DEFAULT 0, coverage TEXT,
        accepted_attempt INTEGER, accepted_revision INTEGER, accepted_manifests TEXT)
"""
_ITEMS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS source_import_items (
        import_id TEXT NOT NULL, member_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
        kind TEXT NOT NULL, submitted_url TEXT NOT NULL, fetch_url TEXT NOT NULL,
        canonical_url TEXT NOT NULL, identity TEXT NOT NULL, locators TEXT NOT NULL,
        layout TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL,
        error TEXT, retry_reason TEXT, attempt INTEGER NOT NULL,
        created REAL NOT NULL, updated REAL NOT NULL,
        manifest_name TEXT, manifest_sha256 TEXT, metadata TEXT,
        PRIMARY KEY (import_id, member_id), UNIQUE (import_id, ordinal),
        UNIQUE (import_id, identity))
"""
_EXTRA_PARENT = {
    "layout": "TEXT NOT NULL DEFAULT 'flat'",
    "version": "INTEGER NOT NULL DEFAULT 1",
    "progress_revision": "INTEGER NOT NULL DEFAULT 0",
    "coverage": "TEXT",
    "accepted_attempt": "INTEGER",
    "accepted_revision": "INTEGER",
    "accepted_manifests": "TEXT",
}
_PENDING_ITEM = {"queued", "preparing", "generating"}


def _legacy_item_state(state: str) -> tuple[str, str]:
    if state == "completed":
        return "ready", "completed"
    if state in {"preparing", "generating"}:
        return "interrupted", "interrupted"
    return state if state in {"failed", "blocked", "cancelled", "interrupted"} else "queued", state


class SourceStore:
    def __init__(self, store: ExperimentStore):
        self.store = store
        self.root = store.root / "sources"
        with store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(_IMPORTS_SCHEMA)
            self._add_parent_columns(con)
            if self._has_legacy_url_constraint(con):
                self._rebuild_parent(con)
            con.execute(_ITEMS_SCHEMA)
            con.execute("""
                CREATE TABLE IF NOT EXISTS generated_sources (
                    id TEXT PRIMARY KEY, import_id TEXT NOT NULL UNIQUE, payload BLOB NOT NULL)
            """)
            self._backfill_items(con)

    @staticmethod
    def _columns(con, table: str) -> set[str]:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}

    @staticmethod
    def _has_legacy_url_constraint(con) -> bool:
        return bool(con.execute("""
            SELECT 1 FROM pragma_index_list('source_imports') AS idx
            JOIN pragma_index_info(idx.name) AS col
            WHERE idx.origin = 'u' AND col.name = 'url'
        """).fetchone())

    @classmethod
    def _add_parent_columns(cls, con) -> None:
        existing = cls._columns(con, "source_imports")
        for name, declaration in _EXTRA_PARENT.items():
            if name not in existing:
                con.execute(f"ALTER TABLE source_imports ADD COLUMN {name} {declaration}")

    @classmethod
    def _rebuild_parent(cls, con) -> None:
        """Drop the historical global UNIQUE(url) while keeping every job row."""
        old = cls._columns(con, "source_imports")
        con.execute("ALTER TABLE source_imports RENAME TO source_imports_legacy")
        con.execute(_IMPORTS_SCHEMA)
        names = [name for name in ("id", "url", "state", "stage", "message", "created", "updated",
                                   "lease_until", "attempt", "source_id", "error") if name in old]
        con.execute(f"INSERT INTO source_imports ({','.join(names)}) SELECT {','.join(names)} "
                    "FROM source_imports_legacy")
        con.execute("DROP TABLE source_imports_legacy")

    @classmethod
    def _backfill_items(cls, con) -> None:
        """One flat video member per legacy parent, keeping stored bytes and IDs."""
        rows = con.execute("SELECT * FROM source_imports WHERE id NOT IN "
                           "(SELECT DISTINCT import_id FROM source_import_items)").fetchall()
        for row in rows:
            job = dict(row)
            try:
                spec = parse_source(job["url"], 1)
            except (ValueError, SourceEntryError):
                spec = SourceSpec(slot=1, kind="video", submitted=job["url"], fetch_url=job["url"],
                                  canonical=job["url"], identity=f"legacy:{job['id']}", locators={})
            state, stage = _legacy_item_state(job["state"])
            con.execute("""
                INSERT OR IGNORE INTO source_import_items
                (import_id, member_id, ordinal, kind, submitted_url, fetch_url, canonical_url, identity,
                 locators, layout, state, stage, message, error, retry_reason, attempt, created, updated,
                 manifest_name, manifest_sha256, metadata)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (job["id"], "s01", 1, spec.kind, job["url"], spec.fetch_url, spec.canonical, spec.identity,
                  json.dumps(spec.locators, sort_keys=True), "flat", state, stage, job["message"],
                  job["error"], None, job["attempt"], job["created"], job["updated"], None, None, None))

    @staticmethod
    def _recover(con) -> None:
        now = time.time()
        expired = "SELECT id FROM source_imports WHERE state IN ('queued','preparing','generating') AND lease_until < ?"
        con.execute(f"UPDATE source_import_items SET state='interrupted', stage='interrupted', updated=? "
                    f"WHERE state IN ('queued','preparing','generating') AND import_id IN ({expired})", (now, now))
        con.execute("UPDATE source_imports SET state='interrupted', stage='interrupted', "
                    "message='Generation was interrupted. Retry to continue from saved evidence.', "
                    "error='Worker lease expired', updated=? WHERE state IN ('queued','preparing','generating') "
                    "AND lease_until < ?", (now, now))

    def _sources(self, con, identity: str) -> list[dict]:
        rows = con.execute("SELECT * FROM source_import_items WHERE import_id=? ORDER BY ordinal",
                           (identity,)).fetchall()
        return [self._item(row) for row in rows]

    @staticmethod
    def _item(row) -> dict:
        item = dict(row)
        try:
            item["locators"] = json.loads(item.get("locators") or "{}")
        except ValueError:
            item["locators"] = {}
        try:
            item["metadata"] = json.loads(item["metadata"]) if item.get("metadata") else None
        except ValueError:
            item["metadata"] = None
        return item

    def get(self, identity: str) -> dict:
        with self.store.connect() as con:
            self._recover(con)
            row = con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise KeyError("Unknown URL experiment")
            job = dict(row)
            job["sources"] = self._sources(con, identity)
            return job

    def listing(self) -> list[dict]:
        with self.store.connect() as con:
            self._recover(con)
            jobs = [dict(row) for row in con.execute("SELECT * FROM source_imports ORDER BY created DESC")]
            groups = {}
            for row in con.execute("SELECT * FROM source_import_items ORDER BY import_id, ordinal"):
                groups.setdefault(row["import_id"], []).append(self._item(row))
            for job in jobs:
                job["sources"] = groups.get(job["id"], [])
            return jobs

    def existing(self, identities: list[str]) -> dict[str, dict]:
        """Map an already-imported identity to the member that holds its evidence."""
        wanted = [identity for identity in dict.fromkeys(identities) if identity]
        if not wanted:
            return {}
        marks = ",".join("?" for _ in wanted)
        with self.store.connect() as con:
            self._recover(con)
            rows = con.execute(f"""
                SELECT i.identity, i.import_id, i.member_id, i.state AS member_state,
                       j.state AS import_state, j.created AS created
                FROM source_import_items i JOIN source_imports j ON j.id = i.import_id
                WHERE i.identity IN ({marks})
                ORDER BY CASE WHEN i.state = 'ready' THEN 0 ELSE 1 END, j.created DESC
            """, wanted).fetchall()
        found: dict[str, dict] = {}
        for row in rows:
            found.setdefault(row["identity"], dict(row))
        return found

    def _active_count(self, con) -> int:
        return con.execute("SELECT count(*) FROM source_imports WHERE state IN "
                           "('queued','preparing','generating')").fetchone()[0]

    def create_many(self, specs: list[SourceSpec], *, layout: str = "ordered") -> dict:
        if not specs:
            raise ValueError("At least one source is required")
        identity = "url-" + uuid4().hex[:24]
        now = time.time()
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            if self._active_count(con) >= MAX_ACTIVE:
                raise Conflict("Eight sources are already pending; wait for one to finish")
            con.execute("""
                INSERT INTO source_imports
                (id, url, state, stage, message, created, updated, lease_until, attempt, source_id, error,
                 layout, version, progress_revision, coverage, accepted_attempt, accepted_revision, accepted_manifests)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (identity, specs[0].canonical, "queued", "queued",
                  "Waiting to prepare the source" if len(specs) == 1 else f"Waiting to prepare {len(specs)} sources",
                  now, now, now + LEASE, 1, None, None, layout, 2 if layout == "ordered" else 1, 1,
                  None, None, None, None))
            for ordinal, spec in enumerate(specs, start=1):
                con.execute("""
                    INSERT INTO source_import_items
                    (import_id, member_id, ordinal, kind, submitted_url, fetch_url, canonical_url, identity,
                     locators, layout, state, stage, message, error, retry_reason, attempt, created, updated,
                     manifest_name, manifest_sha256, metadata)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (identity, f"s{ordinal:02d}", ordinal, spec.kind, spec.submitted, spec.fetch_url,
                      spec.canonical, spec.identity, json.dumps(spec.locators, sort_keys=True),
                      layout, "queued", "queued", "Waiting to prepare this source", None, None, 1, now, now,
                      None, None, None))
            row = con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone()
            job = dict(row)
            job["sources"] = self._sources(con, identity)
            return job

    def create(self, url: str) -> dict:
        """Compatibility entry point for one already-canonical video link."""
        try:
            spec = parse_source(url, 1)
        except SourceEntryError as exc:
            raise ValueError(exc.reason) from None
        return self.create_many([spec], layout="flat")

    def retry(self, identity: str) -> dict:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            row = con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise KeyError("Unknown URL experiment")
            if row["state"] not in TERMINAL - {"completed"} | PARKED:
                raise Conflict("Only failed, blocked, interrupted, cancelled or parked generation can be retried")
            now = time.time()
            attempt = row["attempt"] + 1
            con.execute("UPDATE source_imports SET state='queued', stage='queued', message='Retry queued', "
                        "updated=?, lease_until=?, attempt=?, error=NULL WHERE id=?",
                        (now, now + LEASE, attempt, identity))
            con.execute("UPDATE source_import_items SET state='queued', stage='queued', message='Retry queued', "
                        "error=NULL, retry_reason=NULL, attempt=?, updated=? "
                        "WHERE import_id=? AND state NOT IN ('ready')", (attempt, now, identity))
            job = dict(con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone())
            job["sources"] = self._sources(con, identity)
            return job

    def claim(self, identity: str) -> int | None:
        with self.store.connect() as con:
            row = con.execute("UPDATE source_imports SET state='preparing', stage='preparing', "
                              "updated=?, lease_until=? WHERE id=? AND state='queued' RETURNING attempt",
                              (time.time(), time.time() + LEASE, identity)).fetchone()
            return row[0] if row else None

    def update(self, identity: str, *, attempt: int, state: str, stage: str, message: str,
               error: str | None = None) -> bool:
        with self.store.connect() as con:
            changed = con.execute("UPDATE source_imports SET state=?, stage=?, message=?, error=?, "
                                  "updated=?, lease_until=?, progress_revision=progress_revision+1 "
                                  "WHERE id=? AND attempt=? AND state IN ('preparing','generating') "
                                  "AND lease_until >= ?",
                                  (state, stage, message, error, time.time(), time.time() + LEASE,
                                   identity, attempt, time.time())).rowcount
            if changed:
                con.execute("UPDATE source_import_items SET updated=? WHERE import_id=? "
                            "AND state IN ('queued','preparing','generating')", (time.time(), identity))
            return bool(changed)

    def heartbeat(self, identity: str, attempt: int) -> bool:
        with self.store.connect() as con:
            return bool(con.execute("UPDATE source_imports SET lease_until=?, updated=? WHERE id=? "
                                    "AND attempt=? AND state IN ('preparing','generating')",
                                    (time.time() + LEASE, time.time(), identity, attempt)).rowcount)

    def item_update(self, identity: str, member_id: str, *, attempt: int, state: str, stage: str,
                    message: str, error: str | None = None, retry_reason: str | None = None,
                    manifest_name: str | None = None, manifest_sha256: str | None = None,
                    metadata: dict | None = None, locators: dict | None = None) -> bool:
        """Fence a member write on the parent attempt, active state and live lease."""
        now = time.time()
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            parent = con.execute("SELECT attempt, state, lease_until, progress_revision FROM source_imports "
                                 "WHERE id=?", (identity,)).fetchone()
            if (parent is None or parent["attempt"] != attempt or parent["state"] not in {"preparing", "generating"}
                    or parent["lease_until"] < now):
                return False
            sets = ["state=?", "stage=?", "message=?", "error=?", "retry_reason=?", "updated=?"]
            values: list = [state, stage, message, error, retry_reason, now]
            for name, value in (("manifest_name", manifest_name), ("manifest_sha256", manifest_sha256),
                                ("metadata", json.dumps(metadata, sort_keys=True) if metadata is not None else None),
                                ("locators", json.dumps(locators, sort_keys=True) if locators is not None else None)):
                if value is not None:
                    sets.append(f"{name}=?")
                    values.append(value)
            values.extend([identity, member_id])
            changed = con.execute(f"UPDATE source_import_items SET {','.join(sets)} "
                                  "WHERE import_id=? AND member_id=?", values).rowcount
            if changed:
                con.execute("UPDATE source_imports SET updated=?, lease_until=?, "
                            "progress_revision=progress_revision+1 WHERE id=?",
                            (now, now + LEASE, identity))
            return bool(changed)

    def item(self, identity: str, member_id: str) -> dict | None:
        with self.store.connect() as con:
            row = con.execute("SELECT * FROM source_import_items WHERE import_id=? AND member_id=?",
                              (identity, member_id)).fetchone()
        return self._item(row) if row else None

    def park(self, identity: str, *, attempt: int, message: str, error: str | None = None) -> bool:
        with self.store.connect() as con:
            return bool(con.execute("UPDATE source_imports SET state='awaiting_partial_decision', stage='parked', "
                                    "message=?, error=?, updated=?, lease_until=0, "
                                    "progress_revision=progress_revision+1 "
                                    "WHERE id=? AND attempt=? AND state IN ('preparing','generating')",
                                    (message, error, time.time(), identity, attempt)).rowcount)

    def accept_partial(self, identity: str, *, attempt: int, progress_revision: int,
                       manifests: list[dict], omissions: list[dict]) -> int | None:
        """Queue a synthesis-only attempt pinned to the displayed evidence."""
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            row = con.execute("SELECT state, attempt, progress_revision FROM source_imports WHERE id=?",
                              (identity,)).fetchone()
            if (row is None or row["state"] != "awaiting_partial_decision" or row["attempt"] != attempt
                    or row["progress_revision"] != progress_revision):
                return None
            if self._active_count(con) >= MAX_ACTIVE:
                raise Conflict("Eight sources are already pending; wait for one to finish")
            now = time.time()
            next_attempt = attempt + 1
            accepted = json.dumps({"manifests": manifests, "omissions": omissions}, sort_keys=True)
            con.execute("UPDATE source_imports SET state='queued', stage='queued', message='Publishing available evidence', "
                        "updated=?, lease_until=?, attempt=?, error=NULL, accepted_attempt=?, accepted_revision=?, "
                        "accepted_manifests=?, progress_revision=progress_revision+1 WHERE id=?",
                        (now, now + LEASE, next_attempt, attempt, progress_revision, accepted, identity))
            return next_attempt

    def cancel(self, identity: str) -> dict:
        now = time.time()
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE source_imports SET state='cancelled', stage='cancelled', "
                        "message='Cancelled; saved evidence is retained', updated=?, progress_revision=progress_revision+1 "
                        "WHERE id=? AND state IN ('queued','preparing','generating','awaiting_partial_decision')",
                        (now, identity))
            con.execute("UPDATE source_import_items SET state='cancelled', stage='cancelled', message=?, updated=? "
                        "WHERE import_id=? AND state IN ('queued','preparing','generating')",
                        ("Cancelled; saved evidence is retained", now, identity))
        return self.get(identity)

    def finish(self, identity: str, source: dict, *, attempt: int, coverage: str = "full") -> bool:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT state,attempt FROM source_imports WHERE id=?", (identity,)).fetchone()
            if (row is None or row["state"] not in {"preparing", "generating"} or row["attempt"] != attempt):
                return False
            con.execute("INSERT INTO generated_sources VALUES(?,?,?)",
                        (source["id"], identity, packed(source)))
            ready = source.get("availability") == "ready"
            message = ("Experiment generated; runnable rules are ready" if ready else
                       "Experiment generated; inspect its plan for unresolved or unsupported rules")
            con.execute("UPDATE source_imports SET state='completed', stage='completed', message=?, "
                        "source_id=?, coverage=?, updated=?, error=NULL, progress_revision=progress_revision+1 "
                        "WHERE id=?", (message, source["id"], coverage, time.time(), identity))
            con.execute("UPDATE source_import_items SET state='published', stage='completed', updated=? "
                        "WHERE import_id=? AND state='ready'", (time.time(), identity))
            return True

    def sources(self) -> tuple[dict, ...]:
        with self.store.connect() as con:
            return tuple(unpacked(row[0]) for row in con.execute("SELECT payload FROM generated_sources ORDER BY rowid"))

    def generated(self, source_id: str) -> dict | None:
        """The selected immutable payload for one published experiment."""
        with self.store.connect() as con:
            row = con.execute("SELECT payload FROM generated_sources WHERE id=? OR import_id=?",
                              (source_id, source_id)).fetchone()
        return unpacked(row[0]) if row else None

    def directory(self, identity: str) -> Path:
        self.get(identity)
        return self.root / identity

    def delete(self, source_id: str, *, identity: str | None = None) -> dict:
        """Remove a generated source and the import job that produced it."""
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            jobs = {row[0] for row in con.execute(
                "SELECT id FROM source_imports WHERE source_id=? OR id=?", (source_id, source_id))}
            if identity:
                jobs.add(identity)
            removed = max(con.execute("DELETE FROM generated_sources WHERE id=?", (source_id,)).rowcount, 0)
            for job_id in jobs:
                con.execute("DELETE FROM source_import_items WHERE import_id=?", (job_id,))
                con.execute("DELETE FROM source_imports WHERE id=?", (job_id,))
            return {"source": removed, "jobs": sorted(jobs)}

    def remove_directory(self, identity: str) -> None:
        """Delete one source folder after its rows are gone; never follows a link out."""
        root = self.root.resolve()
        directory = (root / identity).resolve()
        if directory.parent != root or not directory.name:
            raise ValueError("Invalid generated source directory")
        if directory.is_dir() and not directory.is_symlink():
            shutil.rmtree(directory)
