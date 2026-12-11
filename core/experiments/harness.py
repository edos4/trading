"""Persistent, folder-local working copies for the DeepSeek Harness."""
from __future__ import annotations

import errno
import hashlib
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

from core.experiments.contracts import EDITABLE_FILES, ExperimentRevision, RevisionBundle
from core.experiments.service import ExperimentService
from core.experiments.writeups import MAX_CONTENT
from core.independent_experiments.registry import PROGRAMS


def _worktree(service: ExperimentService, source_id: str) -> Path:
    root = service.store.root.resolve() / "harness"
    return root / source_id / source_id


def open_harness_workspace(service: ExperimentService, source_id: str) -> Path:
    workspace = service.open_workspace(source_id)
    worktree = _worktree(service, workspace.source_id)
    location = worktree.parent
    if not location.exists():
        revision = service.store.revision(source_id, workspace.draft_id)
        source = service.pinned_source(revision)
        root = location.parent
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as temporary:
            seed = Path(temporary) / "seed"
            files = seed / source_id
            files.mkdir(mode=0o700, parents=True)
            for name, content in revision.bundle.files.items():
                (files / name).write_bytes(content)
            for name in ("writeup", "plan"):
                (files / f"{name}.md").write_text(source[name], encoding="utf-8")
            (files / "AGENTS.md").write_text(
                f"# Experiment {source_id}\n\n"
                "Keep changes inside this workspace and specific to this experiment. "
                "Keep writeup.md and plan.md current as strategy behavior changes. Distinguish "
                "published source evidence, implementation choices and unresolved questions. "
                "Record code-level assumptions and validation in notes.md. "
                "For the web app's Backtest strategy action, maintain exactly one of strategy.py "
                "or rules.json alongside notes.md. Preserve the existing strategy contract. "
                "For requests about a standalone custom evaluator, edit this experiment's source "
                "under native/ when present. The Backtest strategy action runs the daily strategy "
                "contract. Native evaluator changes in this workspace are for review.\n",
                encoding="utf-8",
            )
            if program := PROGRAMS.get(source_id):
                native_source = Path(program.__code__.co_filename)
                native = files / "native"
                native.mkdir()
                for original in (native_source, *sorted(native_source.parent.glob(f"exp_{source['number']:03d}_*.pine"))):
                    (native / original.name).write_bytes(original.read_bytes())
            (seed / "revision").write_text(revision.revision_id, encoding="ascii")
            try:
                seed.rename(location)
            except OSError as exc:
                if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                    raise
    if not worktree.is_dir() or worktree.resolve() != worktree:
        raise ValueError("Experiment harness workspace is not a local directory")
    return worktree


def _read_files(worktree: Path, names: set[str] | frozenset[str], max_size: int) -> dict[str, bytes]:
    # Never follow an agent-created symlink or block on a non-regular file.
    contents = {}
    directory = os.open(worktree, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in sorted(names):
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            except FileNotFoundError:
                continue
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise ValueError(f"{name} must be a regular workspace file") from exc
                raise
            with os.fdopen(fd, "rb") as file:
                entry = os.fstat(file.fileno())
                if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1:
                    raise ValueError(f"{name} must be a regular workspace file")
                content = file.read(max_size + 1)
                if len(content) > max_size:
                    raise ValueError(f"{name} is too large")
                contents[name] = content
    finally:
        os.close(directory)
    return contents


def harness_documents(service: ExperimentService, source_id: str) -> dict:
    """Read workspace document edits without changing published source or run pins."""
    worktree = _worktree(service, source_id)
    if not worktree.parent.exists():
        return {}
    if not worktree.is_dir() or worktree.resolve() != worktree:
        raise ValueError("Experiment harness workspace is not a local directory")
    parent = (worktree.parent / "revision").read_text(encoding="ascii")
    pins = service.store.revision(source_id, parent).pins
    contents = _read_files(worktree, {"writeup.md", "plan.md"}, 4 * MAX_CONTENT)
    documents = {}
    for name, raw in contents.items():
        key = name.removesuffix(".md")
        digest = hashlib.sha256(raw).hexdigest()
        if digest == getattr(pins, key + "_sha256"):
            continue
        content = raw.decode("utf-8")
        if len(content) > MAX_CONTENT:
            raise ValueError(f"{name} is too large")
        documents[key] = {"content": content, "sha256": digest}
    return documents


def snapshot_harness_strategy(service: ExperimentService, source_id: str) -> ExperimentRevision:
    worktree = open_harness_workspace(service, source_id)
    contents = _read_files(worktree, EDITABLE_FILES, 128 * 1024)
    bundle = RevisionBundle.from_files(contents)
    if bundle.format == "notes-only":
        raise ValueError("Add a runnable strategy.py or rules.json to backtest this workspace")
    parent = (worktree.parent / "revision").read_text(encoding="ascii")
    return service.store.snapshot_harness_strategy(source_id, parent, bundle)
