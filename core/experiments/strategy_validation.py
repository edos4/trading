"""Validate candidate definitions and translate checked signals for trusted replay."""
from __future__ import annotations

import ast
import hashlib
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.experiments.adapters import EVENT_POLICY, FITNESS, MEASUREMENT_POLICY, PYRAMID_POLICY, SETUP_POLICY, TRADE_DNA_POLICY, Variant
from core.experiments.contracts import ExperimentRevision, RevisionId, Sha256, SourceId
from core.experiments.python_evaluator import ALLOWED_IMPORTS
from core.experiments.rules import RuleSpecification, VERSION as RULES_VERSION
from core.pattern_edit_store import EditError
from core.pattern_edit_worker import Cancelled, CandidateRunner, SandboxUnavailable


PYTHON_VERSION = "daily-python-v1"
FIXED_PYTHON_POLICY = "daily-python-fixed-v1"
RESEARCH_POLICY = "research-hold20-v3"
SPY_POLICY = "spy-breakout-v3"
EMA_POLICY = "ema-panels-v3"
DAILY_BAR_FIELDS = ("date", "open", "high", "low", "close", "volume")
MAX_WARMUP = 5000
MAX_VARIANTS = 8
MAX_EVIDENCE_FIELDS = 32
MAX_EVIDENCE_KEY = 80
MAX_EVIDENCE_TEXT = 512
PYTHON_CONTRACT = (
    f"{PYTHON_VERSION}\n"
    "Define strategy(bars) in strategy.py. bars is a list of daily bar dictionaries in ascending order. "
    f"Each has {', '.join(DAILY_BAR_FIELDS)}. date is an ISO session date. OHLCV values are finite numbers.\n"
    f"Permitted imports are {', '.join(sorted(ALLOWED_IMPORTS))}. "
    "Use only current and prior bars. Return ordinary JSON-compatible Python values.\n"
    f"Return a list of 1 to {MAX_VARIANTS} variants with unique, nonblank names up to 80 characters. "
    f"Each variant has name, warmup (integer from 0 to {MAX_WARMUP}), "
    "entry (signed integers -1, 0, +1), exit (booleans), and evidence (objects). "
    "Each output array has one item per input bar, including warmup bars. "
    f"Each evidence object can have at most {MAX_EVIDENCE_FIELDS} keys of up to {MAX_EVIDENCE_KEY} characters. "
    f"Values can be finite numbers, booleans, strings up to {MAX_EVIDENCE_TEXT} characters, or null for missing readings. "
    "The trusted engine owns sizing, fills, fees, and execution policy."
)
_EVALUATOR_FILE = "core/experiments/python_evaluator.py"
_SHORT_LONG = frozenset({-1, 1})

EvidenceKey = Annotated[str, Field(min_length=1, max_length=MAX_EVIDENCE_KEY)]
EvidenceValue = bool | int | float | Annotated[str, Field(max_length=MAX_EVIDENCE_TEXT)] | None
Evidence = Annotated[dict[EvidenceKey, EvidenceValue], Field(max_length=MAX_EVIDENCE_FIELDS)]


class _Signals(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    name: str = Field(min_length=1, max_length=80)
    warmup: int = Field(ge=0, le=MAX_WARMUP)
    entry: list[Annotated[int, Field(ge=-1, le=1)]]
    exit: list[bool]
    evidence: list[Evidence]


class StrategyValidation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: SourceId
    revision_id: RevisionId
    bundle_hash: Sha256
    contract_version: str | None
    status: Literal["ready", "ineligible", "invalid", "unavailable"]
    diagnostic: str | None = None
    execution_policy: str | None = None


def _check_python_source(source: bytes) -> None:
    try:
        tree = ast.parse(source)
        compile(tree, "strategy.py", "exec")
    except (SyntaxError, ValueError, RecursionError) as exc:
        detail = f" at line {exc.lineno}" if isinstance(exc, SyntaxError) and exc.lineno else ""
        raise ValueError(f"Invalid strategy.py syntax{detail}") from exc
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "strategy"]
    if len(functions) != 1:
        raise ValueError("Define one top-level strategy(bars) function")
    args = functions[0].args
    if ([arg.arg for arg in args.posonlyargs + args.args] != ["bars"] or args.vararg or args.kwarg
            or args.kwonlyargs or args.defaults or functions[0].decorator_list):
        raise ValueError("Use the entry point strategy(bars)")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.level or node.module not in ALLOWED_IMPORTS):
            raise ValueError(f"Import outside the strategy contract at line {node.lineno}")
        if isinstance(node, ast.Import) and any(alias.name not in ALLOWED_IMPORTS for alias in node.names):
            raise ValueError(f"Import outside the strategy contract at line {node.lineno}")


