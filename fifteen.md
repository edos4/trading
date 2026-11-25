# 15-Minute Bars Ingestion (Alpaca)

Plan only — no code changes yet.

## Goal

Store 15-minute OHLCV bars for every US symbol we already track, from
**5 years back to the present**, and keep them current with a weekday cron.

Alpaca serves SIP history from 2016, so the 5-year floor is one constant to
widen later.

Pattern it on the existing daily-bars pipeline:
`main.py` flag → `data/update_*.py::run_update` → `data/db.py` COPY/upsert,
wrapped by a `data/*_cron.py` module that self-installs a marked crontab block.

**Scope decisions (confirmed):**
- Extended hours, 04:00–20:00 ET → ~64 bars/session. Matches `hourly_bars`.
- US only. Alpaca has no PSE coverage; `market == "ph"` is skipped, as
  `update_hourly.py:349` already does.
- No new infra: no message queue, no partitioning, no new dependency.

---

## Design summary

The Alpaca client is timeframe-agnostic everywhere except one literal
(`_TIMEFRAME = "1Hour"`, `data/alpaca_client.py:28`). The `hourly_bars` DDL is
also bar-agnostic — `PRIMARY KEY (symbol, ts)` plus a derived `bar_date`. So the
work is: parameterize the timeframe, add a sibling table, and port the hourly
updater to a 15-minute bar duration.

Do **not** overload `hourly_bars` with 15m rows. The PK would not collide, but
per-symbol coverage (`max(ts)`) and the resume path would mix granularities and
silently break both pipelines.

---

## Changes

### 1. `data/alpaca_client.py` — parameterize the timeframe

Add a `timeframe` kwarg to `fetch_bars`, defaulting to the existing constant so
the hourly path is byte-identical:

```python
def fetch_bars(self, symbols, *, start, end, adjustment="raw",
               timeframe: str = _TIMEFRAME) -> ...
```

and use `"timeframe": timeframe` in `params` (currently line 190).

Validate against `{"1Hour", "15Min"}` and raise `ValueError` otherwise — the
value lands in a query string, so a whitelist beats pass-through.

Keep `_PAGE_LIMIT = 10_000` (data points, not bars). Update the module
docstring (line 4–7) which says "1-hour bars".

### 2. `data/db.py` — `bars_15m` table + parameterized intraday helpers

Add to `_SCHEMA_SQL` (next to `hourly_bars`, `db.py:55-67`) the identical shape —
same columns, same derived-from-`ts` `bar_date`, no bar-size assumption:

```sql
CREATE TABLE IF NOT EXISTS bars_15m ( ... same 8 columns ..., PRIMARY KEY (symbol, ts) );
CREATE INDEX IF NOT EXISTS bars_15m_bar_date_idx ON bars_15m (bar_date);
```

