"""
main.py - Entry point. Runs the market scanner, backtester, or GUI.

Usage:
    python main.py                                  # Live/paper scan mode
    python main.py --backtest --market ph            # PSE / PHP / long-only
    python main.py --paper --market ph               # PHP paper ledger (separate file)
    python main.py --backtest                       # Backtest all patterns (50 liquid symbols)
    python main.py --backtest 10                    # Backtest all patterns (10 symbols)
    python main.py --backtest --pattern double_top  # Test one pattern only
    python main.py --backtest --volume-gate         # Backtest with volume confirm gate ON
    python main.py --backtest 50 --volume-gate-compare  # A/B: gate OFF vs ON
    python main.py --paper                          # Paper trade top 50 liquid symbols (simulated fills)
    python main.py --paper --paper-reset            # ...starting from a fresh virtual account
    python main.py --paper --patterns-v2            # ...with the Patternsv2 detectors (UI's Patternsv2 box)
    python main.py --paper --symbols=500 --pattern-only --collect-first=4 \\
        --stream=01/05/2026 --duration-days=30 --export-trades-log=output_trades.json
                                                    # 500-name paper stream from 2026-01-05, 30 sessions,
                                                    # top-4 R:R, dump open+closed trades on exit
    python main.py --web                            # Launch the authenticated web UI (VPS)
                                                    # On start: connect to stocks_history and
                                                    # backfill missing/stale daily bars per symbol.
    python main.py --mcp                            # Run the MCP server (stdio) so an AI agent
                                                    # can operate the bot via the web UI API.
    python main.py --papertrade-stream              # Serve historical bars (33ai /api/history) for paper trading when markets are closed
    python main.py --papertrade-stream --papertrade-stream-start 2025-01-02  # Replay from a specific date
    python main.py --check-db                        # Verify US + PH freshness
    python main.py --update-db                       # Daily incremental update: Yahoo/PSE fetch for stale symbols
    python main.py --ingest-pse                      # Seed local stocks_history from PSE Edge (TICKER.PS)
    python main.py --export-pse /tmp/pse_dump        # COPY PH rows for 33ai import
    python main.py --import-pse /tmp/pse_dump        # Load PH dump (refuses non-.PS / non-ph)
    python scripts/compare_patterns.py              # Cross-pattern comparison (parallel)
    python scripts/compare_patterns.py -p 4         # Limit to 4 concurrent backtests

Prerequisites:
  - .env file filled in (copy from .env.example)
  - pip install -r requirements.txt
  - Scanner/backtester only: TWS or IB Gateway running locally
    (paper: 7497, live: 7496) - not required for --web/--backtest
"""

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from config import settings, disabled_pattern_names
from core.scanner import MarketScanner
from core.backtester import Backtester
from core.engine_defaults import ENGINE
from core.paper_ownership import exclusive_paper_run
from core.market import format_money, get_market
from core.paper_trader import (
    PaperAccount,
    days_held,
    r_multiple,
    resolve_stream_start,
    unrealized_pct,
)
from data.tv_client import TVClient
from utils.logger import log

# Bare `--collect-first` (no N) enables the mode with COLLECT_FIRST_TOP_N.
_COLLECT_FIRST_USE_DEFAULT = -1


def parse_stream_date(value: str) -> str:
    """Normalize a CLI stream date to YYYY-MM-DD.

    Accepts YYYY-MM-DD or US MM/DD/YYYY (also M/D/YYYY). Slash dates are
    month/day/year — `01/05/2026` is 5 January 2026, not 1 May.
    """
    raw = (value or "").strip()
    if not raw:
        raise argparse.ArgumentTypeError("empty stream date")
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(
        f"invalid stream date {value!r}; use MM/DD/YYYY or YYYY-MM-DD"
    )


def _resolve_n_symbols(
    args: argparse.Namespace,
    fallback: int | None = None,
    default: int = 50,
) -> int:
    if args.symbols is not None:
        return args.symbols
    if fallback is not None:
        return fallback
    return default


def _resolve_collect_first(
    args: argparse.Namespace,
) -> tuple[bool | None, int | None]:
    if args.collect_first is None:
        return None, args.collect_first_top_n
    top_n = args.collect_first_top_n
    if args.collect_first > 0:
        top_n = args.collect_first
    return True, top_n


def _effective_stream_start(
    account: PaperAccount,
    stream_start: str | None,
    market: str,
) -> str | None:
    """Resume a saved ledger's sim date when it is ahead of --stream."""
    effective, rewind = resolve_stream_start(account, stream_start, market)
    if rewind:
        account.clear_scan_clock()
        account.save()
    return effective


