"""Preview and commit an exact saved experiment revision to its own Git paths."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import stat
import subprocess
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import TypeAdapter

from core.experiments.contracts import EDITABLE_FILES, SourceId
from core.experiments.revision_replay import format_contract
from core.experiments.service import ExperimentService
from core.experiments.store import Conflict
from core.pattern_edit_store import atomic_write, fsync_dir


ROOT = Path(__file__).resolve().parents[2]
EXPORT_FILES = EDITABLE_FILES | {"manifest.json"}
_source_id = TypeAdapter(SourceId)


class GitUnavailable(ValueError):
    """An operator can correct the local checkout or Git identity."""


@dataclass(frozen=True)
class Checkout:
    git_dir: Path
    branch: str
    head: str


def _diff(path: str, old: bytes | None, new: bytes | None) -> str:
    before = old.decode().splitlines(keepends=True) if old is not None else []
    after = new.decode().splitlines(keepends=True) if new is not None else []
    if not before and not after:
        return f"{'Add' if new is not None else 'Remove'} empty file {path}\n"
    lines = unified_diff(before, after, fromfile=f"a/{path}" if old is not None else "/dev/null",
                         tofile=f"b/{path}" if new is not None else "/dev/null")
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)


class GitExporter:
    def __init__(self, service: ExperimentService, root: Path | None = None, *, session_id: str | None = None):
        self.service = service
        self.store = service.store
        self.session_id = session_id
        self.root = (root or ROOT).resolve()

    def _git(self, *args: str, data: bytes | None = None, index: Path | None = None,
             accepted: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        if index is not None:
            env["GIT_INDEX_FILE"] = str(index)
        try:
            result = subprocess.run(["git", "-C", str(self.root), "-c", "core.hooksPath=/dev/null", "-c",
                                     "core.fsmonitor=false", *args], input=data, capture_output=True, env=env, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitUnavailable("Git is missing or unresponsive in the server checkout") from exc
        if result.returncode not in accepted:
            raise GitUnavailable(f"Git {args[0]} failed. Confirm checkout permissions and inspect Git state before retrying.")
        return result

    def _checkout(self) -> Checkout:
        top = self._git("rev-parse", "--show-toplevel", accepted=(0, 128))
        if top.returncode or Path(os.fsdecode(top.stdout.rstrip(b"\n"))).resolve() != self.root:
            raise GitUnavailable("This server is missing a Git checkout at its application root")
        location = self._git("rev-parse", "--absolute-git-dir").stdout.rstrip(b"\n")
        git_dir = Path(os.fsdecode(location))
        common = self._git("rev-parse", "--path-format=absolute", "--git-common-dir").stdout.rstrip(b"\n")
        if not all(os.access(path, os.W_OK, effective_ids=True) for path in (self.root, git_dir, Path(os.fsdecode(common)))):
            raise GitUnavailable("The web process needs a writable checkout and Git directory")
        branch = self._git("symbolic-ref", "--quiet", "HEAD", accepted=(0, 1)).stdout.decode().strip()
        if not branch.startswith("refs/heads/"):
            raise GitUnavailable("Select a local branch before committing a saved revision")
        head = self._git("rev-parse", "--verify", "HEAD").stdout.decode().strip()
        for name in ("user.name", "user.email"):
            ident = self._git("config", "--get", name, accepted=(0, 1))
            if not ident.stdout.strip():
                raise GitUnavailable("Configure Git user.name and user.email for the web process")
        if any((git_dir / name).exists() for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
                                                        "rebase-apply", "rebase-merge", "sequencer", "BISECT_LOG")):
            raise GitUnavailable("Finish the in-progress Git operation before exporting a revision")
        return Checkout(git_dir, branch, head)

    def capability(self) -> dict:
        try:
            checkout = self._checkout()
            return {"available": True, "branch": checkout.branch.removeprefix("refs/heads/"), "message": None}
        except GitUnavailable as exc:
            return {"available": False, "branch": None, "message": str(exc)}

    def _paths(self, source_id: str) -> dict[str, Path]:
        directory = self.root / "experiment_strategies" / _source_id.validate_python(source_id)
        for parent in (directory.parent, directory):
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                raise Conflict("The export directory conflicts with an existing path")
            if parent.exists() and not os.access(parent, os.W_OK, effective_ids=True):
                raise GitUnavailable("The web process needs write access to the strategy export directory")
        return {name: directory / name for name in sorted(EXPORT_FILES)}

    def _tree(self, ref: str, paths: dict[str, Path]) -> dict[str, tuple[str, bytes]]:
        keys = {str(path.relative_to(self.root)): name for name, path in paths.items()}
        entries = self._git("ls-tree", "-l", "-z", ref, "--", *keys).stdout.split(b"\0")
        output = {}
        for entry in (item for item in entries if item):
            descriptor, name = entry.decode().split("\t", 1)
            mode, kind, oid, size = descriptor.split()
            if mode != "100644" or kind != "blob" or name not in keys or int(size) > 256 * 1024:
                raise Conflict("An export path is not a plain Git file")
            output[keys[name]] = (oid, self._git("cat-file", "blob", oid).stdout)
        return output

    def _worktree(self, paths: dict[str, Path]) -> dict[str, bytes | None]:
        content = {}
        for name, path in paths.items():
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                content[name] = None
                continue
            if not stat.S_ISREG(mode) or mode & 0o111:
                raise Conflict("An export path conflicts with a non-regular or executable file")
            with path.open("rb") as stream:
                content[name] = stream.read(256 * 1024 + 1)
        return content

    @staticmethod
    def _bytes(tree: dict, name: str) -> bytes | None:
        return tree[name][1] if name in tree else None

    def _clean(self, checkout: Checkout, paths: dict, old: dict) -> None:
        if self._git("diff", "--cached", "--quiet", checkout.head, "--", accepted=(0, 1)).returncode:
            raise Conflict("The Git index has staged changes. Resolve them before exporting this revision.")
        worktree = self._worktree(paths)
        if any(worktree[name] != self._bytes(old, name) for name in paths):
            raise Conflict("The export path has conflicting local edits")

    def _eligible(self, source_id: str, revision_id: str, run_id: str | None = None) -> tuple[dict[str, bytes], dict]:
        workspace = self.store.workspace(source_id, self.session_id)
        if workspace.baseline_id != revision_id:
            raise Conflict("Commit requires the selected saved baseline revision")
        revision = self.store.revision(source_id, revision_id)
        report = self.store.strategy_validation(source_id, revision_id)
        if (not report or report["status"] != "ready" or report["bundle_hash"] != revision.bundle_hash
                or report.get("contract_version") != format_contract(revision.bundle.format) or not report.get("execution_policy")):
            raise ValueError("The exact saved revision must pass executable validation before committing")
        runs = self.store.completed_revision_runs(source_id, revision_id)
        run_id = run_id or (runs[0] if runs else None)
        if run_id not in runs:
            raise ValueError("Complete an uncancelled backtest of this exact revision before committing")
        run = self.service.detail(run_id, source_id)
        frozen = run["source"].get("revision") or {}
        if (frozen.get("revision_id") != revision_id or frozen.get("bundle_hash") != revision.bundle_hash
                or frozen.get("contract_version") != report["contract_version"]
                or frozen.get("policy_id") != report["execution_policy"]):
            raise ValueError("The completed run does not match this revision, bundle and reviewed policy")
        backtest = {"batch_id": run_id, "dataset_sha256": run["provenance"].get("dataset_sha256"),
                    "engine_sha256": run["provenance"].get("engine_sha256"),
                    "coverage": run["run"]["summary"].get("coverage"),
                    "closed_trades": run["run"]["summary"].get("trade_count")}
        manifest = {"source_id": source_id, "revision_id": revision_id, "parent_id": revision.parent_id,
                    "bundle_hash": revision.bundle_hash, "format": revision.bundle.format,
                    "writeup_sha256": revision.pins.writeup_sha256, "plan_sha256": revision.pins.plan_sha256,
                    "family_id": revision.pins.family_id, "policy_id": frozen["policy_id"],
                    "validation": {key: report[key] for key in ("revision_id", "bundle_hash", "contract_version", "status")},
                    "backtest": backtest}
        files = {**revision.bundle.files, "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()}
        from config import settings
        secret = settings.openai_api_key.strip().encode()
        if secret and any(secret in data for data in files.values()):
            raise ValueError("Remove the OpenAI credential from this revision before exporting it")
        return files, backtest

    def _preview(self, checkout: Checkout, source_id: str, revision_id: str, run_id: str | None = None) -> tuple[dict, dict, dict]:
        files, backtest = self._eligible(source_id, revision_id, run_id)
        paths = self._paths(source_id)
        old = self._tree(checkout.head, paths)
        self._clean(checkout, paths, old)
        changes = {name: _diff(str(path.relative_to(self.root)), self._bytes(old, name), files.get(name))
                   for name, path in paths.items() if self._bytes(old, name) != files.get(name)}
        if not changes:
            raise Conflict("There are no export changes against the current branch")
        identity = {"source_id": source_id, "revision_id": revision_id, "ref": checkout.branch,
                    "head": checkout.head, "backtest": backtest,
                    "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
        token = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        preview = {**identity, "state": "ready", "branch": checkout.branch.removeprefix("refs/heads/"),
                   "preview_token": token, "diff": changes,
                   "message": f"experiment-adjustments: export {source_id} revision {revision_id[:8]}"}
        return preview, files, old

    def preview(self, source_id: str, revision_id: str) -> dict:
        self.store.revision(source_id, revision_id)
        if record := self.store.revision_commit(source_id, revision_id):
            return {**record["preview"], "state": "committed" if record.get("sha") else "recovery", "sha": record.get("sha")}
        return self._preview(self._checkout(), source_id, revision_id)[0]

    def _update_index(self, paths: dict[str, Path], old: dict, new: dict, oid_length: int, *, index: Path | None = None) -> None:
        changes = []
        for name, path in paths.items():
            if old.get(name) == new.get(name):
                continue
            mode, oid = ("100644", new[name][0]) if name in new else ("0", "0" * oid_length)
            changes.append(f"{mode} {oid}\t{path.relative_to(self.root)}\0".encode())
        if changes:
            self._git("update-index", "-z", "--index-info", data=b"".join(changes), index=index)

    def _prepared_commit(self, checkout: Checkout, paths: dict, old: dict, files: dict, message: str) -> str:
        new = {name: (self._git("hash-object", "-w", "--stdin", data=data).stdout.decode().strip(), data)
               for name, data in files.items()}
        with TemporaryDirectory(prefix="experiment-export-") as directory:
            index = Path(directory) / "index"
            self._git("read-tree", checkout.head, index=index)
            self._update_index(paths, old, new, len(checkout.head), index=index)
            tree = self._git("write-tree", index=index).stdout.decode().strip()
        return self._git("commit-tree", tree, "--no-gpg-sign", "-p", checkout.head, "-F", "-",
                         data=message.encode()).stdout.decode().strip()

    def _materialize(self, checkout: Checkout, paths: dict, old: dict, new: dict) -> None:
        entries = self._git("ls-files", "--stage", "-z", "--", *(str(path.relative_to(self.root)) for path in paths.values())).stdout
        by_path = {}
        for entry in (value for value in entries.decode().split("\0") if value):
            fields, name = entry.split("\t", 1)
            mode, oid, stage = fields.split()
            if stage != "0" or mode != "100644":
                raise Conflict("The export paths have conflicting Git index entries")
            by_path[name] = oid
        now = self._worktree(paths)
        for name, path in paths.items():
            old_oid = old[name][0] if name in old else None
            new_oid = new[name][0] if name in new else None
            if (by_path.get(str(path.relative_to(self.root))) not in {old_oid, new_oid}
                    or now[name] not in {self._bytes(old, name), self._bytes(new, name)}):
                raise Conflict("The commit exists, but conflicting export edits must be resolved before syncing the checkout")
        for name, path in paths.items():
            desired = self._bytes(new, name)
            if now[name] == desired:
                continue
            if desired is None:
                path.unlink()
                fsync_dir(path.parent)
            else:
                atomic_write(path, desired)
        self._update_index(paths, old, new, len(checkout.head))

    def _resume(self, source_id: str, revision_id: str, record: dict, checkout: Checkout) -> dict:
        preview, pending = record["preview"], record["pending_sha"]
        paths = self._paths(source_id)
        old = self._tree(preview["head"], paths)
        new = self._tree(pending, paths)
        parent = self._git("rev-parse", f"{pending}^").stdout.decode().strip()
        if parent != preview["head"] or {name: hashlib.sha256(blob).hexdigest() for name, (_, blob) in new.items()} != preview["files"]:
            raise Conflict("The prepared Git commit no longer matches its reviewed export")
        if checkout.branch == preview["ref"] and checkout.head == preview["head"]:
            self._eligible(source_id, revision_id, preview["backtest"]["batch_id"])
            self._clean(checkout, paths, old)
            self._git("update-ref", "-m", "experiment adjustment", checkout.branch, pending, checkout.head)
            checkout = self._checkout()
        ancestor = self._git("merge-base", "--is-ancestor", pending, preview["ref"], accepted=(0, 1))
        if ancestor.returncode:
            raise Conflict("The branch changed before the export commit. Return to the previewed branch and inspect Git state.")
        if checkout.branch == preview["ref"] and checkout.head == pending:
            if checkout != self._checkout():
                raise Conflict("Git state changed while syncing the export. Inspect the checkout and retry.")
            self._materialize(checkout, paths, old, new)
        elif checkout.branch != preview["ref"]:
            raise Conflict("The commit exists. Open its previewed branch to finish syncing the checkout.")
        self.store.save_revision_commit(source_id, revision_id, {**record, "sha": pending})
        return {"state": "committed", "sha": pending, "branch": preview["branch"], "backtest": preview["backtest"]}

    def commit(self, source_id: str, revision_id: str, preview_token: str, run_id: str, message: str) -> dict:
        if not message.strip() or len(message) > 4000 or "\0" in message:
            raise ValueError("Enter a nonempty commit message of at most 4000 characters")
        from config import settings
        if settings.openai_api_key.strip() and settings.openai_api_key.strip() in message:
            raise ValueError("Remove the OpenAI credential from the commit message")
        if record := self.store.revision_commit(source_id, revision_id):
            if record.get("sha"):
                return {"state": "committed", "sha": record["sha"], "branch": record["preview"]["branch"],
                        "backtest": record["preview"]["backtest"]}
        checkout = self._checkout()
        lock_file = checkout.git_dir / "experiment-adjustments.lock"
        with os.fdopen(os.open(lock_file, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            checkout = self._checkout()
            record = self.store.revision_commit(source_id, revision_id)
            if record and record.get("sha"):
                return {"state": "committed", "sha": record["sha"], "branch": record["preview"]["branch"],
                        "backtest": record["preview"]["backtest"]}
            if record is None:
                preview, files, old = self._preview(checkout, source_id, revision_id, run_id)
                if preview_token != preview["preview_token"]:
                    raise Conflict("The saved revision or Git branch changed. Open a fresh commit preview.")
                pending = self._prepared_commit(checkout, self._paths(source_id), old, files, message)
                record = {"preview": preview, "pending_sha": pending}
                self.store.save_revision_commit(source_id, revision_id, record)
            elif preview_token != record["preview"]["preview_token"] or run_id != record["preview"]["backtest"]["batch_id"]:
                raise Conflict("Resume this commit using its original reviewed preview")
            else:
                self._eligible(source_id, revision_id, run_id)
            return self._resume(source_id, revision_id, record, self._checkout())
