"""File-only CLI used by each standalone source module."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.independent_experiments.contracts import Program, RunInputs, canonical_json


def main(run: Program, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=run.__module__)
    parser.add_argument("--input", type=Path, required=True, help="Frozen RunInputs JSON")
    args = parser.parse_args(argv)
    try:
        inputs = RunInputs.model_validate_json(args.input.read_bytes())
        result = canonical_json(run(inputs, cancelled=lambda: False))
    except (OSError, ValueError) as exc:
        print(f"Experiment failed: {exc}", file=sys.stderr)
        return 2
    print(result)
    return 0