Add nullable `last_15m_bar_ts BIGINT` to `symbols` using the **guarded** ALTER
pattern already at `db.py:200-209` (an unconditional ALTER takes ACCESS EXCLUSIVE
and stalls the daily updater's symbol read — see the comment there).

Then generalize the six hourly helpers instead of copy-pasting SQL. Introduce a
whitelist and a `timeframe` parameter defaulting to `"1h"`, so every existing
caller is unchanged:

```python
_INTRADAY_TABLES = {"1h": "hourly_bars", "15m": "bars_15m"}
```

Convert, keeping current signatures compatible:
- `create_hourly_staging(conn, *, timeframe="1h")` — temp table `_stage_{tf}`,
  so one connection can stage both granularities.
- `copy_hourly_bars(conn, symbol, rows, *, timeframe="1h")`
- `flush_hourly_stage(conn, *, market="us", timeframe="1h")` → inserted count.
  Keep `ON CONFLICT DO NOTHING` (existing rows win).
- `hourly_coverage(conn, *, timeframe="1h")` → `FROM {table}`.
- `set_last_hourly_bar_ts(conn, symbol, ts, *, timeframe="1h")` → writes
  `last_15m_bar_ts` when `timeframe == "15m"`. Keep `GREATEST` monotonicity.
- Add `load_15m_ohlcv_rows(...)` as a thin wrapper over the same read helper the
  hourly loader uses (`db.py:486`), or parameterize `load_hourly_ohlcv_rows`
  with `timeframe="1h"`. Ship it because the daily pattern always ships its
  reader.

Reject unknown `_INTRADAY_TABLES` keys with `ValueError`. Never `format()` a
table name from unchecked input.

### 3. `data/update_15m.py` — new updater (port of `update_hourly.py`)

Copy the structure of `data/update_hourly.py` (517 lines) and change the bar
duration. Reuse verbatim: credentials check, `ensure_schema` → `all_symbols` →
coverage → `conn.commit()` before the network pass, `AlpacaClient` construction,
`fetch_assets` for name mapping + OTC filtering, `_fetch_batch` with 400-bisect,
one transaction per batch with its own `get_conn()`, `ThreadPoolExecutor`.

Replace these hourly assumptions:

| Where | Hourly | 15-minute |
|---|---|---|
| `_complete_end` (`:77`) | `replace(minute=0) - 1s` | floor to `minute - minute % 15`, then `- 1s` |
| `_target_session` (`:83`) | first bar readable at 05:15 | same `_FIRST_BAR_HOUR = 4`, 15m granularity |
| `_expected_last_open` (`:141`) | `- timedelta(hours=1)` | `- timedelta(minutes=15)` |
| resume start (`:358,:367`) | `bar_date - 1 day` | `last_ts - timedelta(minutes=15)` — bar-granular, so a tail fill refetches one bar, not 96 |
| backfill window (`:112`) | `stamp - 4y` | `date.today() - timedelta(days=365*5)` |
| `fetch_bars` call | default | `timeframe="15Min"` |
| `db.*` calls | defaults | `timeframe="15m"` |
| stamp (`:50`) | `hourly_bars_updated.txt` | `bars_15m_updated.txt` |
| progress (`:239`) | `docs/hourly_bars_progress.md` | `docs/bars_15m_progress.md` |
| tqdm label (`:430`) | `"Fetch hourly"` | `"Fetch 15m"` |

Keep `_DATA_DELAY = timedelta(minutes=15)` — it is Alpaca's SIP publication
delay, not a bar-size constant. With 15m bars the newest readable bar always
trails wall clock by 15–30 min; that is expected and must not be "fixed" by
storing a forming bar (`DO NOTHING` cannot repair a partial row later).

Keep `_FIRST_BAR_HOUR = 4` / `_FINAL_BAR_HOUR = 19` (extended hours, confirmed).

Signature: `run_update(*, fetch_limit: int | None = None) -> None`, same
`fetch_limit` semantics as hourly, so chunked backfill works identically.

### 4. `data/update_15m_cron.py` — new cron installer

Mirror `data/update_cron.py`. Reuse its generic machinery rather than duplicating
it — `merge_crontab`, `_crontab_list`, `_crontab_set` (`merge_crontab` is already
pure and tested).

Own markers so both jobs coexist in one crontab:

```python
MARKER_BEGIN = "# --- stocks_history-15m-bars BEGIN ---"
MARKER_END   = "# --- stocks_history-15m-bars END ---"
CRON_SCHEDULE = "*/15 * * * 1-5"
```

`managed_block(...)` follows the established shape exactly — `flock -n -E 0`,
`mkdir -p logs && cd <repo>`, own lock and log:

```cron
# --- stocks_history-15m-bars BEGIN ---
TZ=America/New_York
*/15 * * * 1-5 flock -n -E 0 <repo>/logs/bars-15m.lock sh -c 'mkdir -p <repo>/logs && cd <repo> && <python> -m data.update_15m_cron >> <repo>/logs/bars_15m.log 2>&1'
# --- stocks_history-15m-bars END ---
```

Add a small `_is_due()` NY gate (mirroring `is_due` at `update_cron.py:33`) that
returns True only 04:00–21:00 ET, Mon–Fri. Required, not cosmetic: vixie cron
ignores `CRON_TZ`, so an hour range in the cron line would fire in server-local
time and drift with DST. `*/15` plus a Python gate is the pattern the repo
already chose.

`main()` = gate, then `run_update()`; `__main__` → `SystemExit(main())`.

### 5. `main.py` — CLI flags

Mirror the hourly pair (`main.py:791-801`, dispatch `869-873`):

```python
parser.add_argument("--update-15m", action="store_true",
    help="Fetch 15-minute OHLCV bars via Alpaca for all stale US symbols. "
         "Free Basic plan: 200 req/min, batched and paginated. Unbounded.")
parser.add_argument("--update-15m-limit", type=int, default=None, metavar="N",
    help="With --update-15m, cap the fetch to the top N stale symbols")
```

Dispatch immediately after the `--update-hourly` block:

```python
if args.update_15m:
    from data.update_15m import run_update as run_15m
    run_15m(fetch_limit=args.update_15m_limit)
    return
```

### 6. Startup cron install

Follow the daily path: `data/ensure_history.py::ensure_freshness_and_cron()`
(`:170-173`) already calls `ensure_weekday_update_cron()` inside a try/except.
Add a sibling `ensure_15m_cron()` call in the same style, plus one import beside
line 19. Reached from `web/app.py::run()` → `start_web_history_backfill()`,
gated on `local_history_backfill_enabled()` — laptops and remote-history hosts
skip it, same as daily.

### 7. Config — reuse, do not add

Reuse `hourly_fetch_batch_size` (25) and `hourly_fetch_workers` (8). If a
separate knob is ever needed, add `m15_*` in the same `config.py:284-301` block
with a `field_validator` matching `_clamp_hourly_*` (`:502-515`). Not now.

### 8. Housekeeping

- `.gitignore` — add `logs/bars_15m.log`, `logs/bars-15m.lock`,
  `logs/bars_15m_updated.txt(.tmp)`, `docs/bars_15m_progress.md`, next to the
  existing hourly entries at `.gitignore:16-31`.
- `docs/15m_bars.md` — new doc mirroring `docs/hourly_bars.md`: source, limits,
  schedule, backfill procedure, row/disk estimates.
- `AGENTS.md` command list — add `--update-15m`.

---

## Backfill procedure (chunked, resumable)

`run_update` skips any symbol whose newest 15m bar already covers the target
session, and resumes from `last_ts - 15min`. So the backfill is repeated
invocations — no checkpoint file, no new state:

```bash
.venv/bin/python main.py --update-15m --update-15m-limit 200   # repeat
.venv/bin/python main.py --update-15m                          # sweep the rest
```

**Verify page math on one symbol before committing to a full sweep.** The hourly
doc records an empirically observed page of ~200 data points at `1Hour`
regardless of `limit=10000` (`docs/hourly_bars.md:111-113,183`). 15m produces 4x
the bars per symbol per session, so expect a page-bound backfill materially
slower than hourly. Measure with a single-symbol `--limit 1` run and a
`SELECT count(*)` before launching the sweep.

Sizing to sanity-check against disk: 64 bars/session × ~252 sessions/yr × 5 yr
≈ 80k bars/symbol; ~17k US symbols → low billions of rows. Check free space
first; if it does not fit, chunk the date window instead (raise
`--update-15m-limit`, or lower the 5-year constant in one place).

---

## Verification

1. Unit: `tests/test_15m_window.py` mirroring `tests/test_hourly_window.py` —
   parametrize the same weekday sweep and assert
   `newest + timedelta(minutes=15) <= now - _DATA_DELAY` (the existing test's
   `timedelta(hours=1)` at `:70` is the literal to swap), plus
   `_session_end(MONDAY, 11, 20) == 10:59:59`-style boundary cases floored to 15m.
2. Existing suites unchanged: `data/test_update_cron.py`,
   `data/test_history_stamp.py`, `data/test_ohlcv_store.py`,
   `tests/test_hourly_window.py` — proves the `timeframe="1h"` defaults did not
   regress the hourly path.
3. Crontab: assert the 15m block inserts into an empty crontab, is idempotent on
   re-run, preserves the existing `stocks_history-update-db` block, and contains
   `flock -n -E 0` and no `CRON_TZ`.
4. Live smoke: `python main.py --update-15m --update-15m-limit 2`, then
   `SELECT symbol, count(*), min(bar_date), max(bar_date) FROM bars_15m GROUP BY symbol`
   and confirm `hourly_bars` row counts are untouched.
5. Gate: call `_is_due()` with pins at 03:59 / 04:00 / 20:59 / 21:00 ET and a
   weekend.

```bash
.venv/bin/python -m pytest -q tests/test_15m_window.py data/test_update_cron.py \
  data/test_history_stamp.py tests/test_hourly_window.py
```
