"""Source-scoped coding jobs and fenced publication of strategy candidates."""
from __future__ import annotations

import threading
import time
import uuid
from typing import TYPE_CHECKING

from core.experiments.coding_context import RunReference, freeze_context
from core.experiments.coding_usage import CodingUsage
from core.experiments.contracts import ExpectedParent, ExperimentRevision, RevisionMessageInput
from core.experiments.store import Conflict
from core.experiments.strategy_validation import revision_scope, validate_strategy, validation_tape
from core.pattern_edit_worker import Cancelled
from utils.logger import log

if TYPE_CHECKING:
    from core.experiments.service import ExperimentService


LEASE = 90.0
ACTIVE = {"queued", "running"}
RETRYABLE = {"failed", "interrupted", "cancelled"}


class CodingJobs:
    def __init__(self, service: ExperimentService):
        self.service = service
        self.store = service.store

    @staticmethod
    def _recover(con) -> None:
        con.execute("""UPDATE experiment_coding_jobs SET state='interrupted', updated=?,
            error='The worker lease expired. Usage may be unknown. Retry explicitly.'
            WHERE state IN ('queued','running') AND lease_until<?""", (time.time(), time.time()))

    @staticmethod
    def _row(con, source_id: str, job_id: str):
        row = con.execute("SELECT * FROM experiment_coding_jobs WHERE source_id=? AND id=?", (source_id, job_id)).fetchone()
        if row is None:
            raise KeyError("Coding job not found for this folder")
        return row

    @staticmethod
    def _public(row) -> dict:
        return {key: row[key] for key in row.keys() if key not in {"lease_until", "input_id"}}

    @staticmethod
    def _session(con, job_id: str) -> str | None:
        row = con.execute("SELECT session_id FROM experiment_adjustment_session_jobs WHERE job_id=?", (job_id,)).fetchone()
        return row["session_id"] if row else None

    def _check_session(self, con, job_id: str, session_id: str | None) -> None:
        if self._session(con, job_id) != session_id:
            raise KeyError("Coding job not found in this adjustment session")

    def listing(self, source_id: str, session_id: str | None = None) -> list[dict]:
        self.store.workspace(source_id, session_id)
        with self.store.connect() as con:
            self._recover(con)
            rows = con.execute("""SELECT j.* FROM experiment_coding_jobs j
                LEFT JOIN experiment_adjustment_session_jobs s ON s.job_id=j.id
                WHERE j.source_id=? AND s.session_id IS ?
                ORDER BY j.state IN ('queued','running') DESC, j.created DESC LIMIT 30""",
                (source_id, session_id))
            return [self._public(row) for row in rows]

    def get(self, source_id: str, job_id: str) -> dict:
        with self.store.connect() as con:
            self._recover(con)
            return self._public(self._row(con, source_id, job_id))

    def _queue(self, source_id: str, input_id: str, *, background: bool, session_id: str | None = None) -> dict:
        job_id = uuid.uuid4().hex
        now = time.time()
        with self.store.connect() as con:
            con.execute("""INSERT INTO experiment_coding_jobs
                (id,source_id,input_id,state,attempt,lease_until,created,updated) VALUES(?,?,?,'queued',1,?,?,?)""",
                        (job_id, source_id, input_id, now + LEASE, now, now))
            if session_id:
                con.execute("INSERT INTO experiment_adjustment_session_jobs VALUES(?,?)", (job_id, session_id))
        self._launch(source_id, job_id, 1, background)
        return self.get(source_id, job_id)

    def submit(self, expected: ExpectedParent, instruction: str, *, fix: bool = False,
               run: RunReference | None = None, background: bool = True, session_id: str | None = None) -> dict:
        if session_id and self.store.workspace(expected.source_id, session_id).draft_id != expected.revision_id:
            raise Conflict("The selected experiment draft changed. Reload the workspace to continue.")
        input_id = freeze_context(self.service, expected, instruction, fix=fix, run=run, session_id=session_id)
        return self._queue(expected.source_id, input_id, background=background, session_id=session_id)

    def redo(self, source_id: str, job_id: str, *, background: bool = True, session_id: str | None = None) -> dict:
        with self.store.connect() as con:
            self._recover(con)
            self._check_session(con, job_id, session_id)
            original = self._row(con, source_id, job_id)
            if original["state"] in ACTIVE:
                raise Conflict("Wait for this coding job to finish before redoing it")
        return self._queue(source_id, original["input_id"], background=background, session_id=session_id)

    def retry(self, source_id: str, job_id: str, *, background: bool = True, session_id: str | None = None) -> dict:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            self._check_session(con, job_id, session_id)
            job = self._row(con, source_id, job_id)
            if job["state"] not in RETRYABLE:
                raise Conflict("This coding job cannot be retried in its current state")
            attempt = job["attempt"] + 1
            now = time.time()
            con.execute("""UPDATE experiment_coding_jobs SET state='queued', attempt=?, updated=?,
                lease_until=?, error=NULL WHERE id=?""", (attempt, now, now + LEASE, job_id))
        self._launch(source_id, job_id, attempt, background)
        return self.get(source_id, job_id)

    def cancel(self, source_id: str, job_id: str, *, session_id: str | None = None) -> dict:
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con)
            self._check_session(con, job_id, session_id)
            self._row(con, source_id, job_id)
            con.execute("""UPDATE experiment_coding_jobs SET state='cancelled', updated=?,
                error='Cancelled by user.' WHERE id=? AND state IN ('queued','running')""", (time.time(), job_id))
            return self._public(self._row(con, source_id, job_id))

    def _launch(self, source_id: str, job_id: str, attempt: int, background: bool) -> None:
        args = (source_id, job_id, attempt)
        if background:
            threading.Thread(target=self.execute, args=args, name=f"coding-{job_id[:8]}", daemon=True).start()
        else:
            self.execute(*args)

    def _heartbeat(self, job_id: str, attempt: int, *, claim: bool = False) -> bool:
        previous = "queued" if claim else "running"
        now = time.time()
        with self.store.connect() as con:
            result = con.execute("""UPDATE experiment_coding_jobs SET state='running', updated=?, lease_until=?
                WHERE id=? AND state=? AND attempt=? AND lease_until>=?""",
                                 (now, now + LEASE, job_id, previous, attempt, now))
            return result.rowcount == 1

    def _finish(self, job_id: str, attempt: int, *, error: str | None = None,
                candidate: ExperimentRevision | None = None, report: dict | None = None,
                messages: tuple[RevisionMessageInput, ...] = ()) -> None:
        now = time.time()
        with self.store.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            job = con.execute("""SELECT state FROM experiment_coding_jobs WHERE id=? AND attempt=?
                AND state='running' AND lease_until>=?""", (job_id, attempt, now)).fetchone()
            if job is None:
                return
            selected = False
            if candidate is not None:
                expected = ExpectedParent(source_id=candidate.source_id, revision_id=candidate.parent_id)
                _, selected = self.store._publish_candidate(con, expected, candidate.bundle, model=candidate.model,
                                                            messages=messages, revision_id=candidate.revision_id,
                                                            session_id=self._session(con, job_id))
                self.store._save_strategy_validation(con, report)
            con.execute("""UPDATE experiment_coding_jobs SET state=?, updated=?, candidate_id=?, selected=?, error=?
                WHERE id=?""", ("completed" if candidate else "failed", now,
                                 candidate.revision_id if candidate else None, int(selected), error, job_id))

    def _validate(self, candidate: ExperimentRevision, questions: tuple[str, ...], cancelled: threading.Event) -> dict:
        current = self.service.pinned_source(candidate)
        policy, sides, blocker = revision_scope(current, candidate)
        if questions:
            blocker = blocker or "Resolve the strategy's open questions before backtesting."
        return validate_strategy(candidate, validation_tape(), allowed_sides=sides,
                                 blocker=blocker, policy=policy, cancel=cancelled).model_dump()

    def execute(self, source_id: str, job_id: str, attempt: int) -> None:
        if not self._heartbeat(job_id, attempt, claim=True):
            return
        stopped, cancelled = threading.Event(), threading.Event()

        def beat() -> None:
            while not stopped.wait(10):
                if not self._heartbeat(job_id, attempt):
                    cancelled.set()
                    return

        heartbeat = threading.Thread(target=beat, daemon=True, name=f"coding-lease-{job_id[:8]}")
        heartbeat.start()
        try:
            with self.store.connect() as con:
                input_id = self._row(con, source_id, job_id)["input_id"]
            context = self.store.coding_input(source_id, input_id)
            result = CodingUsage(self.store).generate(source_id, input_id, event_id=f"{job_id}:{attempt}")
            if result.bundle is None:
                self._finish(job_id, attempt, error=result.message)
                return
            if not self._heartbeat(job_id, attempt):
                return
            parent_id = context["expected"]["revision_id"]
            parent = self.store.revision(source_id, parent_id)
            candidate = ExperimentRevision(source_id=source_id, revision_id=uuid.uuid4().hex,
                                           parent_id=parent_id, bundle=result.bundle, pins=parent.pins,
                                           created_at=time.time(), model=result.model)
            change = result.change
            explanation = [change.explanation, *[f"Assumption — {item}" for item in change.assumptions],
                           *[f"Open question — {item}" for item in change.unresolved_questions]]
            report = self._validate(candidate, tuple(change.unresolved_questions), cancelled)
            messages = (RevisionMessageInput(role="user", content=context["instruction"]),
                        RevisionMessageInput(role="assistant", content="\n\n".join(explanation)))
            self._finish(job_id, attempt, candidate=candidate, report=report, messages=messages)
        except Cancelled:
            pass
        except Exception as exc:
            log.warning("Experiments | coding job stopped: {}", type(exc).__name__)
            error = str(exc) if type(exc) is ValueError else "Coding failed. Saved drafts are available for explicit retry."
            self._finish(job_id, attempt, error=error[:500])
        finally:
            stopped.set()
            heartbeat.join(timeout=1)
