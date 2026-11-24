# 15-Minute Bars Ingestion (Alpaca)

Populate **5 years** of 15-minute OHLCV bars for every US symbol into the
`bars_15m` table of `stocks_history`, and keep them current with a weekday cron.

## Source & limits

| Item | Detail |
|------|--------|
| Provider | Alpaca Markets Historical Bars API (`/v2/stocks/bars`) |
| Timeframe | `15Min` |
| Plan | Basic (free): 200 requests/min, SIP history since 2016 |
| Delay | Latest 15 minutes restricted; `_DATA_DELAY` keeps forming bars out |
| Session | Extended hours 04:00–20:00 ET (~64 bars/session) |
| Coverage | US only — Alpaca has no PSE data, so `market == "ph"` is skipped |
| Page size | 10 000 data points per page; 15m produces ~4× the bars of 1Hour |

## Schema

```sql
CREATE TABLE bars_15m (
    symbol   TEXT NOT NULL,
    ts       BIGINT NOT NULL,
    bar_date DATE NOT NULL,
    open     DOUBLE PRECISION NOT NULL,
    high     DOUBLE PRECISION NOT NULL,
    low      DOUBLE PRECISION NOT NULL,
    close    DOUBLE PRECISION NOT NULL,
    volume   BIGINT NOT NULL,
    PRIMARY KEY (symbol, ts)
);
CREATE INDEX bars_15m_bar_date_idx ON bars_15m (bar_date);
```

`ts` is the bar-open Unix time; `bar_date` is derived in `America/New_York`.
`symbols.last_15m_bar_ts` tracks the resume point (guarded ALTER, monotonic
`GREATEST`). Existing rows are authoritative: inserts use `ON CONFLICT DO NOTHING`.

## Updater — `data/update_15m.py`

Modelled on `data/update_hourly.py`, changing only the bar duration:

- Request `end` = `floor(now − 15 min, 15m) − 1 s`, so a forming candle is never
  stored (a partial row could never be corrected with `DO NOTHING`).
- Target session is "today" once its first bar is readable, else the last
  closed session.
- Resume start is bar-granular: `last_ts − 15 min`, so a tail fill refetches one
  bar instead of a whole day.
- Backfill window for symbols with no rows: `today − 5 years`.
- Batched (25 symbols) + paginated, `ThreadPoolExecutor` (8 workers), one
  transaction per batch. Only a full, error-free pass advances the stamp.

Run it:

```bash
.venv/bin/python main.py --update-15m
```

## Chunked, resumable backfill

`run_update` skips symbols already covering the target session and resumes from
`last_ts − 15 min`. No checkpoint file — repeated invocations progress the
backfill:

```bash
.venv/bin/python main.py --update-15m --update-15m-limit 200   # repeat
.venv/bin/python main.py --update-15m                          # sweep the rest
```

**Measure page-bound throughput first.** The hourly pipeline empirically pages
~200 data points per request regardless of `limit`; 15m yields 4× the bars per
session, so expect a materially slower backfill. Check with a single-symbol
`--update-15m-limit 1` run and `SELECT count(*)` before the full sweep.

### Sizing

64 bars/session × ~252 sessions/yr × 5 yr ≈ 80k bars/symbol. Across ~17k US
symbols this reaches the low billions of rows. Check free disk before a sweep;
if it does not fit, chunk the window (lower the `_BACKFILL_DAYS` constant) or run
in `--update-15m-limit` slices.

## Schedule

`data/update_15m_cron.py` self-installs a marked crontab block (own markers,
lock and log, so it coexists with `--update-db` and `--update-hourly`):

```cron
# --- stocks_history-15m-bars BEGIN ---
TZ=America/New_York
*/15 * * * 1-6 flock -n -E 0 <repo>/logs/bars-15m.lock sh -c 'mkdir -p <repo>/logs && cd <repo> && <python> -m data.update_15m_cron >> <repo>/logs/bars_15m.log 2>&1'
# --- stocks_history-15m-bars END ---
```

vixie cron ignores `CRON_TZ`, so the ET window (04:00–21:00, Mon–Fri) is applied
by `_is_due()` inside the process rather than as an hour range in the cron line.
The schedule is Mon–**Sat** server-local because this host is 13h ahead of ET:
ET Friday's 11:00–21:00 window is Saturday 00:00–10:00 Asia/Manila, where a
Mon–Fri server-local schedule has no tick at all (the same reason
`update_cron.py` schedules `1-6`). `_is_due()` still rejects weekend ticks.
The installer runs at web start via
`data/ensure_history.py::ensure_freshness_and_cron()` (gated on
`local_history_backfill_enabled()`, same as the daily cron).

## Verification

```bash
.venv/bin/python -m pytest -q tests/test_15m_window.py data/test_update_cron.py \
  data/test_history_stamp.py tests/test_hourly_window.py
```

Live smoke:

```bash
.venv/bin/python main.py --update-15m --update-15m-limit 2
psql stocks_history -c "SELECT symbol, count(*), min(bar_date), max(bar_date) FROM bars_15m GROUP BY symbol"
```
