#!/usr/bin/env python3
"""Run the weekly Kronos fine-tune and report start/finish to Discord.

Both the scheduled systemd unit and manual recovery runs go through this
wrapper, so every attempt announces itself and reports its outcome. The
trainer's exit status is preserved; a notification failure is logged and never
changes the job result. Delivery uses ``hermes send`` with the gateway's
Discord credentials (no running agent/gateway needed for bot-token platforms).

Usage: kronos_weekly_notify.py [kronos_weekly_finetune.py args ...]
Environment:
    KRONOS_NOTIFY_TARGET    primary delivery target (default: this Discord thread)
    KRONOS_NOTIFY_FALLBACK  secondary target if the primary fails (default: home channel)
    KRONOS_NOTIFY_HERMES    absolute path to the hermes launcher
    KRONOS_NOTIFY_STATE     path to a small state file used by KRONOS_NOTIFY_STATE_ONLY
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT / 'scripts' / 'kronos_weekly_finetune.py'
MARKER = ROOT / 'kronos-finetuned-at.txt'
REPORTS = Path.home() / 'Kronos' / 'weekly' / 'reports'
ACTIVE = Path.home() / 'Kronos' / 'finetuned'
LOG = ROOT / 'logs' / 'kronos-weekly-notify.log'
PHT = ZoneInfo('Asia/Manila')
TARGET = os.environ.get('KRONOS_NOTIFY_TARGET', 'discord:1520827522558984353:1573491661651312783')
FALLBACK = os.environ.get('KRONOS_NOTIFY_FALLBACK', 'discord:1520827522558984353')
SEND_TIMEOUT = 120
MARKETS = ('us', 'ph')
HORIZONS = ('1d', '3d')
LABELS = {'us': 'US', 'ph': 'PH'}


def log(message: str) -> None:
    line = f'{datetime.now(PHT).isoformat(timespec="seconds")} {message}'
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open('a', encoding='utf-8') as stream:
            stream.write(line + '\n')
    except OSError:
        pass


def hermes_binary() -> str | None:
    override = os.environ.get('KRONOS_NOTIFY_HERMES')
    if override and Path(override).exists():
        return override
    found = shutil.which('hermes')
    if found:
        return found
    for candidate in (Path.home() / '.local' / 'bin' / 'hermes', Path.home() / '.hermes' / 'bin' / 'hermes'):
        if candidate.exists():
            return str(candidate)
    return None


def notify(text: str) -> str:
    """Deliver to the primary target, falling back once; never raises."""
    binary = hermes_binary()
    if binary is None:
        log('notify: hermes launcher not found; message dropped')
        return 'unavailable'
    for target in (TARGET, FALLBACK):
        if not target:
            continue
        try:
            done = subprocess.run([binary, 'send', '--to', target, '-q'], input=text, text=True,
                                  capture_output=True, timeout=SEND_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            log(f'notify: {target} raised {type(exc).__name__}: {exc}')
            continue
        if done.returncode == 0:
            log(f'notify: delivered to {target}')
            return target
        log(f'notify: {target} failed rc={done.returncode} {done.stderr.strip()[:300]}')
    log('notify: all targets failed; message dropped')
    return 'failed'


def marker_value() -> str | None:
    try:
        return MARKER.read_text().strip() or None
    except OSError:
        return None


def vram_free_gib() -> str:
    try:
        done = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.free', '--format=csv,noheader,nounits'],
                              capture_output=True, text=True, timeout=30)
        name, free = (part.strip() for part in done.stdout.strip().splitlines()[0].split(','))
        return f'{name}, {int(free) / 1024:.1f} GiB free'
    except Exception:
        return 'unknown'


def mode_label(argv: list[str]) -> str:
    flags = {'--dry-run': 'dry run', '--preflight': 'preflight', '--rehearsal': 'rehearsal',
             '--smoke': 'smoke', '--recover': 'recovery', '--evaluate': 'saved evaluation',
             '--resume': 'resume'}
    for flag, label in flags.items():
        if flag in argv:
            return label
    return 'manual' if os.environ.get('KRONOS_NOTIFY_MANUAL') else 'scheduled'


def last_saturday(today: date | None = None) -> date:
    """Most recent Saturday, today included.

    The ingest needs two extra days to finish Friday's US tail (the provider
    publishes the illiquid names over the weekend), so the scheduled timer runs
    on Tuesday and still targets the Saturday data boundary this returns.
    """
    day = today or datetime.now(PHT).date()
    return day - timedelta(days=(day.weekday() - 5) % 7)


def intended_run_date(argv: list[str]) -> str:
    for index, item in enumerate(argv):
        if item == '--run-date' and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith('--run-date='):
            return item.split('=', 1)[1]
    return last_saturday().isoformat()


def human_duration(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}h {minutes}m {secs}s' if hours else f'{minutes}m {secs}s'


def newest_report(started_at: float, expected_date: str | None) -> Path | None:
    if not REPORTS.is_dir():
        return None
    candidates = [path for path in REPORTS.glob('*.json') if path.stat().st_mtime >= started_at - 5]
    if not candidates:
        return None
    if expected_date:
        dated = []
        for path in candidates:
            try:
                if json.loads(path.read_text()).get('run_date') == expected_date:
                    dated.append(path)
            except (OSError, ValueError):
                continue
        if dated:
            candidates = dated
    return max(candidates, key=lambda path: path.stat().st_mtime)


def score_line(name: str, candidate: dict, base: dict) -> str:
    def pct(value):
        return f'{100 * value:.2f}%' if isinstance(value, (int, float)) else 'n/a'
    windows = candidate.get('comparison_windows') or candidate.get('windows')
    return (f'{name}: direction {pct(candidate.get("direction_accuracy"))} '
            f'(base {pct(base.get("direction_accuracy"))}) · '
            f'abs error {pct(candidate.get("mean_absolute_return_error"))} '
            f'(base {pct(base.get("mean_absolute_return_error"))}) · '
            f'invalid {pct(candidate.get("invalid_rate"))} · n={windows}')


def result_lines(report: Path | None, code: int, seconds: float, started_at: float,
                 before_marker: str | None, after_marker: str | None, run_date: str) -> list[str]:
    header = '✅' if code == 0 else '❌'
    lines = [f'{header} **Kronos weekly fine-tune finished**',
             f'run-date: {run_date} · mode: {CURRENT_MODE}',
             f'exit code: {code} · duration: {human_duration(seconds)}']
    if after_marker != before_marker:
        lines.append(f'model activated: `{ACTIVE.resolve()}`')
        lines.append(f'last-success marker: {after_marker} (was {before_marker or "absent"})')
    elif code == 0:
        lines.append('last-success marker unchanged (no replacement this run)')
    if report is None:
        lines.append('no new run report found — see `journalctl --user -u kronos-weekly-finetune.service`')
        return lines
    try:
        manifest = json.loads(report.read_text())
    except (OSError, ValueError) as exc:
        lines.append(f'report unreadable: {type(exc).__name__}')
        return lines
    lines.append(f'report: {report.name} · status: **{manifest.get("status")}**'
                 f' · run_id: {manifest.get("run_id")}')
    window = f'{manifest.get("window_start")} → {manifest.get("window_end")}'
    lines.append(f'window: {window} · history: {manifest.get("history_scope")}')
    if manifest.get('failures'):
        lines.append('failures: ' + '; '.join(str(item) for item in manifest['failures'])[:900])
    evaluation = manifest.get('evaluation') or {}
    candidate, base = evaluation.get('candidate') or {}, evaluation.get('base') or {}
    for market in MARKETS:
        for horizon in HORIZONS:
            key = f'{market}_{horizon}'
            if key in candidate:
                lines.append(score_line(f'{LABELS[market]} {horizon}', candidate[key], base.get(key, {})))
    if manifest.get('error'):
        lines.append(f'error: {str(manifest["error"])[:600]}')
    if manifest.get('completed_at'):
        lines.append(f'run completed_at: {manifest["completed_at"]}')
    if len(lines) > 1 and code != 0 and not manifest.get('error') and not manifest.get('failures'):
        lines.append('see `journalctl --user -u kronos-weekly-finetune.service` for the failure tail')
    return lines


CURRENT_MODE = 'scheduled'


def main(argv: list[str] | None = None) -> int:
    global CURRENT_MODE
    argv = list(sys.argv[1:] if argv is None else argv)
    started = datetime.now(PHT)
    started_at = datetime.now().timestamp()
    CURRENT_MODE = mode_label(argv)
    before_marker = marker_value()
    run_date = intended_run_date(argv)
    has_run_date = any(item == '--run-date' or item.startswith('--run-date=') for item in argv)
    if not has_run_date and all(flag not in argv for flag in ('--dry-run', '--preflight', '--evaluate', '--recover', '--resume')):
        # The trainer defaults to today's PHT date and requires a Saturday, so a
        # Tuesday timer tick must be told the boundary it is catching up.
        argv = [*argv, '--run-date', run_date]
    notify(f'🟢 **Kronos weekly fine-tune starting**\n'
           f'run-date: {run_date} · mode: {CURRENT_MODE}\n'
           f'started: {started.strftime("%Y-%m-%d %H:%M:%S %Z")}\n'
           f'host: {os.uname().nodename} · GPU: {vram_free_gib()}\n'
           f'command: `{Path(sys.executable).name} scripts/kronos_weekly_finetune.py {" ".join(argv)}`'.rstrip())
    process = subprocess.Popen([sys.executable, str(TRAINER), *argv], cwd=ROOT)

    def forward(signum, _frame):
        log(f'wrapper received signal {signum}; forwarding to trainer')
        if process.poll() is None:
            process.send_signal(signum)

    previous = {sig: signal.signal(sig, forward) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        code = process.wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    seconds = datetime.now().timestamp() - started_at
    log(f'trainer exited rc={code} after {human_duration(seconds)}')
    expected = None if not run_date[:4].isdigit() else run_date
    notify('\n'.join(result_lines(newest_report(started_at, expected), code, seconds, started_at,
                                  before_marker, marker_value(), run_date)))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
