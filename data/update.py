"""
data/update.py — daily incremental update of the stock-history database.

`python main.py --update-db` (run after market close) keeps daily_bars current
by fetching every symbol whose DB last bar is still older than the last
trading day — Yahoo v8 chart (US) and PSE Edge (PH). Unbounded: all stale
symbols are fetched, no cap. `--update-db-fetch-limit N` can cap it;
`--update-db-no-fetch` skips the network pass.

Idempotent: the primary key (symbol, ts) makes re-runs no-ops.

Every fetching pass also updates `logs/stocks_history_attempts.json` (per
market: the session, how many retry passes it took, and how many bars the last
pass inserted). `data/update_cron.is_due()` reads it, so a pass that inserted
nothing is what ends an evening's polling — not the median stamp reaching the
session, which can happen while a throttled provider still owes us hundreds of
fetchable symbols.

Cron (vixie cron ignores CRON_TZ; poll + NY gate — see data/update_cron.py):
    TZ=America/New_York
    */15 * * * 1-6  flock -n -E 0 logs/update-db.lock sh -c \
        'cd <repo> && .venv/bin/python -m data.update_cron >> logs/db_update.log 2>&1'

Web start installs that crontab if missing and writes
logs/stocks_history_updated.txt after a successful pass.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from tqdm import tqdm

from data import db
from utils.logger import log

# Yahoo chart fetches; 8 keeps the 17k-symbol pass under ~1h without hammering.
_FETCH_WORKERS = 3
# A symbol that returned no bar for the session is retried only every Nth pass:
# the provider publishes its illiquid tail hours later, and re-walking the same
# misses every pass is what made one full pass take ~2h15m.
_MISS_RETRY_EVERY = 4
_MISSES_NAME = "provider_misses.json"


def _misses_path() -> Path:
    return Path(__file__).resolve().parent.parent / "logs" / _MISSES_NAME


def _load_misses() -> dict:
    try:
        return json.loads(_misses_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_misses(state: dict) -> None:
    """Best-effort write; a cache failure must never break ingestion."""
    try:
        path = _misses_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _last_trading_date(now: datetime | None = None, market: str = "us") -> date:
    """Most recent *closed* cash session for `market` (US 16:00 ET, PSE 15:00 PHT)."""
    from core.history_maintenance import closed_sessions

    return closed_sessions(now)[market]


def _target_ts(market: str, now: datetime | None = None) -> int:
    last = _last_trading_date(now, market)
    tz = ZoneInfo("Asia/Manila" if market == "ph" else "America/New_York")
    return int(datetime(last.year, last.month, last.day, tzinfo=tz).timestamp())


def _candles_to_rows(candles) -> list[tuple]:
    rows: dict[int, tuple] = {}
    for c in candles:
        if getattr(c, "timestamp", None) is None:
            continue
        ts = int(c.timestamp.timestamp())
        rows[ts] = (ts, float(c.open), float(c.high), float(c.low),
                    float(c.close), int(float(c.volume)))
    return [rows[ts] for ts in sorted(rows)]


def _fetch_symbol(conn, symbol: str, market: str, *, fill_all: bool = False) -> int:
    candles = []
    market = (market or "us").lower()
    end = _last_trading_date(market=market)
    if market == "ph":
        from data.pse_edge import fetch_daily, fetch_daily_chunked

        from datetime import timedelta
        candles = fetch_daily_chunked(symbol, end=end) if fill_all else fetch_daily(symbol, start=end-timedelta(days=800), end=end)
    elif fill_all:
        from data.tv_client import fetch_yahoo_daily_max

        candles = fetch_yahoo_daily_max(symbol)
    else:
        from data.tv_client import TVClient

        tv = TVClient(screener="america", exchange="NASDAQ")
        candles = tv._fetch_history_chart(symbol, "1d", live=True)

    from core.history_maintenance import merge_provider_rows, valid_ohlcv
    closed = [c for c in candles if c.timestamp is not None
              and db.bar_date_from_ts(int(c.timestamp.timestamp()), market) <= end
              and valid_ohlcv((c.open,c.high,c.low,c.close,c.volume))]
    rows = _candles_to_rows(closed)
    if not rows:
        return 0
    start = min(db.bar_date_from_ts(row[0], market) for row in rows)
    result = merge_provider_rows(conn, symbol, market, rows, start, end)
    return result['inserted_sessions']


def _fetch_fallback(
    conn, symbols, *, fetch_limit: int | None
) -> tuple[int, int, dict[str, int]]:
    stale = []
    targets = {market: _target_ts(market) for market in ("us", "ph")}
    for s in symbols:
        market = (s.get("market") or "us").lower()
        target_ts = targets[market]
        if (s["last_bar_ts"] or 0) < target_ts:
            stale.append(s)
    stale.sort(key=lambda s: s["last_bar_ts"] or 0, reverse=True)

    session_key = ",".join(f"{m}:{int(targets[m])}" for m in ("us", "ph"))
    cache = _load_misses()
    if cache.get("session") == session_key:
        passes = int(cache.get("passes", 0)) + 1
        misses = cache.get("misses") or {}
    else:
        passes, misses = 1, {}
    if misses and passes % _MISS_RETRY_EVERY != 0:
        before = len(stale)
        stale = [
            s for s in stale
            if s["symbol"] not in set(misses.get((s.get("market") or "us").lower(), ()))
        ]
        skipped = before - len(stale)
        if skipped:
            log.info(
                f"update | pass {passes}: skipped {skipped} symbol(s) already missed "
                f"this session by the provider"
            )

    to_fetch = stale if fetch_limit is None else stale[:fetch_limit]

    if not to_fetch:
        return 0, 0, {}

    cap_note = f" (capped to {len(to_fetch)})" if fetch_limit else ""
    log.info(f"update | fetch fallback: {len(to_fetch)} stale symbol(s){cap_note} "
             f"(per-market last close, workers={_FETCH_WORKERS})")
    fetched, new_bars = 0, 0
    inserted_by_market: dict[str, int] = {}

    def _one(sym: dict) -> int:
        own = db.get_conn()
        try:
            n = _fetch_symbol(own, sym["symbol"], sym["market"] or "us")
            own.commit()
            return n
        except Exception as exc:
            own.rollback()
            log.warning(f"update | fetch failed for {sym['symbol']}: {exc}")
            return 0
        finally:
            own.close()

    workers = max(1, min(_FETCH_WORKERS, len(to_fetch)))
    zero: list[tuple[str, str]] = []
    filled: list[tuple[str, str]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_one, sym): sym for sym in to_fetch}
        for fut in tqdm(as_completed(futs), total=len(futs), desc="Fetch fallback", unit="symbol"):
            sym = futs[fut]
            market = (sym.get("market") or "us").lower()
            try:
                n = fut.result()
            except Exception as exc:
                log.warning(f"update | fetch failed for {sym['symbol']}: {exc}")
                n = 0
            if n:
                fetched += 1
                new_bars += n
                inserted_by_market[market] = inserted_by_market.get(market, 0) + n
                filled.append((market, sym["symbol"]))
            else:
                zero.append((market, sym["symbol"]))
    merged = {m: set(misses.get(m, ())) for m in ("us", "ph")}
    for market, symbol in zero:
        merged[market].add(symbol)
    for market, symbol in filled:
        merged[market].discard(symbol)
    _save_misses({
        "session": session_key,
        "passes": passes,
        "misses": {m: sorted(v) for m, v in merged.items()},
    })
    conn.commit()
    return fetched, new_bars, inserted_by_market


def run_update(
    *,
    fetch: bool = True,
    fetch_limit: int | None = None,
) -> None:
    conn = db.get_conn()
    try:
        db.ensure_schema(conn)
        symbols = db.all_symbols(conn)
        # Release the read transaction before the network pass: an open SELECT
        # holds ACCESS SHARE on symbols and blocks schema changes in other runs.
        conn.commit()
        if not symbols:
            log.error("update | database is empty — no symbols in stocks_history")
            return

        n_fetch = fetch_bars = 0
        inserted_by_market: dict[str, int] = {}
        if fetch:
            n_fetch, fetch_bars, inserted_by_market = _fetch_fallback(
                conn, symbols, fetch_limit=fetch_limit
            )

        log.info(
            f"update | fetch: {n_fetch} symbol(s), {fetch_bars} new bar(s)"
        )
        try:
            from data.history_stamp import record_attempt, write_stamp

            last = {
                market: _last_trading_date(market=market)
                for market in ("us", "ph")
            }
            medians = {
                "us": db.median_last_bar_date(conn, market="us"),
                "ph": db.median_last_bar_date(conn, market="ph"),
            }
            for market, median in medians.items():
                if median is None:
                    continue
                write_stamp(median, market=market)
                log.info(f"update | wrote {market.upper()} last-update stamp {median}")
                if not fetch or fetch_limit:
                    # A no-fetch or capped pass says nothing about provider
                    # progress, so it must not spend the retry budget the cron
                    # polls against (that would cancel the evening's retries).
                    continue
                state = record_attempt(
                    last[market],
                    inserted_by_market.get(market, 0),
                    covered=median >= last[market],
                    market=market,
                )
                log.info(
                    f"update | {market} session {state.session}: retry pass "
                    f"{state.passes}, {state.inserted} bar(s) inserted"
                )
            if medians["us"] is None and medians["ph"] is None:
                median = db.median_last_bar_date(conn)
                if median is not None:
                    write_stamp(median)
                    log.info(f"update | wrote last-update stamp {median}")
        except Exception:
            log.exception("update | failed to write last-update stamp")
    finally:
        conn.close()
