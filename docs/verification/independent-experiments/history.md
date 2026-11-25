# Independent experiment history verification

November 25, 2026. The configured history route is the local PostgreSQL owner. The existing `data.db.load_15m_ohlcv_rows` reader uses bar-open Unix timestamps and New York dates. A read-only count found zero SPY rows in both the local daily and 15-minute tables. The table contains A (Agilent Technologies), so A exercises the positive path.

- `read_quarters("A", "us", date(2025, 11, 26), date(2025, 11, 26), now=...)` returned all 26 regular-session bars and no gaps. The loader returned a daily reference for the same session. Aggregation produced six complete 1h bars and one complete 4h bar.
- On November 28, 2025, the 13:00 ET early close, the reader returned all 14 core bars from 16 raw rows. The earliest and latest raw opens were 09:00 and 13:00 ET. Aggregation produced three 1h bars and zero 4h bars. SPY correctly reported all 14 bars missing for that date.
- The cash session is the experiment’s shared daily/intraday convention. It starts at 09:30 ET and omits extended-hours prints and trailing fractional 1h/4h buckets. The calendar uses the repository’s market holiday rules and applies recurring US equity early closes. PH and remote histories lack an intraday reader on this path. [NYSE US equities calendars](https://www.nyse.com/trade/hours-calendars)

`.venv/bin/pytest -q core/test_independent_experiments.py` passed five tests for JSON round trip, network-free fixture invocation, cash hours, DST, aggregation, missing intervals, stream digests and cancellation fencing.
