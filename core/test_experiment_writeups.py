"""PostgreSQL writeup storage and historical revision regression coverage."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from uuid import uuid4

import pytest
from psycopg import sql

from core.experiments.catalog import sources
from core.experiments.coding_context import freeze_context
from core.experiments.contracts import ExpectedParent
from core.experiments.service import ExperimentService
from core.experiments.store import ExperimentStore
from core.experiments.strategy_validation import revision_scope
from core.experiments.writeups import WriteupMetadata, WriteupStore, document_diff


@pytest.fixture
def writeup_postgres():
    dsn = os.getenv("EXPERIMENT_WRITEUPS_TEST_DSN")
    if not dsn:
        pytest.skip("Set EXPERIMENT_WRITEUPS_TEST_DSN to run PostgreSQL writeup integration tests")
    store = WriteupStore(dsn, schema=f"experiment_writeups_test_{uuid4().hex[:16]}")
    assert store.migrate() == [1]
    try:
        yield store
    finally:
        with store.connect() as con:
            con.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(store.schema)))


def test_unified_writeup_diff():
    assert document_diff("keep\nremove\nlast", "keep\nadd\nlast\n", "a/writeup.md", "b/writeup.md") == (
        "--- a/writeup.md\n+++ b/writeup.md\n@@ -1,3 +1,3 @@\n keep\n-remove\n-last\n"
        "\\ No newline at end of file\n+add\n+last\n"
    )
    assert document_diff("x\n", "x\n", "a/writeup.md", "b/writeup.md") == ""


def test_writeup_history_pins_and_reviews(tmp_path, writeup_postgres):
    service = ExperimentService(ExperimentStore(tmp_path), writeups=writeup_postgres)
    source_id = next(entry["id"] for entry in service.catalog() if entry["number"] == 406)
    baseline = service.source(source_id)
    workspace = service.open_workspace(source_id)
    revision = service.store.revision(source_id, workspace.baseline_id)
    assert revision.pins.writeup_version_id is None
    metadata = WriteupMetadata(author="Editor", note="Clarified setup")

    v2 = service.save_writeup(source_id, metadata, content="First edit\nLast line")
    assert service.source(source_id)["writeup"] == v2["content"]
    assert service.source(source_id)["availability"] == "blocked"
    assert next(entry for entry in service.catalog() if entry["id"] == source_id)["availability"] == "blocked"
    pinned = service.pinned_source(revision)
    assert pinned["writeup"] == baseline["writeup"]
    assert revision_scope(pinned, revision)[2] is None
    expected = ExpectedParent(source_id=source_id, revision_id=revision.revision_id)
    input_id = freeze_context(service, expected, "Review the setup")
    context = service.store.coding_input(source_id, input_id)
    assert baseline["writeup_sha256"] in context["input"]

    fresh = ExperimentService(ExperimentStore(tmp_path / "fresh"), writeups=writeup_postgres)
    workspace = fresh.open_workspace(source_id)
    edited_revision = fresh.store.revision(source_id, workspace.baseline_id)
    assert edited_revision.pins.writeup_version_id == 2
    v3 = service.save_writeup(source_id, metadata, restore=1)
    assert v3["version"] == 3
    assert fresh.pinned_source(edited_revision)["writeup"] == v2["content"]
    assert revision_scope(fresh.pinned_source(edited_revision), edited_revision)[2] is None
    assert service.source(source_id)["availability"] == "ready"
    assert service.save_writeup(source_id, metadata, restore=2)["version"] == 4
    assert [row["version"] for row in service.writeup_history(source_id)["versions"]] == [4, 3, 2, 1]
    with writeup_postgres.connect() as con:
        assert con.execute("SELECT count(*) AS count FROM writeup_bodies").fetchone()["count"] == 2
    assert writeup_postgres.migrate() == []


def test_concurrent_writeups_have_distinct_versions(writeup_postgres):
    source = sources()[0]
    metadata = WriteupMetadata(author="Editor")
    with ThreadPoolExecutor(max_workers=4) as pool:
        versions = list(pool.map(lambda index: writeup_postgres.append(source, f"Edit {index}", metadata),
                                 range(4)))
    assert sorted(version["version"] for version in versions) == [2, 3, 4, 5]
    assert writeup_postgres.current(source)["version"] == 5


def test_generated_rules_require_review_after_writeup_edit(tmp_path, writeup_postgres):
    from core.experiments.imports import SourceImportService
    from core.test_experiment_imports import Generator, URL, preparer

    service = ExperimentService(ExperimentStore(tmp_path), writeups=writeup_postgres)
    imports = SourceImportService(service.store, generator=Generator(), preparer=preparer)
    source_id = imports.submit(URL, background=False)["source_id"]
    workspace = service.open_workspace(source_id)
    revision = service.store.revision(source_id, workspace.baseline_id)
    before = service.source(source_id)
    assert before["availability"] == "ready"
    service.save_writeup(source_id, WriteupMetadata(author="Editor"), content="Updated generated prose")
    current = service.source(source_id)
    assert current["availability"] == "blocked"
    assert "re-review the generated rules" in current["blocker"]
    assert imports.artifact(source_id, "writeup.md").read_text() == before["writeup"]
    assert revision_scope(service.pinned_source(revision), revision)[2] is None