def _write_trades_log(
    path: str,
    account: PaperAccount,
    scan_stats: dict | None = None,
    *,
    run_settings: dict | None = None,
    status: str | None = None,
) -> None:
    from utils.trade_export import build_paper_account_export

    payload = build_paper_account_export(
        account, scan_stats=scan_stats, settings=run_settings, status=status,
    )
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    from core.pattern_edit_store import atomic_write
    atomic_write(out, json.dumps(payload, indent=2).encode('utf-8'))
    log.info(f"Paper | trades log written to {out}")


async def run_scanner(
    n_symbols: int = 50,
    *,
    volume_gate: bool | None = None,
    market: str | None = None,
    collect_first: bool | None = None,
    collect_first_top_n: int | None = None,
    kronos_gate_mode: str | None = None,
    kronos_gate_samples: int | None = None,
) -> None:
    os.makedirs("logs", exist_ok=True)
    os.makedirs("charts", exist_ok=True)

    profile = get_market(market)
    use_volume = (
        settings.volume_gate_enabled if volume_gate is None else volume_gate
    )

    log.info("=" * 60)
    log.info(f"  Trading Bot — mode: {settings.trading_mode.upper()}")
    log.info(f"  Market:     {profile.label} ({profile.currency})")
    log.info(f"  Scan every: {profile.scan_interval_seconds}s")
    log.info(f"  History:    {settings.tv_history_days} daily bars")
    log.info(f"  Vision:     {'ON' if settings.vision_confirmation_enabled else 'OFF'}")
    log.info(f"  Volume gate:{'ON' if use_volume else 'OFF'}")
    log.info(f"  Long-only:  {'YES' if profile.long_only else 'no'}")
    cf_on = settings.collect_first_enabled if collect_first is None else collect_first
    cf_n = (
        settings.collect_first_top_n
        if collect_first_top_n is None
        else max(1, int(collect_first_top_n))
    )
    log.info(
        f"  Collect-first:{'ON top-' + str(cf_n) if cf_on else 'OFF'}"
    )
    log.info(f"  IBKR:       disabled (commented out)")
    log.info("=" * 60)

    log.info(f"Fetching top {n_symbols} symbols from TradingView ({profile.tv_screener})...")
    symbol_rows = TVClient.fetch_universe(n_symbols, profile.id)
    if not symbol_rows:
        log.error("Failed to fetch symbols from TradingView — aborting")
        return
    symbols = [symbol for symbol, _exchange in symbol_rows]
    exchange_overrides = dict(symbol_rows)
    log.info(f"Watchlist:  {symbols}")

    if settings.is_live:
        log.warning("S LIVE TRADING MODE — real capital is at risk")

    scanner = MarketScanner(
        symbols=symbols,
        exchange_overrides=exchange_overrides,
        disabled_patterns=disabled_pattern_names(),
        volume_gate=use_volume,
        market=profile.id,
        collect_first=collect_first,
        collect_first_top_n=collect_first_top_n,
        kronos_gate_mode=kronos_gate_mode,
        kronos_gate_samples=kronos_gate_samples,
    )
    await scanner.run()


