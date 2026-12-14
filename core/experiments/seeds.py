"""Materialize an editable signal definition from reviewed repository code."""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
from textwrap import dedent, indent

from core.experiments import adapters, rules
from core.experiments.contracts import RevisionBundle, SourcePins
from indicators import _math


_HELPERS = {
    name: getattr(adapters, name) for name in ("cross_above", "fresh", "signed_cross", "candle_turns", "trade_dna_setup", "trendline_setups")
} | {
    name: getattr(_math, name) for name in ("ema", "dema", "rma", "true_range", "wilder_atr", "supertrend_arrays", "_sma")
}

_SIGNAL_WRAPPERS = '''\
def Variant(name, warmup, entry, exit, evidence):
    readings = [evidence(i) for i in range(len(entry))]
    for row in readings:
        for key, value in row.items():
            if isinstance(value, float) and not np.isfinite(value):
                row[key] = None
    return {"name": name, "warmup": warmup, "entry": np.asarray(entry, dtype=int).tolist(),
            "exit": np.asarray(exit, dtype=bool).tolist(), "evidence": readings}
'''
_TIMED_BOOK_WRAPPER = '''\
def book(name, warmup, entries, evidence):
    # Timed exits are applied by trusted replay.
    return Variant(name, warmup, entries, np.zeros(len(entries), dtype=bool), evidence)
'''


def _number_test(node: ast.stmt, number: int) -> bool | None:
    """Recognize the adapter registry's explicit number dispatch."""
    if not isinstance(node, ast.If) or not isinstance(test := node.test, ast.Compare):
        return None
    if not isinstance(test.left, ast.Name) or test.left.id != "number" or len(test.ops) != 1:
        return None
    operand, = test.comparators
    if isinstance(test.ops[0], ast.Eq) and isinstance(operand, ast.Constant):
        return number == operand.value
    if isinstance(test.ops[0], ast.In) and isinstance(operand, ast.Set):
        return any(isinstance(value, ast.Constant) and number == value.value for value in operand.elts)
    return None


def _specialize(statements: list[ast.stmt], number: int) -> list[ast.stmt]:
    """Resolve nested source-number branches while retaining the signal logic."""
    selected = []
    for statement in statements:
        matches = _number_test(statement, number)
        if matches is None:
            selected.append(statement)
        else:
            selected.extend(_specialize(statement.body if matches else statement.orelse, number))
    return selected


def _selected_branch(number: int) -> list[ast.stmt]:
    source = inspect.getsource(adapters.variants)
    function, = ast.parse(source).body
    for statement in function.body:
        if _number_test(statement, number):
            return _specialize(statement.body, number)
    raise ValueError("No reviewed signal branch for this source")


def _called_names(nodes: list[ast.stmt]) -> set[str]:
    return {call.func.id for node in nodes for call in ast.walk(node)
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}


def reviewed_references(number: int) -> dict[str, str]:
    """Return the allowed repository excerpts for this reviewed source."""
    branch = _selected_branch(number)
    references = {"core/experiments/adapters.py:variants": ast.unparse(ast.Module(body=branch, type_ignores=[]))}
    pending = _called_names(branch)
    if "book" in pending:
        references["core/experiments/adapters.py:book"] = inspect.getsource(adapters.book).rstrip()
    while used := sorted(pending & _HELPERS.keys()):
        for name in used:
            helper = _HELPERS[name]
            path = helper.__module__.replace(".", "/") + ".py"
            label = f"{path}:{name}"
            pending.discard(name)
            if label in references:
                continue
            source = inspect.getsource(helper).rstrip()
            references[label] = source
            pending.update(_called_names(ast.parse(source).body))
    return references


