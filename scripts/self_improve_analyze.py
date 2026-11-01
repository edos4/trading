#!/usr/bin/env python
"""docs/self-improve-11_1.md §6 — one script, steps 0–11, fails closed.

    .venv/bin/python scripts/self_improve_analyze.py \
        --arm A0L --export experiments/A0L/export.json \
        --signals experiments/A0L/signals_stream.jsonl \
        --bars experiments/_bars --out experiments/A0L

Exit codes: 0 = findings emitted, 2 = calibration gate failed (no findings),
1 = bad input. ``report.json`` (machine) and ``report.md`` (human) land in
``--out``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.self_improve_analysis import build_report, write_report  # noqa: E402
from core.self_improve_bars import BarsProvider  # noqa: E402


def _load_signals(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", default="unnamed")
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--signals", type=Path, default=None,
                        help="the arm's live-collected signals_stream.jsonl")
    parser.add_argument("--bars", type=Path, default=ROOT / "experiments" / "_bars")
    parser.add_argument("--market", default="us", choices=("us", "ph"))
    parser.add_argument("--out", type=Path, default=None,
                        help="report directory (default: the export's directory)")
    parser.add_argument("--no-sim", action="store_true",
                        help="skip the §8 simulator and the §6.9 cohort replay")
    parser.add_argument("--allow-db", action="store_true",
                        help="fall back to the history database when the bar cache misses")
    parser.add_argument("--fetch-bars", action="store_true",
                        help="persist every symbol the report needs into --bars (fetch once)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        export = json.loads(args.export.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"export unreadable: {exc}", file=sys.stderr)
        return 1

    provider = BarsProvider(args.bars, market=args.market, allow_db=args.allow_db)
    if args.fetch_bars:
        # Bounded on purpose: closed trades are what the report is about; the
        # cohort replay resolves any further symbol lazily through --allow-db.
        symbols = {
            str(row.get("symbol") or "").upper()
            for book in export.get("books") or []
            if str(book.get("market")) == args.market
            for row in (book.get("closed_trades") or [])
        }
        for symbol in sorted(symbol for symbol in symbols if symbol):
            provider.persist(symbol)

    signals = _load_signals(args.signals)
    report = build_report(
        export,
        arm=args.arm,
        market=args.market,
        provider=provider,
        signals=signals,
        simulate=not args.no_sim,
    )
    out_dir = args.out or args.export.parent
    paths = write_report(report, out_dir)

    gate = report["calibration"]
    if not args.quiet:
        print(f"arm={args.arm} calibration={'PASS' if gate['passed'] else 'FAIL'} "
              f"trades={gate.get('trades')} residual={gate.get('residual')}")
        print(f"wrote {paths['json']}")
        print(f"wrote {paths['markdown']}")
    if not gate["passed"]:
        print(f"findings withheld: {gate.get('reason')}", file=sys.stderr)
        return 2
    metrics = report.get("metrics") or {}
    if not args.quiet:
        print(f"n={metrics.get('n')} meanR={metrics.get('mean_r')} "
              f"ci={metrics.get('ci95_r')} net_meanR={metrics.get('net_mean_r')} "
              f"mde={report['power'].get('mde_r')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
