"""Exact Experiment 5 scoring and prospective ledger contracts."""
from __future__ import annotations

from datetime import date, datetime
import json
from unittest.mock import patch

import pandas as pd
import pytest

from core.kronos_direction_study import NORMAL, VARIANTS, analyze_group, wilson
from core.kronos_study_forward import (append_row, capture_anchor, latest_closed, ledger,
                                       load_policy, next_sessions, settle)
from learn.kronos_weekly_dataset import file_hash

RULES = {v.name: v for v in VARIANTS}


def row(actual, predicted, **extra):
    model = dict(valid=True, abstained=False, forecast_return=predicted)
    return dict(actual_return=actual, past_return=actual, sideways_band_return=.01,
                symbol='A', base=model.copy(), candidate=model.copy(), atr_pct=1/.35, **extra)


def test_inversion_and_paired_discordance_keep_flats_and_coverage():
    rows = [row(.02, .02), row(-.02, -.02), row(.02, -.02), row(0., 0.), row(0., .02)]
    invalid, abstained = row(.02, -.02), row(.02, -.02)
    invalid['candidate']['valid'] = False
    abstained['base']['abstained'] = True
    for model in ('base', 'candidate'):
        result, floors = analyze_group(rows + [invalid, abstained], RULES['inverse'], model)
        assert result['windows'] == 7 and result['samples'] == 5
        assert result['accuracy'] == 2/5 and result['inverse_correct_from_confusion'] == 2
        assert result['paired_vs_normal'] == dict(both_correct=1, normal_only=2, variant_only=1,
                                                   both_incorrect=1, mcnemar_exact_p=1)
        assert result['classes']['flat']['recall'] == .5
        assert result['flat_fraction'] == .2 and floors['always_flat']['accuracy'] == .4
        assert floors['persistence']['balanced_accuracy'] == 1
        assert result['accuracy_ci95'] == pytest.approx([.1176207742, .7692757187])
    assert NORMAL.labels(row(.01, -.01), 'base')[:2] == ('up', 'down')
    assert RULES['inverse'].labels(row(.01, 0.), 'base')[1] == 'flat'
    assert wilson(0, 0) is None


def test_exact_two_sided_p_with_no_normal_only_and_four_inverse_only():
    result, _ = analyze_group([row(.02, -.02)] * 4, RULES['inverse'], 'candidate')
    assert result['paired_vs_normal']['mcnemar_exact_p'] == .125


@pytest.mark.parametrize('rule,expected', [
    ('shift_+1', ('flat', 'down', 2.0)), ('shift_-3', ('up', 'down', .25)),
    ('shift_+3', ('flat', 'flat', 3.0)), ('bias_+2', ('up', 'flat', 1.0)),
    ('bias_+3', ('up', 'up', 1.0)), ('bias_-2', ('up', 'down', 1.0)),
    ('scale_0.5', ('up', 'down', .5)), ('scale_2', ('flat', 'down', 2.0))])
def test_bands_and_offsets_on_both_sides(rule, expected):
    assert RULES[rule].labels(row(.015, -.02), 'candidate') == expected


def test_multiplier_uses_unclamped_atr():
    r = row(.02, .02)
    r.update(sideways_band_return=.03, atr_pct=20.)
    assert RULES['scale_0.5'].labels(r, 'base') == ('flat', 'flat', 3.)


@pytest.mark.parametrize('band', [None, 0, float('nan'), float('inf'), -1.])
def test_all_rules_require_the_saved_positive_band(band):
    r = row(0., 0.)
    r['sideways_band_return'] = band
    for variant in VARIANTS:
        with pytest.raises(ValueError, match='positive sideways band'):
            variant.labels(r, 'base')


def test_closed_sessions_and_no_late_capture():
    d = date.fromisoformat
    assert next_sessions('us', d('2026-11-20'), 3) == list(map(d, ['2026-11-23','2026-11-24','2026-11-25']))
    assert next_sessions('us', d('2026-11-24'), 3) == list(map(d, ['2026-11-25','2026-11-27','2026-11-30']))
    for stamp, expected in [('2026-11-27T12:59:00-05:00', '2026-11-25'),
                            ('2026-11-27T13:00:00-05:00', '2026-11-27')]:
        assert latest_closed('us', datetime.fromisoformat(stamp)) == d(expected)
    with pytest.raises(ValueError, match='capture window'):
        capture_anchor('ph', datetime.fromisoformat('2026-11-23T10:00:00+08:00'))


def test_score_the_third_stored_session_with_frozen_anchor_and_band():
    frame = pd.DataFrame({'close':[102., 900., 95., 101.]},
                         index=pd.to_datetime(['2026-11-25','2026-11-26','2026-11-27','2026-12-01']))
    row = dict(market='us', as_of='2026-11-24', horizon_sessions=3, anchor_close=100., flat_band_return=.01)
    assert settle(row, frame, date(2026, 11, 30)) is None
    outcome = settle(row, frame, date(2026, 12, 1))
    assert outcome['target_session'] == '2026-12-01' and outcome['actual_direction'] == 'up'