@exclusive_paper_run
async def run_paper(
    n_symbols: int = 50,
    reset: bool = False,
    *,
    volume_gate: bool | None = None,
    pattern_only: bool = False,
    patterns_v2: bool = False,
    market: str | None = None,
    collect_first: bool | None = None,
    collect_first_top_n: int | None = None,
    use_stream: bool = False,
    stream_start: str | None = None,
    export_trades_log: str | None = None,
    duration_days: int | None = None,
    kronos_gate_mode: str | None = None,
    kronos_gate_samples: int | None = None,
    paper_universe: str | None = None,
    stream_end: str | None = None,
    kronos_exit_mode: str | None = None,
) -> None:
    os.makedirs("logs", exist_ok=True)
    os.makedirs("charts", exist_ok=True)

    profile = get_market(market)
    if stream_end and (not use_stream or not stream_start or stream_end < stream_start):
        raise ValueError('--stream-end requires an explicit stream start no later than the end')
    frozen_rows=None
    universe_evidence={'selection':'present_day_screener','point_in_time':False,
                       'profitability_validation':'survivorship/liquidity selection bias remains'}
    if paper_universe:
        from core.replay_universe import load_replay_universe
        frozen_rows,universe_evidence=load_replay_universe(paper_universe,profile.id,stream_start,n_symbols)
    if reset and export_trades_log and Path(export_trades_log).exists():
        import shutil
        from uuid import uuid4
        previous=Path(export_trades_log)
        backup=previous.with_name(previous.name+'.'+uuid4().hex+'.bak')
        shutil.copy2(previous,backup)
        log.info(f'Paper | preserved previous export at {backup}')
    if reset and profile.paper_account_path.exists():
        profile.paper_account_path.unlink()
        log.info(f"Paper | {profile.id} account reset")
    if reset:
        from core.signal_log_store import reset_signal_log

        reset_signal_log(profile.id)
        log.info(f"Paper | {profile.id} signal log reset")

    account = PaperAccount.load(market=profile.id)
    use_volume = (
        settings.volume_gate_enabled if volume_gate is None else volume_gate
    )
    if pattern_only:
        # Pattern-only isolates the chart pattern: the volume gate defaults OFF
        # unless its flag is explicitly passed.
        if volume_gate is None:
            use_volume = False
    cf_on = settings.collect_first_enabled if collect_first is None else collect_first
    cf_n = (
        settings.collect_first_top_n
        if collect_first_top_n is None
        else max(1, int(collect_first_top_n))
    )
    effective_stream_start = (
        _effective_stream_start(account, stream_start, profile.id)
        if use_stream else None
    )
    scan_interval = (
        settings.papertrade_stream_interval_seconds
        if use_stream
        else profile.scan_interval_seconds
    )
    # The same filters the desk header shows, carried into --export-trades-log.
    from core.paper_books import paper_run_settings, paper_run_status

    run_settings = paper_run_settings(
        market=profile.id,
        n_symbols=n_symbols,
        use_stream=use_stream,
        interval_seconds=scan_interval,
        stream_start=effective_stream_start,
        volume_gate=use_volume,
        pattern_only=pattern_only,
        patterns_v2=patterns_v2,
        collect_first=cf_on,
        collect_first_top_n=cf_n,
        duration_days=duration_days,
        kronos_gate_mode=kronos_gate_mode or settings.kronos_gate_mode,
        kronos_gate_samples=kronos_gate_samples,
        kronos_exit_mode=kronos_exit_mode,
    )
    run_status = paper_run_status(run_settings)

    log.info("=" * 60)
    log.info("  Trading Bot — PAPER TRADING MODE (simulated fills, no broker)")
    log.info(f"  Market:     {profile.label} ({profile.currency})")
    log.info(f"  Symbols:    {n_symbols}")
    log.info(f"  Starting equity: {format_money(account.equity(), profile.id)}")
    if use_stream and scan_interval <= 0:
        log.info("  Scan pace:  scan-paced stream replay")
    else:
        log.info(f"  Scan every: {scan_interval}s")
    log.info(f"  Stream:     {effective_stream_start or ('ON' if use_stream else 'OFF')}")
    log.info(f"  Volume gate:{'ON' if use_volume else 'OFF'}")
    log.info(f"  DII gate:   {run_settings['dii_gate_mode'].upper()}")
    log.info(
        f"  Kronos entry:{run_settings['kronos_gate_mode'].upper()} "
        f"({run_settings['kronos_gate_samples']} samples)"
    )
    log.info(f"  Kronos exits:{run_settings['kronos_exit_mode'].upper()}")
    log.info(f"  Pattern-only:{'ON' if pattern_only else 'OFF'}")
    log.info(
        f"  Collect-first:{'ON top-' + str(cf_n) if cf_on else 'OFF'}"
    )
    log.info(
        f"  Duration:    {duration_days} market sessions"
        if duration_days is not None else "  Duration:    unlimited"
    )
    log.info(f"  Long-only:  {'YES' if profile.long_only and not pattern_only else 'no'}")
    log.info("=" * 60)

    scanner = None
    stream_book = None
    try:
        if use_stream:
            from core.paper_books import PaperBook
            from data.stream_client import StreamClient

            stream_book = PaperBook(profile.id)
            saved_sim = account.sim_now()
            resuming = False
            if saved_sim is not None and effective_stream_start:
                from zoneinfo import ZoneInfo

                saved_day = saved_sim.astimezone(
                    ZoneInfo(profile.session_tz)
                ).date().isoformat()
                resuming = effective_stream_start == saved_day
            error = stream_book._ensure_stream_server(
                start_date=effective_stream_start,
                resume=resuming,
            )
            if error:
                log.error(error)
                return
            data_feed = StreamClient()
            account.assume_session_open = True
            log.info(
                f"Fetching top {n_symbols} symbols from TradingView "
                f"(cached, {profile.tv_screener})..."
            )
            symbol_rows = frozen_rows or TVClient.fetch_universe_cached(n_symbols, profile.id)
        else:
            data_feed = None
            log.info(
                f"Fetching top {n_symbols} symbols from TradingView "
                f"({profile.tv_screener})..."
            )
            symbol_rows = TVClient.fetch_universe(n_symbols, profile.id)

        if not symbol_rows:
            log.error("Failed to fetch symbols from TradingView — aborting")
            return
        symbols = [symbol for symbol, _exchange in symbol_rows]
        exchange_overrides = dict(symbol_rows)
        log.info(f"Watchlist:  {symbols}")

        scanner = MarketScanner(
            symbols=symbols,
            exchange_overrides=exchange_overrides,
            paper_account=account,
            disabled_patterns=disabled_pattern_names(),
            data_feed=data_feed,
            scan_interval_seconds=scan_interval if use_stream else None,
            volume_gate=use_volume,
            pattern_only=pattern_only,
            patterns_v2=patterns_v2,
            market=profile.id,
            collect_first=collect_first,
            collect_first_top_n=collect_first_top_n,
            duration_days=duration_days,
            kronos_gate_mode=kronos_gate_mode,
            kronos_gate_samples=kronos_gate_samples,
            stream_end=stream_end,
            kronos_exit_mode=kronos_exit_mode,
        )
        account.run_manifest['universe']={**universe_evidence,'requested':n_symbols,'returned':len(symbols)}
        account.run_manifest['stream_end']=stream_end
        await scanner.run()
    finally:
        account.save()
        if (
            stream_book is not None
            and stream_book._stream_proc is not None
            and stream_book._stream_proc.poll() is None
        ):
            log.info(
                "Paper | leaving paper trade stream server up for the next Start"
            )
        if export_trades_log:
            stats = scanner.stats if scanner is not None else None
            try:
                _write_trades_log(
                    export_trades_log, account, stats,
                    run_settings=run_settings, status=(
                        'Stopped: ' + str(stats.get('termination_reason') or 'interrupted')
                        if stats else 'Stopped: startup did not complete'),
                )
            except OSError:
                log.exception(
                    f"Paper | failed to write trades log {export_trades_log}"
                )
        print()
        print(account.to_result().summary())
        open_rows = account.positions_snapshot()
        print(f"  Open positions:    {len(open_rows)}")
        print(f"  Equity:            {format_money(account.equity(), profile.id)}")
        print()

        if open_rows:
            print("  OPEN POSITIONS")
            print("-" * 85)
            for sym, p in open_rows:
                current = account.last_price(sym, p.entry_price)
                r = r_multiple(p, current)
                r_str = f"{r:+.2f}" if r is not None else "-"
                print(
                    f"  {p.entry_date.strftime('%Y-%m-%d %H:%M:%S')}  "
                    f"{p.action:5s} {sym:8s} entry={p.entry_price:.2f} current={current:.2f} "
                    f"unrl={unrealized_pct(p, current):+.2f}% R={r_str} "
                    f"days={days_held(p):.1f}  {p.pattern}"
                )
            print()

        if account.closed:
            print("  CLOSED TRADES")
            print("-" * 85)
            for t in sorted(account.closed, key=lambda t: t.exit_date):
                r = r_multiple(t, t.exit_price)
                r_str = f"{r:+.2f}" if r is not None else "-"
                print(
                    f"  opened={t.entry_date.strftime('%Y-%m-%d %H:%M:%S')}  "
                    f"closed={t.exit_date.strftime('%Y-%m-%d %H:%M:%S')}  "
                    f"held={days_held(t):.1f}d  "
                    f"{t.action:5s} {t.symbol:8s} R={r_str}  "
                    f"entry={t.entry_price:.2f} exit={t.exit_price:.2f} "
                    f"pnl={t.pnl_pct:+.2f}%  reason={t.exit_reason}  {t.pattern}"
                )
            print()


