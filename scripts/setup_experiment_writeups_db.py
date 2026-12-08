"""Apply experiment writeup migrations to the configured PostgreSQL database."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    from core.experiments.writeups import WriteupStorageError, WriteupStore

    try:
        applied = WriteupStore().migrate()
    except (WriteupStorageError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Experiment writeup migrations applied: {applied}" if applied else "Experiment writeup schema is up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
