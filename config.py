"""
config.py — All settings loaded from .env.
Import `settings` everywhere; nothing reads os.environ directly.
"""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings
from pydantic import Field, field_validator
from enum import Enum

# Daily bars each symbol must carry into a pattern scan so forming setups
# (not only today's exact trigger bar) can be recognized.
PATTERN_SCAN_HISTORY_BARS = 30


def csv_names(raw: str | None) -> list[str]:
    """Split a comma-separated name list, ignoring blank entries."""
    return [name.strip() for name in (raw or "").split(",") if name.strip()]


class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


class Settings(BaseSettings):
    # Sandbox used to execute approved pattern versions (see core/pattern_edit_worker.py).
    # Empty = approved versions cannot be executed; the shipped pattern code runs instead.
    # Empty editor DSN reuses the existing PostgreSQL DATABASE_URL/db_* settings.
    pattern_editor_database_url: str = ""
    # Editor schema. Production uses `pattern_editor`; the test fixtures point
    # this at a disposable `pattern_editor_test_*` schema.
    pattern_editor_schema: str = "pattern_editor"
    pattern_edit_cgroup_root: str = ""
    pattern_edit_worker_python: str = ""
    # Frozen daily-bar dataset for shared backtest runs (offline + stream).
    # Local files are import inputs only; PostgreSQL remains the durable store.
    backtest_dataset_dir: str = "data/barcache"
    # Independent experiment runs; never writes live Paper books or bar history.
    experiments_store_dir: Path = Path("logs/experiments")
    # Finished batches kept on disk; older ones are pruned after each run.
    experiments_retain_batches: int = Field(5, ge=1)
    # URL evidence preparation stays outside the application's Python env.
    experiments_media_python: str = ".venv-experiments/bin/python"
    experiments_video_analyzer_dir: Path = Path("../video-analyzer")
    experiments_generation_provider: Literal["command_code", "deepseek", "anthropic"] = "command_code"
    experiments_generation_model: str = ""  # Empty uses the selected provider's model.
    experiments_generation_timeout_seconds: float = Field(900.0, gt=0, le=900)
    # Character budget for one generation prompt. 0 keeps the provider default:
    # the Command Code CLI carries a large local context while the API providers
    # get the API-sized bound. A multi-source merge that exceeds the budget has
    # its oversized transcripts disclosed and trimmed rather than failing outright.
    experiments_generation_context_chars: int = Field(0, ge=0)
    # Reader-first rollout switch: keep ordered multi-source/Pine writes off while
    # only compatibility readers are deployed. Legacy single-video submission is
    # unaffected. Enable after the worker and sibling hook are deployed.
    experiments_multi_source_enabled: bool = True
    # How many URL folders may run at once. Each job holds one slot lock in the
    # store directory, so raising this downloads/analyzes several folders together.
    experiments_import_slots: int = Field(3, ge=1, le=8)
    # Sources inside one folder are mostly waiting on the analyzer subprocess and
    # the writer, so a small pool is safe. 1 keeps the old strictly-sequential run.
    experiments_import_concurrency: int = Field(2, ge=1, le=4)
    # After the analyzer asks for extra frames, re-run the analyzer pass. Off reuses
    # the first draft and only re-runs the writer, which removes ~20 min per video.
    experiments_extra_frame_redraft: bool = False
    # Separate text-only provider for folder-scoped strategy changes.
    openai_api_key: str = ""
    experiments_coding_timeout_seconds: float = Field(120.0, gt=0, le=300)
    experiments_coding_input_usd_per_million: float = Field(2.0, ge=0, le=10000)
    experiments_coding_cached_usd_per_million: float = Field(0.10, ge=0, le=10000)
    experiments_coding_cache_write_usd_per_million: float = Field(2.50, ge=0, le=10000)
    experiments_coding_output_usd_per_million: float = Field(10.0, ge=0, le=10000)
    experiments_coding_low_credit_usd: float = Field(5.0, ge=0, le=1e8)

    # ── DeepSeek (pattern editing) ────────────────────────────────────────
    # Server-side only; never logged or returned to a client. API model id
    # `deepseek-flash` verified 2026-09-18 against the official docs.
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    deepseek_timeout_seconds: float = 120.0
    deepseek_max_retries: int = 2
    deepseek_max_concurrency: int = 2

    # ── IBKR ──────────────────────────────────────────────────────────────
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 7497
    ibkr_client_id: int = 1

    # ── Bot behaviour ──────────────────────────────────────────────────────
    # Swing trading: fewer, larger, longer-held positions rather than many
    # small intraday ones — sizing and exposure limits reflect that.
    trading_mode: TradingMode = TradingMode.PAPER
    # us = NASDAQ/NYSE USD book; ph = PSE PHP long-only daytime book.
    # UI/web can still pick a market per backtest/paper run.
    market: str = "us"
    max_daily_loss_usd: float = 1500.0
    max_daily_loss_php: float = 15000.0
    max_open_positions: int = 4  # <=0 means unlimited
    # Cap concurrent seats in any one pattern so the book cannot collapse
    # into a single setup (paper was 8/10 descending-channel). 0 = unlimited.
    max_open_per_pattern: int = 2
    # Skip leftover crumbs after risk/exposure caps (e.g. BUY 1 share).
    min_position_notional: float = 1000.0

    # Fixed stop-loss override for legacy/indicator scanner entries. Patternsv2
    # keeps its structural stop and causal ATR cap. 0.03 = stop exactly 3%
    # from the signal price (BUY below, SELL above). 0 disables the override
    # and leaves each pattern's own structural stop in place.
    stop_loss_pct: float = 0.03
    # Legacy/indicator fixed-stop trail only. Patternsv2 retains its own saved
    # ATR ladder; independent paper protection is a separate net-budget trail.
    stop_loss_trail_r: float = 1.0
    stop_loss_arm_r: float = 1.75
    # Cancel a next-open fill when an adverse gap leaves less than this
    # fraction of the planned stop distance. 0 disables the guard.
    stop_loss_min_risk_frac: float = 0.5
    # Optional measured-target cap. The basis is explicit: pattern stop or
    # nearest initial paper/structural stop, both measured as gross distance.
    # Disabled by default; a positive value explicitly requests an experiment.
    target_max_r: float = 0.0
    target_risk_basis: Literal['pattern', 'paper_initial'] = 'pattern'
    # Optional V2 paper admission rule, measured from causal signal ATR to
    # the actual nearest initial trigger. 0 records evidence without a veto.
    paper_v2_min_stop_atr: float = 0.0
    # Optional US entry price floor; 0 disables. Historical cohort P&L alone
    # is not evidence for selecting a threshold.
    min_signal_price_usd: float = 0.0
    # Enable US paper short research through the same causal entry/exit path.
    # PH remains long-only. False blocks new pattern shorts, never protection
    # of an existing position. Paper fills do not establish borrow availability.
    short_entries_enabled: bool = True
    # Record DII rejections but let the entry through, so the gate can be A/B'd
    # against an ungated book without changing production behaviour.
    dii_gate_shadow: bool = False
    # The narrow DII bands rejected 49/62 decisions in the Nov 6 export,
    # without outcome evidence for those candidates. Paper research records
    # their votes by default; explicit filter mode restores the veto.
    # Live/non-paper scanners retain the existing mandatory gate.
    paper_dii_gate_mode: Literal["shadow", "filter"] = "shadow"

    # ── Collect-first ─────────────────────────────────────────────────────
    # When enabled, a scan pass collects chart-pattern signals without opening
    # anything, then ranks them by reward:risk and opens only the top N
    # (collect_first_top_n). Expensive gates (volume/vision) run only
    # on the selected winners. Off by default so existing runs are unchanged.
    collect_first_enabled: bool = False
    collect_first_top_n: int = 4

    # ── Pattern toggles (Settings tab) ────────────────────────────────────
    # Comma-separated ids the scanner, paper books and backtests must SKIP —
    # i.e. the patterns whose checkbox is left unchecked in the Settings tab.
    # Empty means every pattern is enabled. One list per detector family; the
    # names come from the shipped source, not from the editor database, so the
    # toggles work without PostgreSQL. Flows: `disabled_patterns` is passed to
    # the scanner/backtester at construction (read at that moment), while
    # `disabled_patterns_v2` is pushed into the loaded detector package by
    # core.pattern_toggles on startup and on save.
    disabled_patterns: str = ""
    disabled_patterns_v2: str = ""

    # ── Paper trading ─────────────────────────────────────────────────────
    paper_initial_capital: float = 100_000.0
    paper_slippage_pct: float = 0.0005
    paper_account_model: Literal['funded', 'independent-fixed-notional'] = 'funded'
    paper_max_open_per_symbol: int = 1
    paper_max_gross_exposure: float = 1.0
    paper_max_volume_participation: float = 0.01
    paper_require_liquidity_history: bool = False

    # ── Paper trade stream (replays stocks_history when markets are closed) ──
    papertrade_stream_host: str = "127.0.0.1"
    papertrade_stream_port: int = 8765
    papertrade_stream_lookback_bars: int = 420
    # 0 = scan-paced: start the next simulated day as soon as the previous
    # scan finishes. >0 sleeps the leftover so live-like polling can apply.
    papertrade_stream_interval_seconds: int = 0
    # YYYY-MM-DD cursor start for stream replay. None = near end of each tape
    # (last papertrade_stream_lookback_bars). UI datepicker overrides this
    # when launching via "Use paper trade stream".
    papertrade_stream_start_date: str | None = None
    # Scanner asks the stream server for this many symbols per WebSocket
    # round-trip. First fill still includes lookback bars; later scans send
    # only the new candle. 50 × 420 bars stays under the 8MiB WS cap.
    papertrade_stream_batch_size: int = 50
    # Parallel history-API fetches when preloading the paper-stream universe.
    papertrade_stream_preload_workers: int = 16

    # ── Scanner ────────────────────────────────────────────────────────────
    watchlist: str
    tv_screener: str
    tv_exchange: str
    tv_exchange_overrides: str = ""
    tv_use_ta_fallback: bool = False  # unused; kept for .env compatibility
    # Daily bars to pull from Yahoo chart + screener overlay. Clamp ≤512.
    # Floor is PATTERN_SCAN_HISTORY_BARS so every pattern scan has a month of
    # prior closes (forming setups), not just the latest bar.
    tv_history_days: int = 450
    # Swing setups form on daily/weekly bars, which only print one new candle
    # per day/week — no need to poll every minute. Once per hour is plenty
    # and keeps TradingView/API call volume low.
    scan_interval_seconds: int = 3600
    # How many symbols to process concurrently during each scan cycle.
    # Each concurrent worker opens its own MCP session. Screener POSTs are
    # still paced by tv_screener_min_interval_seconds across all workers.
    scanner_concurrency: int = 15
    # Spawned processes for pattern.analyze(). Fetch, paper ledger, and
    # vision stay on the scan loop. 0 = auto (2–8 from cpu_count);
    # 1 = inline on that loop (debug / tests that skip scanner.start()).
    scanner_analyze_workers: int = 0
    # Min gap between TradingView scanner POSTs (america/scan). Undocumented
    # IP limit — ~10+ req/s trips HTTP 429 mid-universe. 0.5s ≈ 2 req/s.
    tv_screener_min_interval_seconds: float = 0.5
    # Retries after HTTP 429 from scanner.tradingview.com (exponential backoff).
    tv_screener_max_retries: int = 5
    tv_screener_retry_backoff_seconds: float = 2.0
    # Logged-in chart session for indicator-on-indicator studies.
    # Cookie values from tradingview.com, not the account password.
    # Empty disables the Indicators tab's TradingView client.
    tv_sessionid: str = ""
    tv_sessionid_sign: str = ""
    # Caps from the TradingView plan. Plus is 9 and 20; Ultimate is 49 and 200.
    tv_indicator_on_indicator_limit: int = 9
    tv_chart_connections: int = 20

    # ── Volume confirm gate (analysis/price_volume.py) ─────────────────────
    # After a chart pattern fires, require relative volume (signal bar /
    # SMA20) ≥ volume_gate_rvol_min AND OBV slope over volume_gate_obv_bars
    # to agree with BUY/SELL. Fail-open on short history.
    volume_gate_enabled: bool = True
    volume_gate_rvol_min: float = 2.0
    volume_gate_obv_bars: int = 5

    # ── Kronos evaluation (core/kronos_eval.py, scripts/kronos_eval_test.py) ──
    # Kept minimal per docs/kronos-finetune.md P4-01: the fine-tune campaign
    # needs only these two knobs. The full Kronos runtime (gate, forecast,
    # rank sleeve, /api/kronos/predict) stays deleted — do not re-add it here.
    # Series per predict_batch call on CUDA (GPU batch = this × sample_count).
    # No CUDA: runtime caps at 4 (see effective_kronos_batch_size).
    kronos_batch_size: int = 16
    # Minimum |predicted 3d close-to-close| for the gate slice metrics.
    kronos_min_move_pct: float = 0.03

    # ── Kronos regime gate (core/kronos_regime_gate.py) ──────────────────────
    # Confirms SHORT signals only, fading a strong tape (validated §13 of
    # docs/kronos-finetune.md). Off by default: enabling requires wiring the
    # gate into the scanner run path (named next step, not done here).
    kronos_regime_enabled: bool = False
    # Lookback (trading days) for the universe mean return that defines tape
    # strength. Validated at 5; change only with a fresh walk-forward check.
    kronos_regime_days: int = 5

    # ── Kronos 3-prediction entry confirmation (docs/kronos-3-preds.md) ─────
    # off = gate absent; shadow = stamp evidence but never block; confirm =
    # queue an entry only when a majority of one-day forecasts agree.
    kronos_gate_mode: str = "confirm"
    # Stochastic one-day draws from one checkpoint (odd, 1–9), not an ensemble
    # of independently trained models or a calibrated confidence estimate.
    kronos_gate_samples: int = 3
    # Which checkpoint the GPU worker loads (never both).
    kronos_gate_model: str = "finetuned"
    kronos_require_provenance: bool = False
    # Torch device for every Kronos worker (confirm gate + web tab):
    # auto = CUDA when it has headroom, else CPU; cuda = require the GPU;
    # cpu = always CPU. A local LLM server on the same card can hold nearly all
    # VRAM, so auto degrades instead of failing with CUDA out-of-memory.
    kronos_device: str = "auto"
    # Sideways dead zone: band = clamp(k × ATR%(14), min, max).
    kronos_gate_sideways_atr: float = 0.35
    kronos_gate_sideways_min_pct: float = 0.25
    kronos_gate_sideways_max_pct: float = 3.0
    # Votes needed to confirm or oppose the signal's direction.
    kronos_gate_min_agree: int = 2
    # TTL of the per-(market, symbol, anchor date/close, model, samples) vote cache.
    kronos_gate_cache_minutes: int = 30
    # Subprocess deadline for one batched worker call.
    kronos_gate_timeout_s: float = 180.0
    # Hard per-flush cap on forecast contexts; open positions have priority.
    # Over-cap requests vote no_opinion without disabling resting stops.
    kronos_gate_max_checks_per_scan: int = 100
    # Open-position protection. off = no check; shadow = record the vote only;
    # exit = queue a next-open exit when a majority forecasts against the
    # position (BUY needs `down` votes, SELL needs `up` votes).
    kronos_exit_mode: str = "exit"
    # Votes needed to oppose an open position.
    kronos_exit_min_agree: int = 2
    # Deprecated compatibility field: paper Kronos uses direction only and
    # ignores this former entry-displacement threshold.
    kronos_exit_min_adverse_atr: float = 0.5

    # ── Vision ────────────────────────────────────────────────────────────
    anthropic_api_key: str = ""
    vision_confirmation_enabled: bool = False
    vision_min_indicator_confidence: float = 0.6

    # ── Notifications ──────────────────────────────────────────────────────
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # ── PostgreSQL (stock history DB, python main.py --check-db/--update-db) ─
    # Local socket + peer auth (OS user r00t → role r00t), no password.
    # Discrete fallbacks below are used only when DATABASE_URL is empty.
    database_url: str = "postgresql://r00t@/stocks_history?host=/var/run/postgresql"
    db_host: str = "/var/run/postgresql"
    db_port: int = 5432
    db_name: str = "stocks_history"
    db_user: str = "r00t"
    db_password: str = ""

    # ── Alpaca (hourly OHLCV bulk fetch) ────────────────────────────────────
    # Keys from https://app.alpaca.markets/portal/api-keys. The free Basic plan
    # allows 200 requests/min, SIP history since 2016, and data up to 15 minutes
    # old. Extended-hours bars are included, matching the rows already loaded.
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    # Paper keys need the paper trading host for the asset list; bar data is
    # served from the same data host either way.
    alpaca_paper: bool = True
    # sip = consolidated tape; iex = that exchange only (thinner volume).
    alpaca_data_feed: str = "sip"
    # Requests/min across every worker. Kept under the 200 plan limit as margin.
    alpaca_requests_per_min: int = 170
    # Symbols per bars request. A page holds at most 10 000 data points, so
    # larger batches only change how many pages a batch needs.
    hourly_fetch_batch_size: int = 25
    # Concurrent batch workers, each with its own connection + temp staging table.
    hourly_fetch_workers: int = 8
    # ── Remote stocks_history API (local --web) ─────────────────────────────
    # Local --web auto-use https://33ai.rootlabs.dev when this is empty (charts
    # included; no Yahoo). All OHLCV reads use this API, never local Postgres.
    # VPS --web must leave this empty and set owner so it still writes Postgres
    # via --update-db and serves GET /api/history.
    stocks_history_url: str = ""
    stocks_history_username: str = ""
    stocks_history_password: str = ""
    stocks_history_owner: bool = False

    # ── Remote pattern registry (editor / scanner / backtests) ──────────────
    # A client without a local editor database reads pattern versions from the
    # VPS API instead. Empty URL means "use the local editor database", so an
    # unset value keeps today's behaviour everywhere. The VPS that serves the
    # API must set owner=true so it never routes back to itself.
    pattern_api_url: str = ""
    pattern_api_username: str = ""
    pattern_api_password: str = ""
    pattern_api_owner: bool = False

    # ── Web UI (python main.py --web) ───────────────────────────────────────
    # Session login. WEB_UI_PASSWORD is required — the server refuses to bind
    # if it is empty so an open VPS dashboard cannot ship by accident.
    web_ui_host: str = "0.0.0.0"
    web_ui_port: int = 8080
    web_ui_username: str = "admin"
    web_ui_password: str = ""
    # Optional extra named logins, comma-separated "user:password" (e.g. "ed:TBY").
    # Adds to WEB_UI_USERNAME/WEB_UI_PASSWORD, which stays the primary used for
    # derived credentials (stocks-history / pattern API / MCP).
    web_ui_users: str = ""
    # Signing key for session cookies. If empty, derived from password at boot
    # (set an explicit long random string in production).
    web_ui_secret_key: str = ""
    # Set true behind HTTPS so the session cookie gets the Secure flag.
    web_ui_https: bool = False
    # Idle session lifetime (hours).
    web_ui_session_hours: int = 12

    # ── Web UI · Tasks (Kanban) tab ─────────────────────────────────────────
    # Empty reuses the existing PostgreSQL DATABASE_URL / db_* settings.
    task_database_url: str = ""
    # Tasks schema. Production uses `tasks`; tests point this at tasks_test_<uuid>.
    task_schema: str = "tasks"
    # Show the Tasks tab (a clone that never wants a board can hide it).
    tasks_enabled: bool = True

    # ── Web UI · Builder (visual indicator rules, PostgreSQL) ───────────────
    # Empty reuses the existing PostgreSQL DATABASE_URL / db_* settings.
    rules_database_url: str = ""
    # Rules schema. Production uses `rules`; tests point this at rules_test_<uuid>.
    rules_schema: str = "rules"

    # ── Hermes Agent dashboard (optional) ───────────────────────────────────
    # Nous Research Hermes Agent ships its own web dashboard (React SPA behind
    # FastAPI) on 127.0.0.1:9119. Bound to loopback it has no auth of its own,
    # so when this is set the UI reverse-proxies it same-origin at /hermes and
    # shows a Hermes tab — reachable through the existing login, and over the
    # HTTPS tunnel where an http://127.0.0.1 iframe would be mixed content.
    # Empty (default) leaves the tab out entirely; a clone without Hermes
    # behaves exactly as before.
    hermes_dashboard_url: str = ""

    # ── DeepSeek Harness (dsh) — optional agent UI ─────────────────────────
    # DeepSeek Harness (github.com/deepseek-ai/deepseek-harness) serves its own
    # browser UI on 127.0.0.1:3080. When this is set the UI reverse-proxies it
    # same-origin at /deepseek, reachable by URL under the existing login (it is
    # deliberately *not* in the navbar; see docs/deepseek-harness.md). Empty
    # (default) disables the mount, so a clone that never installs the harness
    # behaves exactly as before.
    deepseek_harness_url: str = ""
    # File holding the harness's per-process launch token (written by
    # run_dsh.sh). dsh exchanges that token — on `GET /?token=…` only — for its
    # signed session cookie, so the proxy replays it for a browser that has no
    # cookie yet. Empty = no automatic sign-in; the tokenized URL printed at
    # startup has to be opened by hand once.
    deepseek_harness_token_file: str = ""

    # ── MCP server (python main.py --mcp / python -m mcp_server) ────────────
    # A local, stdio MCP server so an AI agent can operate the bot. It is a
    # thin typed client over the running web UI's /api/* surface (one owner of
    # paper books / backtest jobs), so `python main.py --web` must be up.
    # No network listener: the agent spawns this process over stdio.
    mcp_api_url: str = "http://127.0.0.1:8080"
    # Basic-auth credentials for /api/*. Empty falls back to WEB_UI_* below.
    mcp_username: str = ""
    mcp_password: str = ""
    mcp_timeout_seconds: float = 60.0
    # Hard cap on bars returned by get_history_bars (the API allows 2000).
    mcp_max_history_bars: int = 2000
    # Default-deny mutating tools; each group needs its flag set in .env.
    mcp_allow_destructive: bool = False   # paper reset/reset-logs, pattern default/archive, replay clear/upload
    mcp_allow_maintenance: bool = False   # db_check / db_update (local Postgres)
    mcp_allow_deploy: bool = False        # deploy_status / deploy (deploy gateway)
    # Deploy gateway the deploy_* tools target (loopback + bearer token).
    mcp_deploy_url: str = "http://127.0.0.1:8099"
    mcp_deploy_token: str = ""            # == DEPLOY_GATEWAY_TOKEN on the gateway host

    # ── Deploy gateway (optional, host-specific) ────────────────────────────
    # An authenticated HTTPS webhook on this machine: another computer pushes a
    # branch to GitHub, then POSTs the ref; the gateway fetches that ref into
    # deploy_repo_dir and restarts deploy_restart_units. Bound to loopback only
    # — run_deploy.sh's Cloudflare Tunnel is the sole ingress. Inert unless a
    # deploy_gateway_token is set (run_deploy.sh and the gateway both refuse to
    # start without one), so a plain clone never runs it.
    deploy_gateway_host: str = "127.0.0.1"
    deploy_gateway_port: int = 8099
    # Required. The gateway refuses to bind without it (this endpoint runs code).
    deploy_gateway_token: str = ""
    # Repo to deploy into. Empty = this repo (the directory holding config.py).
    deploy_repo_dir: str = ""
    # Comma-separated branch allowlist. Empty = any branch that exists on origin.
    deploy_allowed_refs: str = ""
    # systemd --user units restarted after a successful checkout. Empty = none
    # (the host that serves the deploy sets this, e.g. trading-web.service).
    deploy_restart_units: str = ""
    # Allow deploying over a dirty working tree (off by default).
    deploy_allow_dirty: bool = False
    deploy_tunnel_token: str = ""
    # Public hostname for run_deploy.sh's tunnel. Empty = loopback only.
    deploy_tunnel_hostname: str = ""

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @field_validator('paper_max_gross_exposure','paper_max_volume_participation')
    @classmethod
    def _positive_paper_exposure(cls, value: float) -> float:
        import math
        if not math.isfinite(value) or value <= 0:
            raise ValueError('paper_max_gross_exposure must be finite and positive')
        return value

    @field_validator('paper_max_open_per_symbol')
    @classmethod
    def _nonnegative_symbol_limit(cls, value: int) -> int:
        if value < 0:
            raise ValueError('paper_max_open_per_symbol must be nonnegative')
        return value

    @field_validator("market")
    @classmethod
    def _normalize_market(cls, value: str) -> str:
        key = (value or "us").strip().lower()
        if key in ("ph", "pse", "philippines", "philippine"):
            return "ph"
        return "us"

    @field_validator("tv_history_days")
    @classmethod
    def _clamp_history_days(cls, value: int) -> int:
        return max(PATTERN_SCAN_HISTORY_BARS, min(value, 512))

    @field_validator("papertrade_stream_lookback_bars")
    @classmethod
    def _clamp_stream_lookback(cls, value: int) -> int:
        return max(PATTERN_SCAN_HISTORY_BARS, int(value))

    @field_validator("papertrade_stream_interval_seconds")
    @classmethod
    def _clamp_stream_interval(cls, value: int) -> int:
        return max(0, min(int(value), 3600))

    @field_validator("papertrade_stream_batch_size")
    @classmethod
    def _clamp_stream_batch(cls, value: int) -> int:
        return max(1, min(int(value), 200))

    @field_validator("papertrade_stream_preload_workers")
    @classmethod
    def _clamp_stream_preload_workers(cls, value: int) -> int:
        return max(1, min(int(value), 32))

    @field_validator("scanner_analyze_workers")
    @classmethod
    def _clamp_analyze_workers(cls, value: int) -> int:
        return max(0, min(int(value), 32))

    @field_validator("hourly_fetch_workers")
    @classmethod
    def _clamp_hourly_workers(cls, value: int) -> int:
        return max(1, min(int(value), 32))

    @field_validator("hourly_fetch_batch_size")
    @classmethod
    def _clamp_hourly_batch_size(cls, value: int) -> int:
        return max(1, min(int(value), 200))

    @field_validator("alpaca_requests_per_min")
    @classmethod
    def _clamp_alpaca_rpm(cls, value: int) -> int:
        return max(1, min(int(value), 200))

    @field_validator("tv_screener_min_interval_seconds")
    @classmethod
    def _clamp_screener_interval(cls, value: float) -> float:
        return max(0.0, value)

    @field_validator("tv_screener_max_retries")
    @classmethod
    def _clamp_screener_retries(cls, value: int) -> int:
        return max(0, min(value, 20))

    @field_validator("tv_screener_retry_backoff_seconds")
    @classmethod
    def _clamp_screener_backoff(cls, value: float) -> float:
        return max(0.1, value)

    @field_validator("tv_sessionid", "tv_sessionid_sign")
    @classmethod
    def _strip_tv_cookie(cls, value: str) -> str:
        return (value or "").strip()

    @field_validator("tv_indicator_on_indicator_limit")
    @classmethod
    def _clamp_tv_study_limit(cls, value: int) -> int:
        return max(1, min(int(value), 49))

    @field_validator("tv_chart_connections")
    @classmethod
    def _clamp_tv_chart_connections(cls, value: int) -> int:
        return max(1, min(int(value), 200))

    @field_validator("stop_loss_pct")
    @classmethod
    def _clamp_stop_loss_pct(cls, value: float) -> float:
        return max(0.0, min(float(value), 1.0))

    @field_validator(
        "stop_loss_trail_r", "stop_loss_arm_r", "stop_loss_min_risk_frac",
        "target_max_r", "paper_v2_min_stop_atr", "min_signal_price_usd", "kronos_exit_min_adverse_atr",
    )
    @classmethod
    def _clamp_non_negative(cls, value: float) -> float:
        return max(0.0, float(value))

    @field_validator("collect_first_top_n")
    @classmethod
    def _clamp_collect_first_top_n(cls, value: int) -> int:
        return max(1, int(value))

    @field_validator("kronos_batch_size")
    @classmethod
    def _clamp_kronos_batch_size(cls, value: int) -> int:
        return max(1, min(int(value), 256))

    @field_validator("kronos_gate_mode")
    @classmethod
    def _normalize_kronos_gate_mode(cls, value: str) -> str:
        mode = (value or "off").strip().lower()
        if mode not in ("off", "shadow", "confirm"):
            raise ValueError("KRONOS_GATE_MODE must be off, shadow, or confirm")
        return mode

    @field_validator("kronos_gate_model")
    @classmethod
    def _normalize_kronos_gate_model(cls, value: str) -> str:
        model = (value or "finetuned").strip().lower()
        if model not in ("base", "finetuned"):
            raise ValueError("KRONOS_GATE_MODEL must be base or finetuned")
        return model

    @field_validator("kronos_device")
    @classmethod
    def _normalize_kronos_device(cls, value: str) -> str:
        device = (value or "auto").strip().lower()
        if device not in ("auto", "cuda", "cpu"):
            raise ValueError("KRONOS_DEVICE must be auto, cuda, or cpu")
        return device

    @field_validator("kronos_exit_mode")
    @classmethod
    def _normalize_kronos_exit_mode(cls, value: str) -> str:
        mode = (value or "off").strip().lower()
        if mode not in ("off", "shadow", "exit"):
            raise ValueError("KRONOS_EXIT_MODE must be off, shadow, or exit")
        return mode

    @field_validator("kronos_exit_min_agree")
    @classmethod
    def _clamp_kronos_exit_min_agree(cls, value: int) -> int:
        return max(1, min(int(value), 9))

    @field_validator("kronos_gate_samples")
    @classmethod
    def _clamp_kronos_gate_samples(cls, value: int) -> int:
        samples = max(1, min(int(value), 9))
        return samples if samples % 2 else max(1, samples - 1)

    @field_validator("kronos_gate_min_agree")
    @classmethod
    def _clamp_kronos_gate_min_agree(cls, value: int) -> int:
        return max(1, min(int(value), 9))

    @field_validator("kronos_gate_cache_minutes")
    @classmethod
    def _clamp_kronos_gate_cache(cls, value: int) -> int:
        return max(0, int(value))

    @field_validator("kronos_gate_timeout_s")
    @classmethod
    def _clamp_kronos_gate_timeout(cls, value: float) -> float:
        return max(1.0, float(value))

    @field_validator("kronos_gate_max_checks_per_scan")
    @classmethod
    def _clamp_kronos_gate_max_checks(cls, value: int) -> int:
        return max(1, int(value))

    @field_validator(
        "kronos_gate_sideways_atr",
        "kronos_gate_sideways_min_pct",
        "kronos_gate_sideways_max_pct",
    )
    @classmethod
    def _clamp_kronos_gate_sideways(cls, value: float) -> float:
        return max(0.0, float(value))

    @property
    def stocks_history_auth(self) -> tuple[str, str]:
        """Basic auth for GET /api/history. Password defaults to WEB_UI_USERNAME."""
        user = (self.stocks_history_username or self.web_ui_username or "").strip()
        password = (self.stocks_history_password or self.web_ui_username or "").strip()
        return user, password

    @property
    def pattern_api_auth(self) -> tuple[str, str]:
        """Basic auth for /api/patterns, which uses require_login.

        Unlike /api/history this needs the serving host's real WEB_UI_PASSWORD;
        the username-as-password scheme is rejected. There is deliberately no
        fallback to ``web_ui_password`` — on a laptop that is the *local*
        dashboard password and would silently 401 against the remote host.
        """
        user = (self.pattern_api_username or self.stocks_history_username
                or self.web_ui_username or "").strip()
        return user, (self.pattern_api_password or "").strip()

    @property
    def is_live(self) -> bool:
        return self.trading_mode == TradingMode.LIVE

    @property
    def symbols(self) -> list[str]:
        return [s.strip().upper() for s in self.watchlist.split(",") if s.strip()]

    @property
    def symbol_exchange_overrides(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pair in self.tv_exchange_overrides.split(","):
            pair = pair.strip()
            if not pair or ":" not in pair:
                continue
            symbol, exchange = pair.split(":", 1)
            symbol = symbol.strip().upper()
            exchange = exchange.strip().upper()
            if symbol and exchange:
                out[symbol] = exchange
        return out

    @property
    def deploy_repo_path(self) -> Path:
        """Repo the deploy gateway updates. Empty deploy_repo_dir = this repo."""
        configured = (self.deploy_repo_dir or "").strip()
        if configured:
            return Path(configured).expanduser().resolve()
        return Path(__file__).resolve().parent

    @property
    def deploy_ref_allowlist(self) -> list[str]:
        return [r.strip() for r in self.deploy_allowed_refs.split(",") if r.strip()]

    @property
    def deploy_units(self) -> list[str]:
        return [u.strip() for u in self.deploy_restart_units.split(",") if u.strip()]


settings = Settings()

# Patterns disabled by default everywhere a scanner runs unattended (backtest
# aggregate run, paper trading). Each is still testable in isolation via
# --pattern (an explicit pattern_filter always wins over this list).
#
#   pattern_011_breakout_retest — net negative over a statistically meaningful
#   76-trade sample (pf=0.75, pnl=-5.69%). Its own docstring calls it a "DRAFT
#   ruleset ... NOT backtested"; that draft status now has a real verdict
#   against it. Re-enable only after the entry/exit rules are reworked.
#
#   pattern_002_double_top / pattern_008_head_and_shoulders — 2026-08-30 US
#   paper: 10 shorts, 0 wins, −$3,550 realized (002 also hosted the
#   grind-to-6%-stop cluster). Comment previously called this out but the
#   patterns were never actually added below, so pattern_only runs (which
#   skip the SMA200 regime filter) kept shorting into uptrends. Now
#   disabled by default. Isolation via --pattern still works.
#
#   pattern_009_flag_pattern / pattern_010_pennant — previously isolated as
#   weak; both stay off. 010 was previously absent from this list with a
#   comment calling it "unused"; that note described an accidental effect
#   of collect-first ordering, not a deliberate omission. Explicitly
#   disabled 2026-09-02 to prevent future collect-first reorderings from
#   inadvertently queuing it ahead of 003.
#
#   pattern_006_upward_channel — historically net-negative. Stay off.
#
#   pattern_007_descending_channel — OFF until first-bar invalidation proves
#   out in paper. 2026-09-01 in-sample: disabling shorts (002/004/006/008)
#   but keeping 007 still leaves −$562 closed; 003-only is +$2,543 (PF 1.77)
#   plus +$1,466 open. With bar-1 green gate, 003+007 paper A/B is +$4,552
#   (PF 2.60, n=25) — re-enable 007 only behind that gate.
#
#   pattern_003_double_bottom stays ON with neckline-break-only entry
#   (2026-08-17 US paper: 79 day-7-without-break fills, PF 0.29). 2026-09-01
#   in-sample: only +EV sleeve (+$2,543 closed, PF 1.77).
#
#   pattern_004_rounding_bottom — n=3, 0% win, pf=0.00 on 2026-08-18 US
#   paper (−14% equal-weight); 0% win again on 2026-08-30 (n=1, -5.24%).
#   Same as 002/008 above: documented as disabled but never actually added
#   to the list below. Fixed here. Disabled until the saucer rules are
#   reworked.
# 2026-09-02 output_trades.json review: the five lines below were found
# commented OUT despite every word of the rationale above arguing for them
# to be disabled — i.e. the list had silently drifted out of sync with its
# own documentation, and core/test_engine_defaults.py::test_* already
# asserted all five *should* be present (that test was red against this
# file). The traced --paper --pattern-only --volume-gate run that produced
# output_trades.json re-enabled exactly this set: pattern_006_upward_channel
# (4 trades, 25% win, the book's only winner came from a pattern this file
# calls "historically net-negative"), pattern_002_double_top (1 trade, 0%
# win, matches the documented 2026-08-30 0/10 history), and
# pattern_007_descending_channel (1 trade, -7.21%, still losing under the
# very first-bar-invalidation gate its reactivation was conditioned on
# "proving out" — one loss is not that proof). Restored to match the
# documented verdicts; re-enable individually only behind a fresh,
# multi-run A/B that clears the bar each comment above sets.
# 2026-09 refactor: the engine now runs each pattern's own conditions + exit
# ladder at a flat $10k with no ML/regime/confidence overlays, matching the
# locked .cjs pattern-backtest scripts. Every ported pattern (002-010) runs by
# default; 011 is retired via `skipped = True` on its class. Re-add a name here
# only to mute it in an unattended combined run.
DISABLED_PATTERNS: list[str] = []


def disabled_pattern_names() -> list[str]:
    """v1 pattern ids the scanner must skip.

    The Settings tab owns the list; ``DISABLED_PATTERNS`` above is the shipped
    mute set that is *always* skipped, so a name in it cannot be re-enabled by
    unchecking a box (core.pattern_toggles reports those as forced).
    """
    return sorted(set(DISABLED_PATTERNS) | set(csv_names(settings.disabled_patterns)))


def disabled_patterns_v2_names() -> list[str]:
    """patterns_v2 detector names the Settings tab mutes (shipped set aside)."""
    return sorted(set(csv_names(settings.disabled_patterns_v2)))