async def run_backtest(
    n_symbols: int,
    pattern: str | None = None,
    *,
    market: str | None = None,
    barcache: str | None = "data/barcache",
    universe: str | None = None,
    txn_cost: float = 0.0,
    **_ignored,
) -> None:
    """Offline pattern backtest — flat $10k/trade, `.cjs` methodology.

    Reads daily bars from `barcache` (data/barcache/ by default). `universe` is
    a name under data/universes/ (default: per-pattern list when --pattern is
    given, else 'default').
    """
    os.makedirs("logs", exist_ok=True)
    profile = get_market(market)

    from data.universes import available as _universes, load as _load_universe
    from data.universes._buckets import uc_buckets

    if universe is None:
        # A single-pattern run defaults to that pattern's own `.cjs` universe.
        per_pattern = {
            "double_top": "double_top",
            "upward_channel": "upward_channel",
            "descending_channel": "upward_channel",
            "head_and_shoulders": "head_and_shoulders",
            "rounding_bottom": "rounding_bottom",
            "rounding_top": "rounding_bottom",
            "flag": "flag",
            "pennant": "pennant",
        }
        universe = "default"
        if pattern:
            for key, uni in per_pattern.items():
                if key in pattern.lower():
                    universe = uni
                    break
    if universe not in _universes():
        log.error(f"Unknown universe {universe!r}; available: {', '.join(_universes())}")
        raise SystemExit(2)
    symbols = _load_universe(universe)

    version = f"{pattern or 'all'} / {universe}"
    log.info("=" * 60)
    log.info(f"  Trading Bot - OFFLINE PATTERN BACKTEST  ({version})")
    log.info(f"  Market:    {profile.label}   Symbols: {len(symbols)}   "
             f"Notional: ${ENGINE.position_notional:,.0f}   Txn cost: {txn_cost}")
    log.info(f"  Barcache:  {barcache}")
    log.info("=" * 60)

    backtester = Backtester(
        symbols,
        barcache_dir=barcache,
        market=profile.id,
        txn_cost_pct=txn_cost,
        pattern_filter=pattern,
        disabled_patterns=disabled_pattern_names(),
        version=version,
    )
    result = await backtester.run()

    buckets = uc_buckets(symbols) if (pattern and "channel" in pattern.lower()) else None
    print()
    print(result.summary(buckets))
    print()
    if result.trades:
        print(f"{'Date':>10s}  {'Act':3s} {'Symbol':6s} {'Entry':>8s} {'Exit':>8s} "
              f"{'P&L%':>8s} {'P&L$':>9s}  Reason / Pattern")
        print("-" * 90)
        for t in sorted(result.trades, key=lambda t: t.entry_date):
            print(f"{t.entry_date.strftime('%Y-%m-%d'):>10s}  {t.action:3s} {t.symbol:6s} "
                  f"{t.entry_price:>8.2f} {t.exit_price:>8.2f} {t.pnl_pct:>+7.2f}% "
                  f"{t.pnl_usd:>+9.0f}  {t.exit_reason} / {t.pattern}")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tag = (pattern or "all").replace("pattern_", "")
    json_path = f"backtest_{tag}_{ts}.json"
    result.save(f"backtest_{tag}_{ts}.txt", buckets)
    json.dump(result.to_dict(buckets), Path(json_path).open("w", encoding="utf-8"), indent=2)
    log.info(f"Backtest | JSON saved to {json_path}")
    return



