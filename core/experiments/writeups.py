"""Immutable experiment writeup versions backed by PostgreSQL."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from typing import Annotated

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from core.rules_db import RulesError, apply_migrations

SCHEMA = "experiment_writeups"
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations" / SCHEMA
MAX_CONTENT = 500_000
VersionNumber = Annotated[int, Field(ge=1, le=2_147_483_647)]


class WriteupStorageError(RuntimeError):
    """PostgreSQL could not complete a writeup operation."""


class WriteupMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    author: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""

    @field_validator("author", "note")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if any(char in value for char in ("\x00", "\n", "\r")):
            raise ValueError("Use a single line for the editor name and change note")
        try:
            value.encode()
        except UnicodeEncodeError:
            raise ValueError("Enter valid Unicode metadata") from None
        return value


class WriteupEdit(WriteupMetadata):
    content: str = Field(min_length=1, max_length=MAX_CONTENT)

    @field_validator("content")
    @classmethod
    def valid_content(cls, value: str) -> str:
        try:
            value.encode()
        except UnicodeEncodeError:
            raise ValueError("Enter valid Unicode Markdown") from None
        if not value.strip() or "\x00" in value:
            raise ValueError("Enter non-empty Markdown without NUL characters")
        return value


def document_diff(before: str, after: str, fromfile: str, tofile: str) -> str:
    """Produce a unified diff with standard markers for unterminated lines."""
    def lines(text: str) -> list[str]:
        parts = text.split("\n")
        return [part + "\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])

    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in unified_diff(lines(before), lines(after), fromfile=fromfile, tofile=tofile))


def baseline_version(source: dict) -> dict:
    return {"version": 1, "sha256": source["writeup_sha256"], "content": source["writeup"],
            "saved_at": source.get("generated_at"), "author": None, "note": "Original source"}


def version_summary(version: dict) -> dict:
    return {key: value for key, value in version.items() if key != "content"} | {
        "chars": len(version["content"]),
        "lines": version["content"].count("\n") + int(bool(version["content"]) and not version["content"].endswith("\n")),
    }


class WriteupStore:
    def __init__(self, dsn: str | None = None, *, schema: str = SCHEMA):
        self.dsn = dsn
        self.schema = schema

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        from data.db import build_dsn

        try:
            with psycopg.connect(self.dsn if self.dsn is not None else build_dsn(), connect_timeout=5,
                                 row_factory=dict_row, options="-c statement_timeout=20000 -c lock_timeout=5000") as con:
                con.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))
                yield con
        except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
            raise WriteupStorageError("Run scripts/setup_experiment_writeups_db.py to migrate PostgreSQL") from None
        except psycopg.Error:
            raise WriteupStorageError("PostgreSQL writeup storage could not complete the operation") from None

    def migrate(self) -> list[int]:
        with self.connect() as con:
            try:
                return apply_migrations(con, self.schema, MIGRATIONS)
            except RulesError as exc:
                raise WriteupStorageError("Experiment writeup migrations are invalid or have changed") from exc

    def heads(self) -> dict[str, dict]:
        with self.connect() as con:
            rows = con.execute("""
                SELECT DISTINCT ON (source_id) source_id, version, sha256, author, note, saved_at
                FROM writeup_versions ORDER BY source_id, version DESC
            """).fetchall()
        return {row["source_id"]: row for row in rows}

    def current(self, source: dict) -> dict:
        with self.connect() as con:
            row = con.execute("""
                SELECT version, sha256, content, author, note, saved_at
                FROM writeup_versions JOIN writeup_bodies USING (source_id, sha256)
                WHERE source_id = %s ORDER BY version DESC LIMIT 1
            """, (source["id"],)).fetchone()
        return self._checked(row) if row else baseline_version(source)

    def history(self, source: dict) -> list[dict]:
        with self.connect() as con:
            rows = con.execute("""
                SELECT version, sha256, author, note, saved_at, char_length(content) AS chars,
                       length(content) - length(replace(content, chr(10), ''))
                       + (right(content, 1) <> chr(10) AND content <> '')::int AS lines
                FROM writeup_versions JOIN writeup_bodies USING (source_id, sha256)
                WHERE source_id = %s ORDER BY version DESC
            """, (source["id"],)).fetchall()
        return [*rows, version_summary(baseline_version(source))]

    def version(self, source: dict, version: int) -> dict:
        if version == 1:
            return baseline_version(source)
        with self.connect() as con:
            row = con.execute("""
                SELECT version, sha256, content, author, note, saved_at
                FROM writeup_versions JOIN writeup_bodies USING (source_id, sha256)
                WHERE source_id = %s AND version = %s
            """, (source["id"], version)).fetchone()
        if row is None:
            raise KeyError("Unknown writeup version")
        return self._checked(row)

    @staticmethod
    def _checked(row: dict) -> dict:
        if sha256(row["content"].encode()).hexdigest() != row["sha256"]:
            raise WriteupStorageError("Stored writeup failed its SHA-256 integrity check")
        return row

    def append(self, source: dict, content: str, metadata: WriteupMetadata) -> dict:
        source_id = source["id"]
        digest = sha256(content.encode()).hexdigest()
        with self.connect() as con:
            con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"{self.schema}:{source_id}",))
            head = con.execute("""
                SELECT version, sha256 FROM writeup_versions
                WHERE source_id = %s ORDER BY version DESC LIMIT 1
            """, (source_id,)).fetchone() or baseline_version(source)
            if digest == head["sha256"]:
                raise ValueError("Writeup matches the current version")
            con.execute("""
                INSERT INTO writeup_bodies (source_id, sha256, content) VALUES (%s, %s, %s)
                ON CONFLICT (source_id, sha256) DO NOTHING
            """, (source_id, digest, content))
            row = con.execute("""
                INSERT INTO writeup_versions (source_id, version, sha256, author, note)
                VALUES (%s, %s, %s, %s, %s) RETURNING version, sha256, author, note, saved_at
            """, (source_id, head["version"] + 1, digest, metadata.author, metadata.note)).fetchone()
        return {**row, "content": content}