def reviewed_python(number: int) -> bytes:
    branch = _selected_branch(number)
    for statement in branch:
        for node in ast.walk(statement):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Variant":
                node.keywords = [kw for kw in node.keywords if kw.arg not in {"policy", "kind"}]
    references = reviewed_references(number)
    helpers = [text for label, text in references.items() if not label.endswith((":variants", ":book"))]
    if "core/experiments/adapters.py:book" in references:
        helpers.append(_TIMED_BOOK_WRAPPER.rstrip())
    setup = dedent('''\
        df = pd.DataFrame(bars, columns=["date", "open", "high", "low", "close", "volume"])
        close = df.close.to_numpy(dtype=float)
        high, low = df.high.to_numpy(dtype=float), df.low.to_numpy(dtype=float)
        empty = np.zeros(len(df), dtype=bool)
    ''')
    body = ast.unparse(ast.Module(body=branch, type_ignores=[]))
    function = "def strategy(bars):\n" + indent(setup + body, "    ")
    blocks = [f"# Reviewed signal seed for archive folder {number:03d}.\n"
              "# Position sizing, fills and execution policy are owned by trusted replay.\n"
              "from __future__ import annotations\n\nimport numpy as np\nimport pandas as pd",
              *helpers, _SIGNAL_WRAPPERS.rstrip(), f"number = {number}", function]
    return ("\n\n\n".join(blocks) + "\n").encode()


def _proposed_scope(source: dict) -> str:
    marker = "**Proposed evaluation scope:**"
    return next((line.removeprefix(marker).strip() for line in source["plan"].splitlines()
                 if line.startswith(marker)), "")


def _source_gaps(source: dict) -> str:
    if gaps := source.get("gaps", "").strip():
        return gaps
    # The archived writeups used several headings for the same kind of gap.
    for section in re.split(r"(?m)^## ", source["writeup"])[1:]:
        heading, _, text = section.partition("\n")
        if heading.casefold().startswith(("information required", "missing", "unresolved", "unknown")):
            if text.strip():
                return text.strip()
    return ""


def workspace_seed(source: dict) -> tuple[RevisionBundle, SourcePins]:
    """Build a workspace from a checked catalog entry with its full source bodies."""
    files = {}
    documents_ok = all(hashlib.sha256(source[name].encode()).hexdigest() == source[f"{name}_sha256"]
                       for name in ("writeup", "plan"))
    ready = documents_ok and source["availability"] == "ready"
    sections = [f"# {source['title']}\n\nCatalog source `{source['id']}`."]
    if ready:
        sections.append(f"## Tested scope\n\n{source['tested_label']}")
        if source.get("assumptions"):
            sections.append("## Replay assumptions\n\n" + "\n".join(f"- {line}" for line in source["assumptions"]))
        if source.get("limitations"):
            sections.append("## Source and replay limitations\n\n" + "\n".join(f"- {line}" for line in source["limitations"]))
        if source.get("origin") == "url":
            spec = source.get("rule_spec")
            if spec:
                validated = rules.RuleSpecification.model_validate(spec)
                files["rules.json"] = (json.dumps(validated.model_dump(), indent=2, ensure_ascii=False) + "\n").encode()
            elif not source.get("native"):
                raise ValueError("Generated source has no executable definition")
        else:
            files["strategy.py"] = reviewed_python(source["number"])
    else:
        blocker = source.get("blocker") if documents_ok else "Published source documents failed their integrity checks."
        sections.append(f"## Catalog blocker\n\n{blocker}")
        if documents_ok and source["number"] not in adapters.FITNESS:
            if gaps := _source_gaps(source):
                sections.append(f"## Source gaps and open questions\n\n{gaps}")
            if scope := _proposed_scope(source):
                sections.append(f"## Proposed evaluation scope from the integration plan\n\n{scope}")
    files["notes.md"] = ("\n\n".join(sections) + "\n").encode()
    return RevisionBundle.from_files(files), SourcePins(
        writeup_sha256=source["writeup_sha256"], plan_sha256=source["plan_sha256"],
        writeup_version_id=source.get("writeup_version_id"),
        execution_policy=source.get("policy_id") if ready else None,
        family_id=source.get("family_id") if ready else None,
        adapter_version=source.get("adapter_version"),
        evidence_sha256=source.get("evidence_sha256"),
        findings_sha256=source.get("findings_sha256"),
    )