def parse_rules(source: bytes) -> RuleSpecification:
    """Check data-only revisions with the deployed compiler's full constraints."""
    return RuleSpecification.model_validate_json(source)


def _checked_signals(raw: object, bar_count: int, allowed_sides: frozenset[int], allow_exits: bool) -> list[_Signals]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_VARIANTS:
        raise ValueError(f"Strategy must return between 1 and {MAX_VARIANTS} variants")
    result = [_Signals.model_validate(value) for value in raw]
    names = {variant.name for variant in result}
    if len(names) != len(result) or any(not name.strip() or name != name.strip() for name in names):
        raise ValueError("Strategy variant names must be unique and trimmed")
    for variant in result:
        if any(len(series) != bar_count for series in (variant.entry, variant.exit, variant.evidence)):
            raise ValueError("Variant entries, exits and evidence must match the daily bar count")
        if set(variant.entry) - {0} - allowed_sides:
            raise ValueError("Variant entry side is outside the approved execution scope")
        if not allow_exits and any(variant.exit):
            raise ValueError("This policy owns exit decisions. Return false for every strategy exit.")
    return result


def _run_python(source: bytes, datasets: Sequence[list[dict]], runner: CandidateRunner,
                allowed_sides: frozenset[int], allow_exits: bool, cancel=None) -> list[list[_Signals]]:
    _check_python_source(source)
    files = {"strategy.py": source, _EVALUATOR_FILE: Path(__file__).with_name("python_evaluator.py").read_bytes()}
    replies = []
    for rows in datasets:
        request = {"bars": [{key: row[key] for key in DAILY_BAR_FIELDS} for row in rows]}
        raw = runner.run(files, request, cancel, evaluator="experiment")
        replies.append(_checked_signals(raw, len(rows), allowed_sides, allow_exits))
    return replies


def python_variants(source: bytes, rows: list[dict], *, runner: CandidateRunner | None = None,
                    allowed_sides: frozenset[int] = _SHORT_LONG, allow_exits: bool = True, cancel=None) -> list[Variant]:
    """Translate checked arrays only. Callers attach server-owned policies."""
    signals, = _run_python(source, [rows], runner or CandidateRunner(), allowed_sides, allow_exits, cancel)
    return [Variant(v.name, v.warmup, np.array(v.entry, dtype=int), np.array(v.exit, dtype=bool),
                    v.evidence.__getitem__, kind="trades") for v in signals]


def _check_prefix(original: list[_Signals], comparison: list[_Signals], count: int) -> None:
    if [v.name for v in original] != [v.name for v in comparison]:
        raise ValueError("Future bars changed the names or order of earlier variants")
    for a, b in zip(original, comparison):
        if (a.warmup != b.warmup or a.entry[:count] != b.entry[:count]
                or a.exit[:count] != b.exit[:count] or a.evidence[:count] != b.evidence[:count]):
            raise ValueError("Future bars changed earlier variant warmup, signals or evidence")


