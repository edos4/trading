"""Trusted experiment harness copied into the isolated worker input mount."""
from __future__ import annotations

import builtins
from contextlib import redirect_stdout
import json
import sys
from pathlib import Path


ALLOWED_IMPORTS = frozenset({"__future__", "math", "statistics", "numpy", "pandas"})


def _strategy_import(name: str, globals=None, locals=None, fromlist=(), level: int = 0):
    if level or name not in ALLOWED_IMPORTS:
        raise ImportError("Import outside the experiment strategy contract")
    return builtins.__import__(name, globals, locals, fromlist, level)


def evaluate(root: Path) -> object:
    """Load the staged bundle inside the worker process."""
    request = json.loads((root / "request.json").read_bytes())
    strategy_path = root / "strategy.py"
    safe_builtins = {name: value for name, value in vars(builtins).items()
                     if name not in {"open", "input", "exec", "eval", "compile", "breakpoint"}}
    safe_builtins["__import__"] = _strategy_import
    scope = {"__name__": "strategy", "__builtins__": safe_builtins}
    with redirect_stdout(sys.stderr):
        exec(compile(strategy_path.read_bytes(), str(strategy_path), "exec"), scope)
        return scope["strategy"](request["bars"])


if __name__ == "__main__":
    json.dump(evaluate(Path("/input")), sys.stdout, allow_nan=False, separators=(",", ":"))