def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Trading Bot - market scanner / backtester / GUI"
    )
    parser.add_argument(
        "--market",
        choices=["us", "ph"],
        default=None,
        help="Market profile: us (NASDAQ/NYSE, USD) or ph (PSE, PHP, long-only). "
        "Default: MARKET in .env (us). UI/web can also pick per run.",
    )
    parser.add_argument(
        "--backtest",
        nargs="?",
        const=50,
        type=int,
        default=None,
        metavar="N",
        help="Run backtest on top N liquid symbols (default: 50). "
        "Without --backtest, runs live/paper scan.",
    )
    parser.add_argument(
        "--pattern",
        type=str,
        default=None,
        metavar="NAME",
        help="Filter to a specific pattern (case-insensitive substring). "
        "Use with --backtest to test one pattern in isolation. "
        "E.g.: --backtest --pattern double_top",
    )
    parser.add_argument(
        "--barcache",
        type=str,
        default="data/barcache",
        metavar="DIR",
        help="With --backtest, read daily bars from this offline cache "
        "(default: data/barcache; build with scripts/build_barcache.py).",
    )
    parser.add_argument(
        "--universe",
        type=str,
        default=None,
        metavar="NAME",
        help="With --backtest, a ticker list under data/universes/ "
        "(default: the pattern's own .cjs universe, else 'default').",
    )
    parser.add_argument(
        "--txn-cost",
        type=float,
        default=0.0,
        metavar="PCT",
        help="With --backtest, per-leg transaction cost (0.0 = documented "
        "headline numbers; 0.001 matches the .cjs 'cost optional' mode).",
    )
    parser.add_argument(
        "--volume-gate",
        action="store_true",
        help="Enable the RVOL+OBV volume confirm gate for this run "
        "(overrides VOLUME_GATE_ENABLED). Use with --backtest / --paper.",
    )
    parser.add_argument(
        "--pattern-only",
        action="store_true",
        help="Skip min share-price, SMA200 regime, min confidence, cooldown, "
        "and long-only. The volume confirm gate defaults OFF unless "
        "--volume-gate is passed. Use with --backtest / --paper.",
    )
    parser.add_argument(
        "--patterns-v2",
        action="store_true",
        help="Use the Patternsv2 detector family (also marks the run's export "
        "settings as Patternsv2=ON). Use with --paper.",
    )
    parser.add_argument(
        "--symbols",
        type=int,
        default=None,
        metavar="N",
        help="Universe size (top N liquid names). Overrides the optional N on "
        "--paper / --backtest. E.g. --paper --symbols=500.",
    )
    parser.add_argument(
        "--collect-first",
        nargs="?",
        const=_COLLECT_FIRST_USE_DEFAULT,
        type=int,
        default=None,
        metavar="N",
        help="Collect chart-pattern signals during a scan without opening "
        "anything, rank them by reward:risk, and open only the top N "
        "(default: COLLECT_FIRST_TOP_N). "
        "--collect-first=4 is the same as --collect-first --collect-first-top-n 4. "
        "Use with --paper / scan mode.",
    )
    parser.add_argument(
        "--collect-first-top-n",
        type=int,
        default=None,
        metavar="N",
        help="With --collect-first (no N), how many top-ranked signals to open "
        "(default: COLLECT_FIRST_TOP_N). Ignored when --collect-first=N is set.",
    )
    parser.add_argument(
        "--stream",
        nargs="?",
        const="",
        default=None,
        metavar="DATE",
        help="With --paper, replay historical daily bars via the paper-trade "
        "stream (starts the stream server if needed). DATE is MM/DD/YYYY or "
        "YYYY-MM-DD; omitted DATE uses PAPERTRADE_STREAM_START_DATE. "
        "E.g. --stream=01/05/2026.",
    )
    parser.add_argument(
        "--export-trades-log",
        type=str,
        default=None,
        metavar="PATH",
        help="With --paper, write open+closed trades JSON to PATH on exit "
        "(same schema as the UI Export Trades button). "
        "E.g. --export-trades-log=output_trades.json.",
    )
    parser.add_argument('--paper-universe', default=None, metavar='PATH',
                        help='With --paper --stream=DATE, load a dated JSON universe instead of current ranks.')
    parser.add_argument('--stream-end',type=parse_stream_date,default=None,metavar='DATE',
                        help='Inclusive final session for a dated paper replay; no forced liquidation.')
    parser.add_argument('--kronos-exit-mode',choices=['off','shadow','exit'],default=None,
                        help='Paper open-position model policy, independent of entry confirmation.')
    parser.add_argument(
        "--duration-days",
        type=int,
        default=None,
        metavar="N",
        help="With --paper, stop after N unique market sessions "
        "(stream replay: N daily bars). E.g. --duration-days=30.",
    )
    parser.add_argument(
        "--kronos-gate-mode",
        choices=["off", "shadow", "confirm"],
        default=None,
        help="Kronos 1-day entry confirmation (docs/kronos-3-preds.md). "
        "off = absent; shadow = record a vote without blocking; confirm = "
        "queue an entry only when a majority agrees. Default: KRONOS_GATE_MODE.",
    )
    parser.add_argument(
        "--kronos-gate-samples",
        type=int,
        default=None,
        metavar="N",
        help="Independent one-day Kronos forecasts per symbol (odd, 1–9). "
        "Default: KRONOS_GATE_SAMPLES (3).",
    )
    parser.add_argument(
        "--volume-gate-compare",
        action="store_true",
        help="With --backtest, run twice (volume gate OFF then ON) and print a "
        "side-by-side A/B report; writes backtest_volume_ab_*.json.",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Launch the authenticated FastAPI web UI (requires WEB_UI_PASSWORD). "
        "Binds WEB_UI_HOST:WEB_UI_PORT (default 0.0.0.0:8080).",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run the MCP server (stdio) so an AI agent can operate the bot "
        "through the running web UI (python main.py --web). No network listener.",
    )
    parser.add_argument(
        "--paper",
        nargs="?",
        const=50,
        type=int,
        default=None,
        metavar="N",
        help="Run paper trading on top N liquid symbols (default: 50) — live scan, "
        "simulated fills, no real broker. Combine with --symbols, --stream, "
        "--pattern-only, --collect-first, --duration-days, --export-trades-log.",
    )
    parser.add_argument(
        "--paper-reset",
        action="store_true",
        help="Wipe the saved paper-trading account and start fresh (use with --paper).",
    )
    parser.add_argument(
        "--papertrade-stream",
        action="store_true",
        help="Run the paper trade stream server: replays daily bars from "
        "GET /api/history (https://33ai.rootlabs.dev by default) over a local "
        "WebSocket so paper trading (--paper) can run with the "
        "'Use paper trade stream' option even when US markets are closed.",
    )
    parser.add_argument(
        "--papertrade-stream-start",
        type=str,
        default=None,
        metavar="YYYY-MM-DD",
        help="With --papertrade-stream, start replaying each tape from this date "
        "(first bar on/after). Default: PAPERTRADE_STREAM_START_DATE, or near "
        "the end of each tape.",
    )
    parser.add_argument(
        "--check-db",
        action="store_true",
        help="Check the stock-history DB is current: global + per-symbol stats "
        "and freshness. Non-zero exit if stale.",
    )
    parser.add_argument(
        "--check-db-stale-days",
        type=int,
        default=7,
        metavar="N",
        help="With --check-db, flag a market as stale when its last bar is "
        "older than N days vs that market's last closed session (default: 7).",
    )
    parser.add_argument(
        "--check-db-market",
        choices=["us", "ph"],
        default=None,
        help="With --check-db, only report this market (default: both).",
    )
    parser.add_argument(
        "--update-db",
        action="store_true",
        help="Incremental daily update: Yahoo v8 / PSE Edge fetch for every symbol "
        "whose last bar is older than the last trading day. Unbounded — updates "
        "all symbols.",
    )
    parser.add_argument(
        "--update-db-no-fetch",
        action="store_true",
        help="With --update-db, skip the Yahoo/PSE fetch.",
    )
    parser.add_argument(
        "--update-db-fetch-limit",
        type=int,
        default=None,
        metavar="N",
        help="With --update-db, cap the fetch to the top N stale symbols "
        "(by recency). Default: all stale symbols (no cap).",
    )
    parser.add_argument(
        "--update-hourly",
        action="store_true",
        help="Fetch hourly OHLCV bars via Alpaca for all stale US symbols. "
        "Free Basic plan: 200 req/min, batched and paginated. Unbounded.",
    )
    parser.add_argument(
        "--update-hourly-limit",
        type=int,
        default=None,
        metavar="N",
        help="With --update-hourly, cap the fetch to the top N stale symbols",
    )
    parser.add_argument(
        "--update-15m",
        action="store_true",
        help="Fetch 15-minute OHLCV bars via Alpaca for all stale US symbols. "
        "Free Basic plan: 200 req/min, batched and paginated. Unbounded.",
    )
    parser.add_argument(
        "--update-15m-limit",
        type=int,
        default=None,
        metavar="N",
        help="With --update-15m, cap the fetch to the top N stale symbols",
    )
    parser.add_argument(
        "--ingest-pse",
        action="store_true",
        help="Create local stocks_history if needed and load PSE Edge daily "
        "bars as TICKER.PS (market=ph).",
    )
    parser.add_argument(
        "--ingest-pse-symbols",
        type=str,
        default="",
        help="With --ingest-pse, comma-separated tickers (default: full Edge directory).",
    )
    parser.add_argument(
        "--ingest-pse-limit",
        type=int,
        default=None,
        metavar="N",
        help="With --ingest-pse, only the first N directory tickers (spike).",
    )
    parser.add_argument(
        "--export-pse",
        type=str,
        default=None,
        metavar="DIR",
        help="Write PH-only symbols.csv + daily_bars.csv to DIR.",
    )
    parser.add_argument(
        "--import-pse",
        type=str,
        default=None,
        metavar="DIR",
        help="Load PH CSV dump into stocks_history (refuses US / bare tickers).",
    )
    return parser.parse_args(argv)