def test_forward_ledger_checks_policy_and_rejects_duplicate_identity(tmp_path):
    row = dict(market='ph', symbol='SM.PS', as_of='2026-11-20', horizon_sessions=1, mode='live', policy_sha256='a')
    append_row(tmp_path, 'live', row)
    assert len(ledger(tmp_path, 'live', 'a')) == 1
    with pytest.raises(ValueError):
        ledger(tmp_path, 'live', 'b')
    append_row(tmp_path, 'live', row)
    with pytest.raises(ValueError):
        ledger(tmp_path, 'live', 'a')
    path = tmp_path/'policy.json'
    path.write_text(json.dumps({'implementation_sha256':'a'}))
    (tmp_path/'policy.sha256').write_text(file_hash(path))
    with patch('core.kronos_study_forward.implementation_hash', return_value='a'):
        assert load_policy(tmp_path)[0]['implementation_sha256'] == 'a'
    path.write_text('{}')
    with pytest.raises(ValueError, match='policy hash'):
        load_policy(tmp_path)


def test_forward_retries_and_model_swap_preserve_the_first_rows(tmp_path, monkeypatch):
    from contextlib import nullcontext
    import sys
    from types import SimpleNamespace
    from core import kronos_study_forward as forward

    first = {'run_id': 'first', 'manifest_sha256': 'aaa'}
    second = {'run_id': 'second', 'manifest_sha256': 'bbb'}
    for name in forward.LEDGERS.values():
        (tmp_path/name).touch()
    for name in ('first', 'second'):
        (tmp_path/name).mkdir()
    active = tmp_path/'active'
    active.symlink_to(tmp_path/'first')
    monkeypatch.setattr(forward, 'ACTIVE', active)
    monkeypatch.setattr(forward, 'identity', lambda path, run_id: first if run_id == 'first' else second)
    policy = dict(pinned=first, universe={'us':['AAA']}, horizon_sessions=[1, 3], model='Kronos', scoring='production')
    monkeypatch.setattr(forward, 'load_policy', lambda folder: (policy, 'policy hash'))
    anchor = date(2026, 11, 20)
    monkeypatch.setattr(forward, 'capture_anchor', lambda market, now: anchor)
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(set_num_threads=lambda n: None, inference_mode=nullcontext))
    component = SimpleNamespace(eval=lambda: None)
    predictor = SimpleNamespace(model=component, tokenizer=component)
    monkeypatch.setattr(forward, 'load_predictor', lambda *a, **kw: (predictor, 'cpu'))
    monkeypatch.setattr(forward, 'session_frame', lambda *a: pd.DataFrame())
    calls = []
    def forecast(model, frame, market, symbol, as_of, targets, settings):
        calls.append((as_of, len(targets)))
        return dict(direction='up', anchor_close=100., flat_band_return=.01)
    monkeypatch.setattr(forward, 'forecast', forecast)

    forward.capture(tmp_path, ['us'])
    files = [tmp_path/name for name in forward.LEDGERS.values()]
    original = [p.read_bytes() for p in files]
    forward.capture(tmp_path, ['us'])
    assert [p.read_bytes() for p in files] == original
    assert len(calls) == 2
    active.unlink()
    active.symlink_to(tmp_path/'second')
    anchor = date(2026, 11, 30)
    forward.capture(tmp_path, ['us'])
    assert all(p.read_bytes().startswith(before) for p, before in zip(files, original))
    assert len(calls) == 6
    assert [json.loads(p.read_text().splitlines()[-1])['identity'] for p in files] == [second, first]

    monkeypatch.setattr(forward, 'latest_closed', lambda market, now: date(2026, 11, 24))
    settled = pd.DataFrame({'close':[101., 90.]}, index=pd.to_datetime(['2026-11-23', '2026-11-24']))
    monkeypatch.setattr(forward, 'session_frame', lambda *a: settled)
    monkeypatch.setattr('core.kronos_study_report.render_summary', lambda folder: None)
    scores = forward.score(tmp_path)
    assert scores['live']['rows'] == 4 and scores['live']['scored'] == 1
    assert scores['live']['by_identity']['first/aaa']['us_1d']['accuracy'] == 1.
    assert scores['live']['by_identity']['second/bbb']['us_1d']['samples'] == 0
    lines = (tmp_path/'prospective-outcomes.jsonl').read_text().strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record['key'] == '["us","AAA","2026-11-20",1]' and record['actual_direction'] == 'up'
    assert record['target_close'] == 101. and record['predictions']['pinned']['identity'] == first
    settled.iloc[0, 0] = 90.
    assert forward.score(tmp_path)['live']['outcomes'] == scores['live']['outcomes']
    assert (tmp_path/'prospective-outcomes.jsonl').read_text() == '\n'.join(lines)+'\n'


def test_outcome_ledger_records_each_settled_window_once(tmp_path):
    from core import kronos_study_forward as forward

    outcome = dict(actual_return=.02, actual_direction='up', target_close=102.,
                   target_session='2026-11-23')
    rows = {mode: dict(direction='up', forecast_return=.01, flat_band_return=.005,
                       identity={'run_id':'r', 'manifest_sha256':'m'}, policy_sha256='p',
                       scoring='atr-up-down-flat-v1', anchor_close=100.) for mode in ('live','pinned')}
    record = forward.outcome_row(('us','AAA','2026-11-20',1), rows, outcome, 'p')
    forward.append_outcome(tmp_path, record)
    loaded = forward.load_outcomes(tmp_path)
    assert list(loaded) == [record['key']]
    assert loaded[record['key']]['actual_direction'] == 'up'
    assert loaded[record['key']]['predictions']['pinned']['forecast_return'] == .01
    assert loaded[record['key']]['predictions']['live']['policy_sha256'] == 'p'
    forward.append_outcome(tmp_path, record)
    with pytest.raises(ValueError, match='duplicate keys'):
        forward.load_outcomes(tmp_path)
