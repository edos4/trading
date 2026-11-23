"""Paired analyses of saved Kronos forecasts, including the flat class."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from statistics import NormalDist

import numpy as np

from core.kronos_confirm import classify, sideways_band_pct
from core.kronos_direction import classification_metrics
from core.kronos_weekly_eval import DIRECTION_SCORING
from learn.kronos_direction_dataset import LABELS

MODELS = ('base', 'candidate')
GROUPS = ('us_1d', 'us_3d', 'ph_1d', 'ph_3d')
INVERSE = {'up': 'down', 'down': 'up', 'flat': 'flat'}


@dataclass(frozen=True)
class Variant:
    name: str
    family: str
    value: float = 0.

    @property
    def scoring(self) -> str:
        if self.name in ('normal', 'shift_+0', 'scale_1'):
            return DIRECTION_SCORING
        return f'experiment5-{self.name}-v1'

    def band_pct(self, row: dict) -> float:
        saved = row.get('sideways_band_return')
        if not isinstance(saved, (int, float)) or not math.isfinite(saved) or saved <= 0:
            raise ValueError('Direction scoring requires a finite positive sideways band')
        if self.family == 'scale':
            return sideways_band_pct(row['atr_pct'], k=0.35 * self.value)
        if self.family == 'shift':
            return min(3., max(0.25, saved * 100 + self.value))
        return saved * 100

    def labels(self, row: dict, model: str) -> tuple[str, str, float]:
        band = self.band_pct(row)
        forecast = row[model]['forecast_return']
        if self.family == 'bias':
            forecast += self.value / 100
        predicted = classify(forecast, band)
        if self.family == 'invert':
            predicted = INVERSE[predicted]
        return classify(row['actual_return'], band), predicted, band


NORMAL = Variant('normal', 'normal')
VARIANTS = (NORMAL, Variant('inverse', 'invert'),
            *(Variant(f'shift_{d:+d}', 'shift', d) for d in range(-3, 4)),
            *(Variant(f'bias_{d:+d}', 'bias', d) for d in (-3, -2, -1, 1, 2, 3)),
            *(Variant(f'scale_{m:g}', 'scale', m) for m in (.5, .75, 1, 1.5, 2)))


def wilson(hits: int, total: int) -> list[float] | None:
    if not total:
        return None
    z = NormalDist().inv_cdf(.975)
    p = hits / total
    center = p + z*z / (2*total)
    radius = z * math.sqrt(p*(1-p)/total + z*z/(4*total*total))
    divisor = 1 + z*z/total
    return [max(0., (center-radius)/divisor), min(1., (center+radius)/divisor)]


def metrics(actual: list[str], predicted: list[str]) -> dict:
    if not actual:
        return dict(samples=0, accuracy=None, balanced_accuracy=None, macro_f1=None,
                    up_down_precision=None, classes={k: dict(precision=None, recall=None,
                    f1=None, support=0, predicted=0) for k in LABELS},
                    confusion={k: dict.fromkeys(LABELS, 0) for k in LABELS},
                    flat_fraction=None, actual_flat_fraction=None, accuracy_ci95=None)
    result = classification_metrics(np.array([LABELS.index(k) for k in actual]),
                                    np.array([LABELS.index(k) for k in predicted]))
    hits = sum(result['confusion'][k][k] for k in LABELS)
    result.update(accuracy_ci95=wilson(hits, len(actual)), flat_fraction=predicted.count('flat')/len(actual),
                  actual_flat_fraction=actual.count('flat')/len(actual))
    for k, stats in result['classes'].items():
        stats['precision_ci95'] = wilson(result['confusion'][k][k], stats['predicted'])
        stats['recall_ci95'] = wilson(result['confusion'][k][k], stats['support'])
    return result


def paired_test(normal: list[bool], variant: list[bool]) -> dict:
    counts = Counter(zip(normal, variant, strict=True))
    lost, gained = counts[True, False], counts[False, True]
    discordant = lost + gained
    tail = sum(math.comb(discordant, i) for i in range(min(lost, gained) + 1))
    return dict(both_correct=counts[True, True], normal_only=lost, variant_only=gained,
                both_incorrect=counts[False, False],
                mcnemar_exact_p=min(1., 2 * tail / (1 << discordant)) if normal else None)


def usable(row: dict) -> bool:
    return all(row[m]['valid'] and not row[m]['abstained'] for m in MODELS)


def analyze_group(rows: list[dict], variant: Variant, model: str) -> tuple[dict, dict]:
    cohort = [r for r in rows if usable(r)]
    triples = [variant.labels(r, model) for r in cohort]
    actual = [a for a, _, _ in triples]
    predicted = [p for _, p, _ in triples]
    bands = [b for _, _, b in triples]
    normal = [NORMAL.labels(r, model)[:2] for r in cohort]
    result = metrics(actual, predicted)
    result.update(windows=len(rows), symbols=len({r['symbol'] for r in cohort}),
                  invalid=sum(not r[model]['valid'] and not r[model]['abstained'] for r in rows),
                  abstained=sum(bool(r[model]['abstained']) for r in rows),
                  excluded_by_pairing=len(rows)-len(cohort),
                  band_pp=dict(zip(('min', 'q25', 'median', 'q75', 'max'),
                                   np.percentile(bands, [0, 25, 50, 75, 100]).tolist())) if bands else None,
                  paired_vs_normal=paired_test([a == p for a, p in normal],
                                               [a == p for a, p in zip(actual, predicted)]))
    if variant.family == 'invert':
        c = Counter(normal)
        algebraic = c['up', 'down'] + c['down', 'up'] + c['flat', 'flat']
        if algebraic != sum(a == p for a, p in zip(actual, predicted)):
            raise AssertionError('Confusion matrix inversion disagrees with row inversion')
        result['inverse_correct_from_confusion'] = algebraic
    # Majority is an in-sample reference (the same definition as summary.json).
    majority = max(LABELS, key=actual.count) if actual else None
    persistence = [classify(r['past_return'], b) for r, b in zip(cohort, bands)]
    baselines = dict(always_flat=metrics(actual, ['flat']*len(actual)),
                     majority_class=majority, majority=metrics(actual, [majority]*len(actual)),
                     persistence=metrics(actual, persistence))
    return result, baselines


def analyses(rows: list[dict], confirm_from: str) -> tuple[dict, dict, dict]:
    variants, baselines, verdicts = {}, {}, {}
    for variant in VARIANTS:
        variants[variant.name] = dict(family=variant.family, value=variant.value,
                                      direction_scoring=variant.scoring, splits={})
        baselines[variant.name] = {}
        for split in ('retrospective', 'selection', 'confirmation'):
            # Assign by the complete target interval; straddlers remain in the full cohort.
            subset = [r for r in rows if split == 'retrospective'
                      or (split == 'selection' and r['label_target_date'] < confirm_from)
                      or (split == 'confirmation' and r['first_target_date'] >= confirm_from)]
            results = {m: {} for m in MODELS}
            floors = {}
            for group in GROUPS:
                group_rows = [r for r in subset if f"{r['market']}_{r['horizon']}d" == group]
                for model in MODELS:
                    results[model][group], floors[group] = analyze_group(group_rows, variant, model)
            variants[variant.name]['splits'][split] = results
            baselines[variant.name][split] = floors
    for model in MODELS:
        verdicts[model] = {}
        for group in GROUPS:
            def best(split):
                eligible = [name for name, report in variants.items()
                            if report['splits'][split][model][group]['samples']]
                return max(eligible, key=lambda name: tuple(
                    variants[name]['splits'][split][model][group][k]
                    for k in ('balanced_accuracy', 'macro_f1', 'up_down_precision'))) if eligible else None

            selected = best('selection')
            diagnostic = best('retrospective')
            confirmed = variants[selected or 'normal']['splits']['confirmation'][model][group]
            normal = variants['normal']['splits']['confirmation'][model][group]
            floors = baselines[selected or 'normal']['confirmation'][group]
            beats = {name: all(confirmed[k] > floors[name][k] for k in ('balanced_accuracy', 'up_down_precision'))
                     if confirmed['samples'] else None for name in ('always_flat', 'persistence')}
            verdicts[model][group] = dict(descriptive_best=diagnostic, selected=selected,
                beats_on_confirmation=beats, comparison_variant=selected or 'normal',
                survives=bool(confirmed['samples'] and confirmed['balanced_accuracy'] > normal['balanced_accuracy']
                              and all(beats.values())) if selected else None)
    return variants, baselines, verdicts
