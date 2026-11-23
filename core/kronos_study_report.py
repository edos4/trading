"""Render Experiment 5's verdict from the saved study and forward scores."""
from __future__ import annotations

import json
from pathlib import Path

from core.kronos_weekly import atomic_text


def pct(value: float | None) -> str:
    return 'pending' if value is None else f'{value:.1%}'


def render_summary(folder: Path) -> None:
    def read(name):
        return json.loads((folder/name).read_bytes())
    record, variants, floors, verify = (read(name+'.json') for name in
                                       ('experiment', 'variants', 'baselines', 'verification'))
    scores = read('prospective-scores.json') if (folder/'prospective-scores.json').exists() else {}
    normal = variants['normal']['splits']
    counts = record['split_counts']
    lines = ['# Experiment 5 — Kronos directional accuracy', '',
        f"**{record['verdict']}** The retrospective inputs contain {counts['retrospective']:,} jointly usable windows. "
        f"The selection period contains {counts['selection']:,} and the four-week confirmation period contains "
        f"{counts['confirmation']:,}.", '',
        '## 1. Measure base and fine-tuned direction', '',
        f"Targets span {record['target_start']} through {record['target_end']}. Both models use the same windows. "
        'The table gives accuracy / balanced accuracy. Forward cells use the live model and show scored windows.', '',
        '| Market / horizon | Model | Retrospective | Confirmation period | Prospective so far |',
        '|---|---|---:|---:|---:|']
    for model, groups in record['groups'].items():
        for group in groups:
            def cell(split):
                m = normal[split][model][group]
                return f"{pct(m['accuracy'])} / {pct(m['balanced_accuracy'])} ({m['samples']})"
            forward = scores.get('live', {}).get('groups', {}).get(group, {})
            fcell = 'outside forward policy' if model == 'base' else (
                f"{pct(forward.get('accuracy'))} / {pct(forward.get('balanced_accuracy'))} ({forward.get('samples', 0)})")
            lines.append(f'| {group} | {model} | {cell("retrospective")} | {cell("confirmation")} | {fcell} |')
    lines += ['', f"The replay found {len(verify['source_mismatches'])} saved metric discrepancies. See verification.json for the comparison, "
              'original pre-recalculation metrics, source paths and hashes. rows.jsonl includes every anchor, even when '
              'one model abstained. variants.json uses the jointly usable subset throughout.', '',
              '## 2. Invert up and down, keeping flat', '',
              '| Group | Model | Normal | Inverted | Forecast flat | Always flat | Exact paired p |',
              '|---|---|---:|---:|---:|---:|---:|']
    for model, groups in record['groups'].items():
        for group, m in groups.items():
            inv = variants['inverse']['splits']['retrospective'][model][group]
            lines.append(f"| {group} | {model} | {pct(m['accuracy'])} | {pct(inv['accuracy'])} | "
                         f"{pct(m['flat_fraction'])} | {pct(m['actual_flat_fraction'])} | "
                         f"{inv['paired_vs_normal']['mcnemar_exact_p']:.4g} |")
    lines += ['', 'Row-wise inversion and the off-diagonal up/down plus flat/flat confusion counts agree in each group. '
              'variants.json gives the paired four counts, Wilson 95% intervals and per-class recall. '
              'Windows overlap within symbols. The nominal intervals and exact McNemar p-values describe rows '
              'and do not adjust for clustering or multiple trials.', '',
              '## 3. Change the band or offset the forecast', '',
              'Ranked by balanced accuracy, then macro F1 and mean up/down precision. Each entry below is a descriptive '
              'winner on the full set. “Flat” gives actual / forecast shares under that variant. Altering a shared band '
              'changes the target labels. Bias and inversion change only the forecast decision. All trials reused the same weights and returns.', '',
              '| Group | Model | Highest-ranked rule | Accuracy | Balanced | Macro F1 | Flat | Beats flat / persistence¹ |',
              '|---|---|---|---:|---:|---:|---:|---|']
    for model, groups in record['verdicts'].items():
        for group, decision in groups.items():
            name = decision['descriptive_best']
            m = variants[name]['splits']['retrospective'][model][group]
            baselines = floors[name]['retrospective'][group]
            beats = ['yes' if all(m[k] > baselines[b][k] for k in ('balanced_accuracy', 'up_down_precision'))
                     else 'no' for b in ('always_flat', 'persistence')]
            lines.append(f"| {group} | {model} | {name} | {pct(m['accuracy'])} | {pct(m['balanced_accuracy'])} | "
                         f"{pct(m['macro_f1'])} | {pct(m['actual_flat_fraction'])} / {pct(m['flat_fraction'])} | {' / '.join(beats)} |")
    lines += ['', '¹ Each comparison requires a strict gain in both balanced accuracy and mean up/down precision '
              'on that variant’s labels. These comparisons use the same rows that ranked the descriptive winners.', '',
              'The best fixed forecast offset within the six bias trials is shown below for the fine-tuned model. '
              'The actual labels use the production band throughout.', '',
              '| Group | Offset (pp) | Accuracy | Balanced | Macro F1 | Forecast flat |',
              '|---|---:|---:|---:|---:|---:|']
    for group in record['groups']['candidate']:
        trials = [v for v in variants.values() if v['family'] == 'bias']
        def rank_bias(v):
            m = v['splits']['retrospective']['candidate'][group]
            return tuple(m[k] for k in ('balanced_accuracy', 'macro_f1', 'up_down_precision'))
        best = max(trials, key=rank_bias)
        m = best['splits']['retrospective']['candidate'][group]
        lines.append(f"| {group} | {best['value']:+} | {pct(m['accuracy'])} | {pct(m['balanced_accuracy'])} | "
                     f"{pct(m['macro_f1'])} | {pct(m['flat_fraction'])} |")
    lines += ['', f"variants.json retains all {len(variants)} variants including zero shift and unit scale controls. "
              'Each has band quantiles in percentage points, coverage, appropriate scoring tag, both class distributions, '
              'precision, recall, F1, confusion matrix and paired comparison. baselines.json uses each rule’s actual labels and band.', '',
              '## 4. Register the experiment', '',
              'The Kronos tab and its read-only experiment 5 API show the saved run, paired results and forward coverage.', '',
              '## 5. Predict forward from November 23', '']
    if scores:
        policy = read('policy.json')
        lines += [f"The policy was frozen at {policy['frozen_at']}. Both modes started with release "
                  f"`{policy['pinned']['run_id']}`. The first as-of session is {policy['first_as_of']}. "
                  f"Targets start {policy['first_target']}. The live ledger supplies the table in section 1.", '']
        for mode in ('live', 'pinned'):
            s = scores[mode]
            lines.append(f"- {mode.capitalize()} has {s['rows']} rows, {s['scored']} scored, "
                         f"{s['unavailable']} unavailable or abstained and {s['pending']} awaiting targets. "
                         f"Accuracy is {pct(s['accuracy'])}.")
        outcomes = folder/'prospective-outcomes.jsonl'
        records = sum(1 for line in outcomes.open() if line.strip()) if outcomes.exists() else 0
        lines.append(f"- {records} settled windows are recorded once each in prospective-outcomes.jsonl "
                     "(the actual return, direction, target close and session, plus each mode's prediction "
                     "and identity); a recorded actual is never rewritten.")
        lines += ['', 'prospective-scores.json gives the accuracy, balanced accuracy, per-class counts, precision and '
                  'Wilson intervals by model identity, market and horizon. Each ledger records the actual checkpoint. '
                  'The two modes share draws while identities coincide.']
        for group, m in scores['live']['groups'].items():
            if m['samples']:
                ref = normal['confirmation']['candidate'][group]['accuracy']
                lines.append(f"- {group} live accuracy differs from the frozen candidate confirmation-period accuracy "
                             f"by {100*(m['accuracy']-ref):+.1f} percentage points ({m['samples']} scored).")
    else:
        lines.append('Prospective capture and scoring are pending.')
    lines += ['', '## 6. Production verdict', '',
              f"The chronological boundary is {record['confirm_from']}. Only targets ending before it can select a variant. "
              'Confirmation requires the entire target interval to start on or after it.']
    if not counts['selection']:
        lines += ['', 'Every saved target falls inside the reserved four weeks. The confirmation-period measurements '
                  'therefore duplicate the retrospective measurements. No highest-ranked variant has an independent '
                  'out-of-sample confirmation. The unchanged production rule is the forward control.']
    lines += ['', 'Comparisons below use the confirmation cohort. Each pair gives balanced accuracy / mean up/down precision.', '',
              '| Group | Model | Rule | Model | Always flat | Persistence | Beats both on both measures |',
              '|---|---|---|---:|---:|---:|---|']
    for model, groups in record['verdicts'].items():
        for group, decision in groups.items():
            v = decision['comparison_variant']
            f = floors[v]['confirmation'][group]
            m = variants[v]['splits']['confirmation'][model][group]
            def pair(metric):
                return f"{pct(metric['balanced_accuracy'])} / {pct(metric['up_down_precision'])}"
            lines.append(f"| {group} | {model} | {v} | {pair(m)} | {pair(f['always_flat'])} | "
                         f"{pair(f['persistence'])} | {'yes' if all(decision['beats_on_confirmation'].values()) else 'no'} |")
    lines += ['', 'Keep the production band and orientation. Direction is measurable. Improved model skill has yet '
              'to be demonstrated. Choosing a winner here risks fitting shared price moves and rewarding a change '
              'in the prevalence of flat labels. The active checkpoint can also change during forward collection.', '']
    atomic_text(folder/'summary.md', '\n'.join(lines))