async def main(args: argparse.Namespace | None = None) -> None:
    if args is None:
        args = _parse_args()

    if args.papertrade_stream:
        from data.stream_server import run_stream_server

        await run_stream_server(
            start_date=args.papertrade_stream_start, market=args.market,
        )
        return

    if args.check_db:
        from data.check import run_check

        rc = run_check(
            stale_days=args.check_db_stale_days,
            market=args.check_db_market,
        )
        raise SystemExit(rc)

    if args.update_db:
        from data.update import run_update

        run_update(
            fetch=not args.update_db_no_fetch,
            fetch_limit=args.update_db_fetch_limit,
        )
        return

    if args.update_hourly:
        from data.update_hourly import run_update as run_hourly

        run_hourly(fetch_limit=args.update_hourly_limit)
        return

    if args.update_15m:
        from data.update_15m import run_update as run_15m

        run_15m(fetch_limit=args.update_15m_limit)
        return

    if args.ingest_pse:
        from data.pse_ingest import run_ingest

        extra = [s.strip() for s in (args.ingest_pse_symbols or "").split(",") if s.strip()]
        run_ingest(
            symbols=extra or None,
            limit=args.ingest_pse_limit,
        )
        return

    if args.export_pse:
        from pathlib import Path
        from data.pse_ingest import export_ph

        export_ph(Path(args.export_pse))
        return

    if args.import_pse:
        from pathlib import Path
        from data.pse_ingest import import_ph

        import_ph(Path(args.import_pse))
        return

    if args.stream is not None and args.paper is None:
        log.error("--stream requires --paper")
        raise SystemExit(2)
    if args.export_trades_log and args.paper is None:
        log.error("--export-trades-log requires --paper")
        raise SystemExit(2)
    if args.duration_days is not None and args.paper is None:
        log.error("--duration-days requires --paper")
        raise SystemExit(2)
    if args.patterns_v2 and args.paper is None:
        log.error("--patterns-v2 requires --paper")
        raise SystemExit(2)
    if args.duration_days is not None and args.duration_days < 1:
        log.error("--duration-days must be >= 1")
        raise SystemExit(2)
    if args.symbols is not None and args.symbols < 1:
        log.error("--symbols must be >= 1")
        raise SystemExit(2)

    collect_first, collect_first_top_n = _resolve_collect_first(args)
    # Settings-tab pattern toggles: the v1 mutes travel in the scanner args above,
    # the patterns_v2 ones must be pushed into the loaded detector package.
    try:
        from core.pattern_toggles import apply as apply_pattern_toggles

        apply_pattern_toggles()
    except Exception:  # noqa: BLE001 - a missing detector package must not stop a v1 run
        log.exception("Pattern toggles | could not apply")
    stream_start = None
    use_stream = args.stream is not None
    if use_stream and args.stream:
        try:
            stream_start = parse_stream_date(args.stream)
        except argparse.ArgumentTypeError as exc:
            log.error(str(exc))
            raise SystemExit(2)

    if args.paper is not None:
        await run_paper(
            n_symbols=_resolve_n_symbols(args, args.paper),
            reset=args.paper_reset,
            volume_gate=True if args.volume_gate else None,
            pattern_only=args.pattern_only,
            patterns_v2=args.patterns_v2,
            market=args.market,
            collect_first=collect_first,
            collect_first_top_n=collect_first_top_n,
            use_stream=use_stream,
            stream_start=stream_start,
            export_trades_log=args.export_trades_log,
            duration_days=args.duration_days,
            kronos_gate_mode=args.kronos_gate_mode,
            kronos_gate_samples=args.kronos_gate_samples,
            paper_universe=args.paper_universe,
            stream_end=args.stream_end,
            kronos_exit_mode=args.kronos_exit_mode,
        )
    elif args.backtest is not None:
        await run_backtest(
            n_symbols=_resolve_n_symbols(args, args.backtest),
            pattern=args.pattern,
            market=args.market,
            barcache=args.barcache,
            universe=args.universe,
            txn_cost=args.txn_cost,
        )
    else:
        await run_scanner(
            n_symbols=_resolve_n_symbols(args),
            volume_gate=True if args.volume_gate else None,
            market=args.market,
            collect_first=collect_first,
            collect_first_top_n=collect_first_top_n,
            kronos_gate_mode=args.kronos_gate_mode,
            kronos_gate_samples=args.kronos_gate_samples,
        )


def _run_async_entry(args) -> int:
    """Run the async entry point; an operator interrupt is a clean stop.

    Ctrl-C cancels the running task, so ``asyncio.run`` surfaces
    ``CancelledError``. That is the operator stopping a stream, not a crash,
    and it must not print a traceback.
    """
    try:
        asyncio.run(main(args))
    except (KeyboardInterrupt, asyncio.CancelledError):
        log.info("Interrupted.")
        return 130
    return 0


if __name__ == "__main__":
    # --web / --mcp own their own event loop (uvicorn / stdio). Running them
    # inside asyncio.run(main()) nests asyncio.run and crashes uvicorn.
    _args = _parse_args()
    if _args.web:
        from web.app import run as run_web

        run_web()
    elif _args.mcp:
        from mcp_server.server import run as run_mcp

        run_mcp()
    else:
        raise SystemExit(_run_async_entry(_args))
