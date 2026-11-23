"""Frozen forward decisions for Experiment 5. All times are real exchange times."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd

from core.kronos_confirm import atr_pct_from_frame, classify, sideways_band_pct
from core.kronos_direction_study import GROUPS, metrics
from core.kronos_eval import _prep_3d_frame, load_predictor
from core.kronos_input import InsufficientHistory, prepare_context
from core.kronos_provenance import checkpoint_provenance
from core.kronos_weekly import atomic_text, write_json
from core.kronos_weekly_eval import DIRECTION_SCORING, _credible_return, _seed_predictor
from core.market import get_market, is_us_holiday
from learn.kronos_weekly_dataset import expected_session, file_hash, is_session
from scripts.kronos_confirm_worker import _prep_1d_frame, _seed, load_symbol_df

FIRST = date(2026, 11, 20)
MODES = ('live', 'pinned')
LEDGERS = dict(live='prospective-predictions.jsonl', pinned='prospective-pinned.jsonl')
OUTCOMES = 'prospective-outcomes.jsonl'
ACTIVE = Path.home() / 'Kronos/finetuned'


def next_sessions(market: str, anchor: date, count: int) -> list[date]:
    sessions = []
    while len(sessions) < count:
        anchor += timedelta(days=1)
        if is_session(anchor, market):
            sessions.append(anchor)
    return sessions


def latest_closed(market: str, now: datetime) -> date:
    local = now.astimezone(ZoneInfo(get_market(market).session_tz))
    day = local.date()
    close = time(15) if market == 'ph' else time(16)
    if market == 'us' and day.month == 11 and day.weekday() == 4 and is_us_holiday(day-timedelta(days=1)):
        close = time(13)
    end = day + timedelta(days=1) if local.time() >= close else day
    return expected_session(end, market)


def capture_anchor(market: str, now: datetime) -> date:
    anchor = latest_closed(market, now)
    following = next_sessions(market, anchor, 1)[0]
    opening = datetime.combine(following, time(9, 30), ZoneInfo(get_market(market).session_tz))
    if now >= opening or anchor < FIRST:
        raise ValueError(f'{market} is outside the after-close, before-next-open capture window')
    return anchor


def identity(root: Path, run_id: str) -> dict:
    proof = checkpoint_provenance(root, None, required=True)
    components = json.loads((root/'selection_manifest.json').read_bytes())['components']
    return dict(run_id=run_id, manifest_sha256=proof['manifest_sha256'],
                checkpoint_sha256={k: v['model.safetensors'] for k, v in components.items()})


def implementation_hash() -> str:
    # Bind the numerical decisions without tying a frozen policy to web/report formatting.
    from core.kronos_direction import classification_metrics
    from core.kronos_eval import with_amount
    from indicators._math import wilder_atr
    functions = (next_sessions, latest_closed, capture_anchor, is_session, expected_session,
                 prepare_context, with_amount, _prep_1d_frame, _prep_3d_frame, _seed, _seed_predictor,
                 _credible_return, forecast, atr_pct_from_frame, wilder_atr, sideways_band_pct,
                 classify, settle, classification_metrics)
    return hashlib.sha256('\n'.join(inspect.getsource(f) for f in functions).encode()).hexdigest()


def freeze(folder: Path) -> None:
    if (folder/'policy.sha256').exists():
        load_policy(folder)
        return
    if any((folder/name).exists() and (folder/name).stat().st_size for name in LEDGERS.values()):
        raise ValueError('Existing predictions require their original policy')
    now = datetime.now(timezone.utc)
    if any(capture_anchor(m, now) != FIRST for m in ('us', 'ph')):
        raise ValueError('First forecast period already started or first anchor unavailable')
    verified = json.loads((folder/'verification.json').read_bytes())
    if not verified['metrics_match'] or file_hash(folder/'rows.jsonl') != verified['row_set_sha256']:
        raise ValueError('Study rows or reference metrics failed verification')
    symbols = defaultdict(set)
    with (folder/'rows.jsonl').open() as stream:
        for line in stream:
            row = json.loads(line)
            symbols[row['market']].add(row['symbol'])
    root = ACTIVE.resolve(strict=True)
    pinned = identity(root, root.name)
    # Weekly promotion prunes the previous release. Retain a private verified CPU inference copy.
    dest = folder/'pinned-checkpoint'
    if not dest.exists():
        with TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp)/'checkpoint'
            staged.mkdir()
            shutil.copyfile(root/'selection_manifest.json', staged/'selection_manifest.json')
            for component in ('predictor', 'tokenizer'):
                shutil.copytree(root/component/'best_model', staged/component/'best_model')
            if identity(staged, root.name) != pinned:
                raise ValueError('Pinned checkpoint copy differs')
            staged.rename(dest)
    if identity(dest, root.name) != pinned:
        raise ValueError('Pinned checkpoint differs from freeze-time release')
    policy = dict(experiment_id=5, frozen_at=now.isoformat(), first_as_of=FIRST.isoformat(),
        first_target='2026-11-23', modes=list(MODES), primary_mode='live', initial_live=pinned, pinned=pinned,
        live_identity='resolved and verified active weekly release at capture', model='Kronos fine-tuned',
        rule='normal', band=dict(k=.35, min_pp=.25, max_pp=3., atr_period=14),
        forecast_bias_pp=0, scoring=DIRECTION_SCORING, classify='core.kronos_confirm.classify',
        target='next and third stored exchange sessions after anchor; frozen anchor close and band',
        horizon_sessions=[1, 3], universe={m:sorted(v) for m,v in symbols.items()},
        universe_source='all symbols from the frozen paired study, including abstentions',
        symbol_cap_per_market=verified['per_market_symbol_cap'], row_set_sha256=verified['row_set_sha256'],
        device='cpu', lookback=400, samples=3, temperature=1., top_p=.9, seed=42,
        forecast='mean credible terminal return; weekly 1d/3d seeds; future exchange session timestamps',
        implementation_sha256=implementation_hash())
    write_json(folder/'policy.json', policy)
    atomic_text(folder/'policy.sha256', file_hash(folder/'policy.json')+'\n')
    for name in LEDGERS.values():
        (folder/name).touch(exist_ok=True)


def load_policy(folder: Path) -> tuple[dict, str]:
    raw = (folder/'policy.json').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != (folder/'policy.sha256').read_text().strip():
        raise ValueError('Frozen policy hash differs')
    policy = json.loads(raw)
    if policy['implementation_sha256'] != implementation_hash():
        raise ValueError('Frozen scoring or inference implementation differs')
    return policy, digest


def key(row: dict) -> tuple:
    return tuple(row[k] for k in ('market', 'symbol', 'as_of', 'horizon_sessions'))


def ledger(folder: Path, mode: str, digest: str) -> dict:
    rows = {}
    with (folder/LEDGERS[mode]).open() as stream:
        for line in stream:
            row = json.loads(line)
            if row['policy_sha256'] != digest or row['mode'] != mode or key(row) in rows:
                raise ValueError(f'{mode} ledger contains duplicate or foreign predictions')
            rows[key(row)] = row
    return rows


def append_row(folder: Path, mode: str, row: dict) -> None:
    with (folder/LEDGERS[mode]).open('ab', buffering=0) as stream:
        stream.write((json.dumps(row, sort_keys=True, allow_nan=False)+'\n').encode())
        os.fsync(stream.fileno())


def forecast(predictor, frame: pd.DataFrame | None, market: str, symbol: str, anchor: date,
             targets: list[date], policy: dict) -> dict:
    result = dict(direction=None, forecast_return=None, anchor_close=None, flat_band_return=None,
                  probabilities=None, credible_samples=0, validation_status='unavailable')
    if frame is None or frame.empty or frame.index[-1].date() != anchor:
        return dict(result, reason='No stored bar for the closed anchor session')
    price = float(frame.close.iloc[-1])
    if not math.isfinite(price) or price <= 0:
        return dict(result, reason='Invalid anchor close')
    band = sideways_band_pct(atr_pct_from_frame(frame.tail(policy['lookback']), price), **{
        'k': policy['band']['k'], 'min_pct': policy['band']['min_pp'], 'max_pct': policy['band']['max_pp']})
    result.update(anchor_close=price, flat_band_return=band/100)
    h = len(targets)
    try:
        prep = (_prep_1d_frame if h == 1 else _prep_3d_frame)(frame, policy['lookback'])
    except InsufficientHistory as exc:
        return dict(result, reason=str(exc))
    if prep is None:
        return dict(result, reason='Context rejected by weekly forecast preparation')
    x, stamps, _, _, _ = prep
    future = pd.Series(pd.to_datetime(targets))
    returns = []
    for i in range(policy['samples']):
        if h == 1:
            import torch
            torch.random.default_generator.manual_seed(_seed(symbol, anchor.isoformat(), i))
        else:
            _seed_predictor(predictor, f"{policy['seed']}:{market}:{symbol}:{anchor.toordinal()}:3d:{i}")
        predicted = predictor.predict(df=x, x_timestamp=stamps, y_timestamp=future, pred_len=h,
                                      T=policy['temperature'], top_p=policy['top_p'], sample_count=1, verbose=False)
        if len(predicted) != h:
            raise ValueError('Incomplete model forecast')
        value = _credible_return(float(predicted.close.iloc[-1]), price)
        if value is not None:
            returns.append(round(value, 6) if h == 1 else value)
    if not returns:
        return dict(result, validation_status='abstained', reason='No credible draw')
    value = sum(returns)/len(returns)
    return dict(result, direction=classify(value, band), forecast_return=value, credible_samples=len(returns),
                validation_status='pending_target')


def session_frame(symbol: str, market: str, end: date) -> pd.DataFrame | None:
    try:
        frame = load_symbol_df(symbol, end.isoformat(), market)
    except InsufficientHistory:
        return None
    # Listings can print outside the exchange calendar. Only valid sessions count.
    return frame.loc[[is_session(stamp.date(), market) and stamp.date() <= end for stamp in frame.index]]


def capture(folder: Path, markets: list[str]) -> None:
    import torch
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    policy, digest = load_policy(folder)
    previous = {mode:ledger(folder, mode, digest) for mode in MODES}
    models = {}
    for market in markets:
        anchor = capture_anchor(market, datetime.now(timezone.utc))
        targets = next_sessions(market, anchor, max(policy['horizon_sessions']))
        active = ACTIVE.resolve(strict=True)
        live_id = identity(active, active.name)
        pinned = policy['pinned']
        pinned_path = folder/'pinned-checkpoint'
        if identity(pinned_path, pinned['run_id']) != pinned:
            raise ValueError('Pinned model identity changed')
        roots = {'live': (active, live_id), 'pinned': (pinned_path, pinned)}
        for symbol in policy['universe'][market]:
            frame = None
            for h in policy['horizon_sessions']:
                k = (market, symbol, anchor.isoformat(), h)
                for mode in MODES:
                    if k in previous[mode]:
                        continue
                    root, ident = roots[mode]
                    other_mode = 'pinned' if mode == 'live' else 'live'
                    other = previous[other_mode].get(k)
                    if other and other['identity'] == ident:
                        row = dict(other, mode=mode)
                    else:
                        version = ident['manifest_sha256']
                        if version not in models:
                            predictor, _ = load_predictor('cpu', use_finetuned=True, model_root=root)
                            predictor.model.eval()
                            predictor.tokenizer.eval()
                            models[version] = predictor
                        if frame is None:
                            frame = session_frame(symbol, market, anchor)
                        with torch.inference_mode():
                            values = forecast(models[version], frame, market, symbol, anchor, targets[:h], policy)
                        row = dict(**values, mode=mode, identity=ident, version=version, policy_sha256=digest,
                                   model=policy['model'], symbol=symbol, market=market, as_of=anchor.isoformat(),
                                   horizon_sessions=h, target_sessions=[d.isoformat() for d in targets[:h]],
                                   issued_at=datetime.now(timezone.utc).isoformat(), scoring=policy['scoring'])
                    if capture_anchor(market, datetime.now(timezone.utc)) != anchor:
                        raise ValueError('Capture crossed a market session boundary')
                    if mode == 'live' and ACTIVE.resolve(strict=True) != active:
                        raise ValueError('Active release changed during capture; retry outstanding rows')
                    append_row(folder, mode, row)
                    previous[mode][k] = row


def settle(row: dict, frame: pd.DataFrame, closed: date) -> dict | None:
    eligible = frame.loc[[row['as_of'] < stamp.date().isoformat() <= closed.isoformat()
                          and is_session(stamp.date(), row['market']) for stamp in frame.index]]
    h = row['horizon_sessions']
    if len(eligible) < h:
        return None
    close = float(eligible.close.iloc[h-1])
    if not math.isfinite(close) or close <= 0:
        raise ValueError('Invalid stored target close')
    actual = close/row['anchor_close'] - 1
    return dict(actual_return=actual, actual_direction=classify(actual, row['flat_band_return']*100),
                target_close=close, target_session=eligible.index[h-1].date().isoformat())


def outcome_fields(record: dict) -> dict:
    """The settled fields the score snapshot has always carried."""
    return {name: record[name] for name in ('actual_return', 'actual_direction',
                                            'target_close', 'target_session')}


def load_outcomes(folder: Path) -> dict[str, dict]:
    """Recorded actuals, keyed by row token. Append-only: a key is written once.

    First observation wins, so a bar revision after settlement cannot silently
    rewrite an actual the live test has already recorded.
    """
    records: dict[str, dict] = {}
    path = folder/OUTCOMES
    if not path.exists():
        return records
    with path.open() as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            if record['key'] in records:
                raise ValueError('Outcome ledger contains duplicate keys')
            records[record['key']] = record
    return records


def append_outcome(folder: Path, record: dict) -> None:
    with (folder/OUTCOMES).open('ab', buffering=0) as stream:
        stream.write((json.dumps(record, sort_keys=True, allow_nan=False)+'\n').encode())
        os.fsync(stream.fileno())


def outcome_row(key: tuple, rows: dict[str, dict], outcome: dict, digest: str) -> dict:
    """One durable record per settled window: the actual, and what each mode said."""
    market, symbol, as_of, horizon = key
    first = next(iter(rows.values()))
    predictions = {mode: {name: row.get(name) for name in
                          ('direction', 'forecast_return', 'flat_band_return', 'identity', 'policy_sha256')}
                   for mode, row in rows.items()}
    return dict(key=json.dumps(list(key), separators=(',', ':')), market=market, symbol=symbol,
                as_of=as_of, horizon_sessions=horizon, scoring=first.get('scoring'),
                policy_sha256=digest, anchor_close=first.get('anchor_close'),
                flat_band_return=first.get('flat_band_return'), predictions=predictions,
                settled_at=datetime.now(timezone.utc).isoformat(), **outcome)


def score(folder: Path) -> dict:
    _, digest = load_policy(folder)
    path = folder/'prospective-scores.json'
    previous = json.loads(path.read_bytes()) if path.exists() else {}
    if previous and previous['policy_sha256'] != digest:
        raise ValueError('Forward scores belong to a different policy')
    recorded = load_outcomes(folder)
    (folder/OUTCOMES).touch(exist_ok=True)
    now = datetime.now(timezone.utc)
    report = dict(policy_sha256=digest, checked_at=now.isoformat())
    frames = {}
    rowsets = {mode: ledger(folder, mode, digest) for mode in MODES}
    # Recorded actuals are the source of truth; the snapshot's own copy only
    # covers keys settled before the outcome ledger existed.
    outcomes = {token: outcome_fields(record) for token, record in recorded.items()}
    for mode in MODES:
        for token, value in (previous.get(mode, {}).get('outcomes') or {}).items():
            outcomes.setdefault(token, value)
    settled = {}
    for mode in MODES:
        rows = rowsets[mode]
        tokens = {json.dumps(list(k), separators=(',', ':')) for k in rows}
        pairs, groups, versions = [], defaultdict(list), defaultdict(lambda: defaultdict(list))
        coverage = defaultdict(Counter)
        unavailable = 0
        for k, row in rows.items():
            market, symbol, as_of, h = k
            version = row['identity']['run_id'] + '/' + row['version']
            group = f'{market}_{h}d'
            counter = coverage[version, group]
            counter['rows'] += 1
            if row['direction'] is None:
                unavailable += 1
                counter['unavailable'] += 1
                continue
            token = json.dumps(k, separators=(',', ':'))
            closed = latest_closed(market, now)
            if token not in outcomes and row['target_sessions'][-1] <= closed.isoformat():
                if (market, symbol) not in frames:
                    frames[market,symbol] = session_frame(symbol, market, closed)
                frame = frames[market,symbol]
                outcome = settle(row, frame, closed) if frame is not None else None
                if outcome:
                    outcomes[token] = outcome
                    settled[token] = k
            if token in outcomes:
                pair = (outcomes[token]['actual_direction'], row['direction'])
                pairs.append(pair)
                groups[group].append(pair)
                versions[version][group].append(pair)
        def measure(items):
            return metrics([a for a, _ in items], [p for _, p in items])
        by_identity = {}
        for (v, g), counter in coverage.items():
            result = measure(versions[v][g])
            by_identity.setdefault(v, {})[g] = dict(result, **counter,
                pending=counter['rows']-counter['unavailable']-result['samples'])
        report[mode] = dict(rows=len(rows), scored=len(pairs), unavailable=unavailable,
                            pending=len(rows)-unavailable-len(pairs), accuracy=measure(pairs)['accuracy'],
                            groups={g:measure(groups[g]) for g in GROUPS}, by_identity=by_identity,
                            outcomes={token: value for token, value in outcomes.items() if token in tokens})
    for token, k in settled.items():
        append_outcome(folder, outcome_row(k, {m: rowsets[m][k] for m in MODES if k in rowsets[m]},
                                           outcomes[token], digest))
    write_json(path, report)
    from core.kronos_study_report import render_summary
    render_summary(folder)
    return report
