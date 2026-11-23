"""
web/kronos.py — GPU forecast bridge for the web UI's Kronos tab.

The app venv (``.venv``) is deliberately torch-free, so the model only resolves
inside the isolated ``.venv-kronos`` venv. This module shells out to
``scripts/kronos_web_forecast.py`` there, one run at a time (two model loads on
a 16 GB GPU must not overlap), and returns the parsed JSON payload. One run
handles every requested symbol — each model is loaded once and reused — so a
long comma-separated symbol list still costs just the two loads.
"""

from __future__ import annotations

from core.kronos_process import (
    KronosBusy,
    KronosError,
    KronosUnavailable,
    ROOT,
    available as _available,
    run_worker,
)

FORECAST_SCRIPT = ROOT / "scripts" / "kronos_web_forecast.py"

MAX_DAYS = 60
MAX_SYMBOLS = 100
TIMEOUT_S = 900
OUTCOME_LEDGER = "prospective-outcomes.jsonl"
SETTLED_SHOWN = 40


def available() -> bool:
    return _available(FORECAST_SCRIPT)


def top_symbols(n: int) -> list[str]:
    """Top ``n`` NASDAQ names by dollar volume (cached screener query).

    Backs the tab's "Top X NASDAQ" mode so the browser never talks to the
    screener itself. Returns fewer rows if the market has fewer names.
    """
    from core.market import US
    from data.tv_client import TVClient

    rows = TVClient.fetch_top_symbols_with_exchanges_cached(
        int(n), US.tv_screener, order_by="Value.Traded", exchange=US.tv_exchange,
    )
    return [sym for sym, _exchange in rows][: int(n)]


def forecast(symbols: list[str], days: int, as_of: str | None = None) -> dict:
    """Run base + fine-tuned forecasts for every symbol; return the JSON payload.

    ``as_of`` (YYYY-MM-DD) truncates history to that date so a past anchor can
    be forecast without using later bars. Raises KronosUnavailable / KronosBusy
    / KronosError.
    """
    args = ["--symbols", *symbols, "--days", str(int(days))]
    if as_of:
        args += ["--as-of", str(as_of)]
    return run_worker(
        FORECAST_SCRIPT,
        args,
        timeout_s=TIMEOUT_S,
        label="web",
    )


# Earlier numbered panels were retired. Each registered study has one official
# artifact directory; a scratch replay must never supersede its forward ledger.
EXPERIMENT_RUNS = {5: ROOT / 'runs/kronos-direction-study-2026-11-21'}


def settled_windows(folder, limit: int = SETTLED_SHOWN) -> tuple[list[dict], int]:
    """The newest recorded actuals and how many the ledger holds in total.

    ``prospective-outcomes.jsonl`` is append-only, so this is the experiment's
    own record of what each prediction resolved to — not a recomputation.
    """
    import json

    path = folder / OUTCOME_LEDGER
    if not path.is_file():
        return [], 0
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return list(reversed(records[-limit:])), len(records)


def experiment(experiment_id: int, *, detail: bool = False) -> dict | None:
    """Read the published study, the last forward score snapshot and the actuals."""
    import json

    folder = EXPERIMENT_RUNS.get(experiment_id)
    if folder is None or not (folder / 'experiment.json').is_file():
        return None

    def read(name):
        return json.loads((folder / name).read_bytes())

    record = read('experiment.json')
    groups = {g: {model: {k: record['groups'][model][g][k]
                          for k in ('samples', 'accuracy', 'balanced_accuracy', 'flat_fraction')}
                  for model in ('base', 'candidate')} for g in record['groups']['base']}
    scores = read('prospective-scores.json') if (folder / 'prospective-scores.json').exists() else {}
    forward = {mode: {k: value for k, value in scores[mode].items() if k != 'outcomes'}
               for mode in ('live', 'pinned') if mode in scores}
    settled, settled_count = settled_windows(folder)
    result = {k: record[k] for k in ('id', 'title', 'run_date', 'verdict', 'confirm_from', 'split_counts')}
    result.update(groups=groups, prospective=forward, scored_at=scores.get('checked_at'),
                  policy_sha256=scores.get('policy_sha256'),
                  settled=settled, settled_count=settled_count, outcome_ledger=OUTCOME_LEDGER)
    if detail:
        result.update(verdicts=record['verdicts'], verification=read('verification.json'),
                      variants=read('variants.json'), baselines=read('baselines.json'),
                      policy=read('policy.json') if (folder / 'policy.json').exists() else None)
    return result


def experiments() -> list[dict]:
    return [report for key in EXPERIMENT_RUNS if (report := experiment(key)) is not None]