def validate_strategy(revision: ExperimentRevision, rows: list[dict], *, split: int | None = None,
                      runner: CandidateRunner | None = None, allowed_sides: frozenset[int] = _SHORT_LONG,
                      blocker: str | None = None, policy: str | None = None, cancel=None) -> StrategyValidation:
    bundle = revision.bundle
    version = {"rules": RULES_VERSION, "python": PYTHON_VERSION, "notes-only": None}[bundle.format]
    report = {"source_id": revision.source_id, "revision_id": revision.revision_id,
              "bundle_hash": revision.bundle_hash, "contract_version": version, "execution_policy": policy}
    if blocker or version is None:
        return StrategyValidation(**report, status="ineligible",
                                  diagnostic=blocker or "This revision contains notes only")
    try:
        if bundle.rules_json is not None:
            rule = parse_rules(bundle.rules_json)
            if any((1 if variant.side == "long" else -1) not in allowed_sides for variant in rule.variants):
                raise ValueError("Rule entry side is outside the approved execution scope")
        else:
            if split is None:
                split = len(rows) * 3 // 4
            if not 0 < split < len(rows):
                raise ValueError("Validation requires a fixture with both prefix and future bars")
            changed = [{**row, **{key: row[key] * 1.5 for key in DAILY_BAR_FIELDS if key != "date"}}
                       for row in rows[split:]]
            prefix, full, perturbed = _run_python(bundle.strategy_py, [rows[:split], rows, rows[:split] + changed],
                                                  runner or CandidateRunner(), allowed_sides, policy not in {RESEARCH_POLICY, EVENT_POLICY, MEASUREMENT_POLICY, TRADE_DNA_POLICY}, cancel)
            if policy == TRADE_DNA_POLICY:
                for variant in full:
                    for i, side in enumerate(variant.entry):
                        if not side:
                            continue
                        evidence = variant.evidence[i]
                        stop = evidence.get("stop_loss")
                        target = evidence.get("take_profit")
                        resistance = evidence.get("resistance")
                        if (side != -1 or any(type(v) not in {int, float} for v in (stop, target, resistance))
                                or not 0 < target < rows[i]["close"] < resistance < stop):
                            raise ValueError("A Trade DNA short requires valid frozen support, resistance and stop prices")
            _check_prefix(full, prefix, split)
            _check_prefix(full, perturbed, split)
    except SandboxUnavailable as exc:
        return StrategyValidation(**report, status="unavailable", diagnostic=str(exc))
    except Cancelled:
        raise
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        field = ".".join(str(part) for part in error["loc"]) or bundle.format
        return StrategyValidation(**report, status="invalid", diagnostic=f"{field}: {error['msg']}"[:500])
    except (EditError, ValueError) as exc:
        return StrategyValidation(**report, status="invalid", diagnostic=str(exc)[:500])
    return StrategyValidation(**report, status="ready")


def validation_tape() -> list[dict]:
    rows = []
    start = date(2016, 1, 4)
    for i in range(1700):
        close = 100 + i * .01 + 22 * math.sin(i / 88) + 1.5 * math.sin(i / 3) + (i // 75 % 4) * 6
        rows.append({"date": (start + timedelta(days=i)).isoformat(), "open": close + (.25 if i % 2 else -.25),
                     "high": close + .8, "low": close - .8, "close": close, "volume": 10000 + i % 31})
    return rows


def revision_scope(source: dict, revision: ExperimentRevision) -> tuple[str | None, frozenset[int], str | None]:
    pins = revision.pins
    policy = pins.execution_policy
    blocker = None
    for document, expected in (("writeup", pins.writeup_sha256), ("plan", pins.plan_sha256)):
        body = source.get(document)
        if not isinstance(body, str) or expected != source.get(f"{document}_sha256") or hashlib.sha256(body.encode()).hexdigest() != expected:
            blocker = "Source documents changed after this revision was pinned."
    legacy_proxy = (policy == RESEARCH_POLICY and pins.adapter_version == "experiments-v3"
                    and source.get("adapter_version") in {"experiments-v4", "experiments-v5", "experiments-v6"} and source.get("availability") == "ready")
    legacy_study = (policy in {EVENT_POLICY, MEASUREMENT_POLICY} and pins.adapter_version == "experiments-v4"
                    and source.get("adapter_version") in {"experiments-v5", "experiments-v6"} and source.get("availability") == "ready")
    prior_research = (policy == RESEARCH_POLICY and pins.adapter_version == "experiments-v5"
                      and source.get("adapter_version") == "experiments-v6" and source.get("availability") == "ready")
    if policy and not prior_research and not legacy_study and not legacy_proxy and (source.get("availability") != "ready" or policy != source.get("policy_id")
                   or pins.adapter_version != source.get("adapter_version")):
        blocker = "The reviewed runtime policy is no longer available."
    nontrading = source["number"] in FITNESS or "does not supply a trading experiment" in (source.get("blocker") or "")
    if nontrading and revision.bundle.format != "notes-only":
        blocker = "Non-trading folders accept notes only."
    if revision.bundle.rules_json is not None and policy in {PYRAMID_POLICY, SETUP_POLICY, SPY_POLICY, RESEARCH_POLICY, EVENT_POLICY, MEASUREMENT_POLICY, TRADE_DNA_POLICY}:
        blocker = "This reviewed replay policy requires strategy.py signal output."
    if not policy and revision.bundle.format != "notes-only":
        policy = RULES_VERSION if revision.bundle.rules_json is not None else FIXED_PYTHON_POLICY
    sides = frozenset({1}) if policy in {SPY_POLICY, EMA_POLICY} else _SHORT_LONG
    if (legacy_proxy and source["number"] == 431) or (not (legacy_proxy or legacy_study or prior_research) and pins.execution_policy and source.get("requires_borrow")):
        sides = frozenset({-1})
    return policy, sides, blocker
