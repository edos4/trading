#!/usr/bin/env python3
"""Wait for a run-date's weekly history to clear the freshness gate, then fine-tune.

Why: Friday's US session is only ~45% ingested when the US cash close lands
(16:00 ET = 05:00 PHT), and the provider publishes the illiquid tail over the
following days. `data/update_cron.py` now keeps polling over the weekend, so the
gate clears on its own — this script is the trigger that turns that into a
completed fine-tune without a human watching.

Usage (transient unit, survives the session):
    systemd-run --user --unit=kronos-await-ready --collect \
      -p WorkingDirectory=$HOME/codes/trading -p TimeoutStartSec=0 \
      -- $HOME/codes/trading/.venv/bin/python scripts/kronos_await_ready.py \
         --run-date 2026-12-05

It never relaxes the freshness gate: it waits for the real threshold and gives
up at --deadline (default 08:00 PHT two days after the run date, i.e. just
before the Tuesday timer, which then owns the run).
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.kronos_weekly import readiness  # noqa: E402  (torch-free import)

PHT = ZoneInfo('Asia/Manila')
REPORTS = Path.home() / 'Kronos' / 'weekly' / 'reports'
WRAPPER = ROOT / 'scripts' / 'kronos_weekly_notify.py'
KRONOS_PYTHON = Path(os.environ.get('KRONOS_PYTHON', ROOT / '.venv-kronos' / 'bin' / 'python'))
LOG = ROOT / 'logs' / 'kronos-await-ready.log'


def log(message: str) -> None:
    line = f'{datetime.now(PHT).isoformat(timespec="seconds")} {message}'
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open('a', encoding='utf-8') as stream:
            stream.write(line + '\n')
    except OSError:
        pass


def already_complete(run_date: str) -> bool:
    """True when this boundary already produced a complete release."""
    for path in REPORTS.glob(f'*.json'):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if data.get('run_date') == run_date and data.get('status') == 'complete':
            log(f'boundary {run_date} already complete in {path.name}; nothing to do')
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-date', required=True, type=date.fromisoformat)
    parser.add_argument('--threshold', type=float, default=0.95)
    parser.add_argument('--interval', type=int, default=20 * 60, help='seconds between probes')
    parser.add_argument('--deadline', type=lambda s: datetime.fromisoformat(s).replace(tzinfo=PHT),
                        default=None)
    args = parser.parse_args(argv)

    run_date = args.run_date
    deadline = args.deadline or datetime.combine(run_date + timedelta(days=3), datetime.min.time(), PHT).replace(hour=8)
    log(f'awaiting readiness>={args.threshold} for run-date {run_date} (deadline {deadline.isoformat()})')
    if already_complete(run_date.isoformat()):
        return 0

    while True:
        result = readiness(run_date)
        summary = {m: (result[m]['fresh_count'], result[m]['reference_count'],
                       round(result[m]['fresh_fraction'], 4)) for m in ('us', 'ph')}
        ready = all(result[m]['fresh_fraction'] >= args.threshold for m in ('us', 'ph'))
        log(f'probe: {summary} ready={ready}')
        if ready:
            break
        if datetime.now(PHT) >= deadline:
            log(f'deadline reached without readiness {summary}; leaving it to the timer')
            return 1
        sleep_for = min(args.interval, max(60, int((deadline - datetime.now(PHT)).total_seconds())))
        subprocess.run(['sleep', str(sleep_for)], check=False)

    if already_complete(run_date.isoformat()):
        return 0
    log(f'gate cleared; launching fine-tune for {run_date}')
    command = [str(KRONOS_PYTHON), str(WRAPPER), '--run-date', run_date.isoformat()]
    env = {**os.environ, 'KRONOS_NOTIFY_MANUAL': '1', 'PYTHONUNBUFFERED': '1',
           'KRONOS_DEVICE': os.environ.get('KRONOS_DEVICE', 'cuda'), 'TZ': 'Asia/Manila'}
    code = subprocess.run(command, cwd=ROOT, env=env).returncode
    log(f'fine-tune wrapper exited rc={code}')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
