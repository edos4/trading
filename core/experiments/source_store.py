"""Durable URL-generation jobs and their versioned source documents."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from uuid import uuid4

from core.experiments.store import Conflict, ExperimentStore, packed, unpacked

ACTIVE = {"queued", "preparing", "generating"}
TERMINAL = {"completed", "failed", "blocked", "interrupted", "cancelled"}
LEASE = 90
_IMPORTS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS source_imports (
        id TEXT PRIMARY KEY, url TEXT NOT NULL,
        state TEXT NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL,
        created REAL NOT NULL, updated REAL NOT NULL, lease_until REAL NOT NULL,
        attempt INTEGER NOT NULL, source_id TEXT, error TEXT)
"""


class SourceStore:
    def __init__(self, store: ExperimentStore):
        self.store = store
        self.root = store.root / "sources"
        with store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(_IMPORTS_SCHEMA)
            legacy_url_constraint = con.execute("""
                SELECT 1 FROM pragma_index_list('source_imports') AS idx
                JOIN pragma_index_info(idx.name) AS col
                WHERE idx.origin = 'u' AND col.name = 'url'
            """).fetchone()
            if legacy_url_constraint:
                # Keep existing job IDs, leases, and links to saved sources.
                con.execute("ALTER TABLE source_imports RENAME TO source_imports_legacy")
                con.execute(_IMPORTS_SCHEMA)
                con.execute("INSERT INTO source_imports SELECT * FROM source_imports_legacy")
                con.execute("DROP TABLE source_imports_legacy")
            con.execute("""
                CREATE TABLE IF NOT EXISTS generated_sources (
                    id TEXT PRIMARY KEY, import_id TEXT NOT NULL UNIQUE, payload BLOB NOT NULL)
            """)

    @staticmethod
    def _recover(con) -> None:
        con.execute("UPDATE source_imports SET state='interrupted', stage='interrupted', "
                    "message='Generation was interrupted. Retry to continue from saved evidence.', "
                    "error='Worker lease expired', updated=? WHERE state IN ('queued','preparing','generating') "
                    "AND lease_until < ?", (time.time(), time.time()))

    def create(self, url: str) -> dict:
        identity = "url-" + uuid4().hex[:24]
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            if con.execute("SELECT count(*) FROM source_imports WHERE state IN ('queued','preparing','generating')").fetchone()[0] >= 8:
                raise Conflict("Eight URLs are already pending; wait for one to finish")
            now = time.time()
            con.execute("INSERT INTO source_imports VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (identity, url, "queued", "queued", "Waiting to prepare the source video", now, now,
                         now + LEASE, 1, None, None))
            return dict(con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone())

    def get(self, identity: str) -> dict:
        with self.store.connect() as con:
            self._recover(con)
            row = con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise KeyError("Unknown URL experiment")
            return dict(row)

    def listing(self) -> list[dict]:
        with self.store.connect() as con:
            self._recover(con)
            return [dict(row) for row in con.execute("SELECT * FROM source_imports ORDER BY created DESC")]

    def retry(self, identity: str) -> dict:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            row = con.execute("SELECT * FROM source_imports WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise KeyError("Unknown URL experiment")
            if row["state"] not in TERMINAL - {"completed"}:
                raise Conflict("Only failed, blocked or interrupted generation can be retried")
            now = time.time()
            con.execute("UPDATE source_imports SET state='queued', stage='queued', message='Retry queued', "
                        "updated=?, lease_until=?, attempt=attempt+1, error=NULL WHERE id=?",
                        (now, now + LEASE, identity))
        return self.get(identity)

    def claim(self, identity: str) -> int | None:
        with self.store.connect() as con:
            row = con.execute("UPDATE source_imports SET state='preparing', stage='preparing', "
                              "updated=?, lease_until=? WHERE id=? AND state='queued' RETURNING attempt",
                              (time.time(), time.time() + LEASE, identity)).fetchone()
            return row[0] if row else None

    def update(self, identity: str, *, attempt: int, state: str, stage: str, message: str, error: str | None = None) -> bool:
        with self.store.connect() as con:
            return bool(con.execute("UPDATE source_imports SET state=?, stage=?, message=?, error=?, "
                                    "updated=?, lease_until=? WHERE id=? AND attempt=? AND state IN ('preparing','generating')",
                                    (state, stage, message, error, time.time(), time.time() + LEASE, identity, attempt)).rowcount)

    def heartbeat(self, identity: str, attempt: int) -> bool:
        with self.store.connect() as con:
            return bool(con.execute("UPDATE source_imports SET lease_until=?, updated=? WHERE id=? "
                                    "AND attempt=? AND state IN ('preparing','generating')",
                                    (time.time() + LEASE, time.time(), identity, attempt)).rowcount)

    def cancel(self, identity: str) -> dict:
        with self.store.connect() as con:
            con.execute("UPDATE source_imports SET state='cancelled', stage='cancelled', "
                        "message='Cancelled; saved evidence is retained', updated=? WHERE id=? "
                        "AND state IN ('queued','preparing','generating')", (time.time(), identity))
        return self.get(identity)

    def finish(self, identity: str, source: dict, *, attempt: int) -> bool:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT state,attempt FROM source_imports WHERE id=?", (identity,)).fetchone()
            if row is None or row["state"] not in {"preparing", "generating"} or row["attempt"] != attempt:
                return False
            con.execute("INSERT INTO generated_sources VALUES(?,?,?)",
                        (source["id"], identity, packed(source)))
            ready = source.get("availability") == "ready"
            message = ("Experiment generated; runnable rules are ready" if ready else
                       "Experiment generated; inspect its plan for unresolved or unsupported rules")
            con.execute("UPDATE source_imports SET state='completed', stage='completed', message=?, "
                        "source_id=?, updated=?, error=NULL WHERE id=?",
                        (message, source["id"], time.time(), identity))
            return True

    def sources(self) -> tuple[dict, ...]:
        with self.store.connect() as con:
            return tuple(unpacked(row[0]) for row in con.execute("SELECT payload FROM generated_sources ORDER BY rowid"))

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
