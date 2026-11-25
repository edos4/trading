"""Chart indicators discovered the same way the explorer discovers patterns."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from indicators._signal import BaseIndicator

__all__ = ["BaseIndicator", "discover"]


def __getattr__(name: str):
    # Math-only callers can import indicators._math without loading the scanner.
    if name == "BaseIndicator":
        from indicators._signal import BaseIndicator

        return BaseIndicator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def discover() -> list[BaseIndicator]:
    from indicators._signal import BaseIndicator

    found: list[BaseIndicator] = []
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.name.startswith("_") or path.name.startswith("test"):
            continue
        module = importlib.import_module(f"indicators.{path.stem}")
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseIndicator)
                and obj is not BaseIndicator
                and obj.__module__ == module.__name__
            ):
                found.append(obj())
    return found
