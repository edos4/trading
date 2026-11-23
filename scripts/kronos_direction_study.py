"""Experiment 5. Replay saved Kronos returns without loading a predictor."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.kronos_confirm import atr_pct_from_frame, sideways_band_pct
from core.kronos_direction_study import GROUPS, MODELS, VARIANTS, analyses
from core.kronos_weekly import write_json, exclusive_lock
from core.kronos_weekly_eval import DIRECTION_SCORING, pair_comparison, summarize
from learn.kronos_dataset import FEATURE_COLS, load_corpus
from learn.kronos_weekly_dataset import file_hash

DEFAULT_ROWS = ROOT / 'runs/kronos-flat-recalculation-2026-11-12/rescored-evaluation.json'
WEEKLY = Path.home() / 'Kronos/weekly'


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def fingerprint(result: dict) -> str:
    fields = ('market', 'symbol', 'target_start', 'horizon', 'forecast_return',
              'raw_forecast_return', 'valid', 'abstained', 'sideways_band_return')
    frozen = [(model, *(r.get(f) for f in fields)) for model in MODELS for r in result[model]['rows']]
    return hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()


def row_key(row: dict) -> tuple:
    return tuple(row[k] for k in ('market', 'symbol', 'target_start', 'horizon'))


def load_verified(path: Path) -> tuple[list[dict], dict]:
    folder = path.parent
    source, summary = read(path), read(folder / 'summary.json')
    snapshot = folder / 'snapshot'
    report = read(snapshot / 'build_report.json')
    run_id = summary['run_id']
    original = WEEKLY / 'runs' / run_id / 'evaluation.json'
    if not original.exists():
        original = folder / 'original-evaluation.json'
    weekly = read(WEEKLY / 'reports' / f'{run_id}.json')
    original_hash = file_hash(original)
    if original_hash != summary['original_evaluation_sha256']:
        raise ValueError('Original evaluation SHA-256 differs')
    legacy = read(original)
    frozen_hash = fingerprint(source)
    if frozen_hash != summary['predictions_sha256'] or frozen_hash != fingerprint(legacy):
        raise ValueError('Frozen prediction fingerprint differs')
    hashes = {key: file_hash(snapshot / key) for key in ('features.f32', 'days.i32', 'symbols.json')}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    if (hashes != report['files'] or
            any(digest != expected for expected in (summary['corpus_sha256'], weekly['corpus_sha256'],
                                                    report['corpus_sha256']))):
        raise ValueError('Frozen corpus SHA-256 differs')
    if source['direction_scoring'] != DIRECTION_SCORING:
        raise ValueError('Unexpected scoring rule')
    computed = {m: dict(rows=source[m]['rows'], metrics=summarize(source[m]['rows'])) for m in MODELS}
    pair_comparison(computed['base'], computed['candidate'])
    mismatches = []
    for model in MODELS:
        for group in GROUPS:
            for name, saved in (('rescored', source[model]['metrics']),
                                ('summary', summary['corrected_metrics'][model])):
                for key in computed[model]['metrics'][group].keys() | saved[group].keys():
                    if computed[model]['metrics'][group].get(key) != saved[group].get(key):
                        mismatches.append(dict(source=name, model=model, group=group, metric=key,
                            computed=computed[model]['metrics'][group].get(key), saved=saved[group].get(key)))
            if legacy[model]['metrics'][group] != summary['original_metrics'][model][group]:
                mismatches.append(dict(source='original', model=model, group=group))
    by_key = {m: {row_key(r): r for r in source[m]['rows']} for m in MODELS}
    if (by_key['base'].keys() != by_key['candidate'].keys()
            or any(len(by_key[m]) != len(source[m]['rows']) for m in MODELS)):
        raise ValueError('Unpaired or duplicate frozen anchor')
    feats, days, meta = load_corpus(snapshot)
    symbols = {(s['market'], s['name']): s for s in meta['symbols']}
    rows, atr_cache = [], {}
    for key in sorted(by_key['base']):
        row, candidate = (by_key[m][key] for m in MODELS)
        common = ('market', 'symbol', 'target_start', 'horizon', 'context_start', 'actual_return',
                  'sideways_band_return', 'label_anchor_date', 'label_target_date', 'label_anchor_close',
                  'label_target_close')
        if any(row[k] != candidate[k] for k in common):
            raise ValueError(f'Context or outcome mismatch at {key}')
        start, target, horizon = row['context_start'], row['target_start'], row['horizon']
        sym = symbols[key[:2]]
        if not (sym['offset'] <= start < target-horizon and target+horizon <= sym['offset']+sym['count']):
            raise ValueError(f'Window crosses symbol boundary at {key}')
        anchor = float(feats[target-1, 3])
        target_close = float(feats[target+horizon-1, 3])
        if (anchor != row['label_anchor_close'] or target_close != row['label_target_close'] or
                target_close/anchor-1 != row['actual_return'] or
                date.fromordinal(int(days[target-1])).isoformat() != row['label_anchor_date'] or
                date.fromordinal(int(days[target+horizon-1])).isoformat() != row['label_target_date']):
            raise ValueError(f'Frozen label differs at {key}')
        if (start, target) not in atr_cache:
            context = pd.DataFrame(np.asarray(feats[start:target]), columns=FEATURE_COLS)
            atr_cache[start, target] = atr_pct_from_frame(context, anchor)
        atr = atr_cache[start, target]
        if sideways_band_pct(atr)/100 != row['sideways_band_return']:
            raise ValueError(f'Frozen band differs at {key}')
        item = {k: row[k] for k in common}
        item.update(atr_pct=atr, first_target_date=date.fromordinal(int(days[target])).isoformat(),
                    past_return=anchor/float(feats[target-1-horizon, 3])-1)
        for model in MODELS:
            item[model] = {k: v for k, v in by_key[model][key].items() if k not in common}
        rows.append(item)
    return rows, dict(run_id=run_id, original_path=str(original), original_sha256=original_hash,
        original_metrics=summary['original_metrics'], predictions_sha256=frozen_hash, corpus_sha256=digest,
        rescored_sha256=file_hash(path), paired_anchor_count=len(rows), source_mismatches=mismatches,
        reproduced_metrics={m: computed[m]['metrics'] for m in MODELS},
        weekly_report_sha256=file_hash(WEEKLY / 'reports' / f'{run_id}.json'),
        per_market_symbol_cap=weekly['config']['eval_symbols'])


def run(path: Path, out: Path, boundary: date | None) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(out.parent / f'.{out.name}.lock'):
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise ValueError('Study output must be an empty directory')
        rows, verification = load_verified(path)
        latest = date.fromisoformat(max(r['label_target_date'] for r in rows))
        latest_monday = latest - timedelta(days=latest.weekday(), weeks=3)
        boundary = boundary or latest_monday
        if boundary > latest_monday:
            raise ValueError('Confirmation must reserve at least the latest four calendar weeks')
        cutoff = boundary.isoformat()
        variants, baselines, verdicts = analyses(rows, cutoff)
        saved = read(path.parent / 'accuracy-by-direction.json')
        simple = read(path.parent / 'summary.json')['simple_baselines_on_same_comparison_windows']
        for group in GROUPS:
            normal = variants['normal']['splits']['retrospective'][saved['model']][group]
            for label, stats in normal['classes'].items():
                actual = dict(correct=normal['confusion'][label][label], actual_cases=stats['support'],
                              predicted_cases=stats['predicted'], recall_pct=100*stats['recall'],
                              precision_pct=100*stats['precision'])
                if any(not np.isclose(v, saved['groups'][group][label][k]) for k, v in actual.items()):
                    verification['source_mismatches'].append(dict(source='accuracy-by-direction', group=group, label=label))
            floor = baselines['normal']['retrospective'][group]
            reference = simple[group]
            if (floor['always_flat']['accuracy'] != reference['always_flat_accuracy']
                    or floor['majority']['accuracy'] != reference['majority_class_accuracy']
                    or floor['majority_class'] != reference['majority_class']
                    or {k:v['support'] for k,v in normal['classes'].items()} != reference['actual_class_counts']):
                verification['source_mismatches'].append(dict(source='simple_baselines', group=group))
        verification['metrics_match'] = not verification['source_mismatches']
        with TemporaryDirectory(dir=out.parent) as tmp:
            stage = Path(tmp) / 'study'
            stage.mkdir()
            with (stage/'rows.jsonl').open('w') as stream:
                for row in rows:
                    stream.write(json.dumps(row, sort_keys=True, allow_nan=False)+'\n')
            verification['row_set_sha256'] = file_hash(stage/'rows.jsonl')
            write_json(stage/'verification.json', verification)
            write_json(stage/'variants.json', variants)
            write_json(stage/'baselines.json', baselines)
            record = dict(id=5, title='Kronos directional accuracy', run_date=datetime.now(ZoneInfo('Asia/Manila')).date().isoformat(),
                run_id=verification['run_id'], confirm_from=cutoff, verdict='Keep the production direction rule.',
                variant_count=len(VARIANTS), verdicts=verdicts, metrics_match=verification['metrics_match'],
                groups=variants['normal']['splits']['retrospective'], target_end=latest.isoformat(),
                target_start=min(r['first_target_date'] for r in rows),
                split_counts={s:sum(v['samples'] for v in variants['normal']['splits'][s]['base'].values())
                              for s in ('retrospective','selection','confirmation')})
            write_json(stage/'experiment.json', record)
            from core.kronos_study_report import render_summary
            render_summary(stage)
            stage.replace(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rows', type=Path, default=DEFAULT_ROWS)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--confirm-from', type=date.fromisoformat)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.dry_run:
        print(f'{args.rows} -> {args.output}; {len(VARIANTS)} variants; confirmation from '
              f'{args.confirm_from or "the Monday of the latest four weeks"}')
        return
    run(args.rows, args.output, args.confirm_from)


if __name__ == '__main__':
    main()
