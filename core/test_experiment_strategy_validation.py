"""Candidate contract, causality checks and failure handling at the worker boundary."""
from __future__ import annotations

import json

import pytest

from core.experiments.contracts import ExperimentRevision, RevisionBundle, SourcePins
from core.experiments.python_evaluator import evaluate
from core.experiments.strategy_validation import PYTHON_VERSION, python_variants, validate_strategy
from core.pattern_edit_worker import Cancelled, SandboxUnavailable
from core.test_experiment_imports import specification
from core.test_experiments import bars


SOURCE = b"""import math

def strategy(bars):
    entries = [int(bar['close'] > 100) for bar in bars]
    return [{'name': 'long', 'warmup': 1, 'entry': entries, 'exit': [False] * len(bars),
             'evidence': [{'reading': math.floor(bar['close'])} for bar in bars]}]
"""


def revision(**files: bytes) -> ExperimentRevision:
    return ExperimentRevision(source_id="406-fixture", revision_id="a" * 32, parent_id=None,
                              bundle=RevisionBundle.from_files({"notes.md": b"Fixture", **files}),
                              pins=SourcePins(writeup_sha256="b" * 64, plan_sha256="c" * 64),
                              created_at=1)


class RunnerDouble:
    def __init__(self, alter=None, error=None):
        self.alter = alter
        self.error = error
        self.lengths = []

    def run(self, files, request, cancel=None, *, evaluator):
        assert evaluator == "experiment"
        assert set(files) == {"strategy.py", "core/experiments/python_evaluator.py"}
        assert files["strategy.py"] == SOURCE
        rows = request["bars"]
        assert all(set(row) == {"date", "open", "high", "low", "close", "volume"} for row in rows)
        self.lengths.append(len(rows))
        if self.error:
            raise self.error
        value = {"name": "long", "warmup": 1, "entry": [int(row["close"] > 100) for row in rows],
                 "exit": [False] * len(rows), "evidence": [{"reading": row["close"]} for row in rows]}
        return self.alter(value, rows) if self.alter else [value]


def test_checked_signals_and_validation_report_bind_the_exact_bundle():
    candidate = revision(**{"strategy.py": SOURCE})
    runner = RunnerDouble()
    tape = bars(20)
    result = validate_strategy(candidate, tape, split=12, runner=runner)
    assert result.status == "ready"
    assert result.bundle_hash == candidate.bundle_hash
    assert result.revision_id == candidate.revision_id
    assert result.contract_version == PYTHON_VERSION
    assert runner.lengths == [12, 20, 20]
    variant, = python_variants(SOURCE, tape, runner=runner)
    assert variant.name == "long" and variant.warmup == 1 and variant.entry.any()
    assert not variant.exit.any() and variant.policy == {}
    assert variant.evidence(1) == {"reading": tape[1]["close"]}


def test_worker_harness_runs_a_handwritten_fixture(tmp_path):
    (tmp_path / "strategy.py").write_bytes(SOURCE)
    (tmp_path / "request.json").write_text(json.dumps({"bars": [{"close": 100}, {"close": 101.8}]}))
    assert evaluate(tmp_path) == [{"name": "long", "warmup": 1, "entry": [0, 1],
                                  "exit": [False, False], "evidence": [{"reading": 100}, {"reading": 101}]}]


@pytest.mark.parametrize(("alter", "diagnostic"), [
    (lambda v, rows: {"variants": [v]}, "return between"),
    (lambda v, rows: [v, v], "unique"),
    (lambda v, rows: [{**v, "entry": [True] * len(rows)}], "entry"),
    (lambda v, rows: [{**v, "exit": [0] * len(rows)}], "exit"),
    (lambda v, rows: [{**v, "warmup": 10000}], "warmup"),
    (lambda v, rows: [{**v, "entry": [-1] * len(rows)}], "approved execution scope"),
    (lambda v, rows: [{**v, "evidence": [{"reading": float("inf")}] * len(rows)}], "evidence"),
    (lambda v, rows: [{**v, "entry": [1]}], "daily bar count"),
    (lambda v, rows: [{**v, "entry": [len(rows) % 2] * len(rows)}], "Future bars"),
    (lambda v, rows: [{**v, "evidence": [{"leak": rows[-1]["close"]}] * len(rows)}], "Future bars"),
])
def test_rejects_invalid_signals_and_future_dependent_prefixes(alter, diagnostic):
    result = validate_strategy(revision(**{"strategy.py": SOURCE}), bars(20), split=13,
                               runner=RunnerDouble(alter=alter), allowed_sides=frozenset({1}))
    assert result.status == "invalid" and diagnostic in result.diagnostic


def test_missing_isolation_allows_rules_and_notes_but_prevents_python():
    runner = RunnerDouble(error=SandboxUnavailable("No isolation available"))
    result = validate_strategy(revision(**{"strategy.py": SOURCE}), bars(20), runner=runner)
    assert result.status == "unavailable" and result.diagnostic == "No isolation available"
    assert validate_strategy(revision(), [], runner=runner).status == "ineligible"
    spec = specification()
    assert validate_strategy(revision(**{"rules.json": json.dumps(spec).encode()}), [], runner=runner).status == "ready"
    spec["features"][0]["lag"] = -1
    assert validate_strategy(revision(**{"rules.json": json.dumps(spec).encode()}), [], runner=runner).status == "invalid"
    assert len(runner.lengths) == 1


def test_invalid_syntax_and_imports_fail_before_worker_and_cancellation_propagates():
    runner = RunnerDouble(error=Cancelled("Job cancelled"))
    for source in (b"def strategy(bars)\n    return []", b"import pathlib\n" + SOURCE):
        assert validate_strategy(revision(**{"strategy.py": source}), bars(20), runner=runner).status == "invalid"
    assert not runner.lengths
    with pytest.raises(Cancelled):
        validate_strategy(revision(**{"strategy.py": SOURCE}), bars(20), runner=runner)
