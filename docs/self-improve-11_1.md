# Self-Improve v11.1 — one-year paper campaign, forensic analysis, closed-loop tuning

Status: **proposed**. Branch: `self-improve`. Owner: Hermes (agent-managed loop, human-gated
changes). Scope: US book primary, PH secondary. Target: replace opinion about this
strategy with a measured, reproducible, pre-registered experiment record.

---

## 0. TL;DR

Run the **real paper engine** over **12 months of historical sessions** (2025-11-03 →
2026-10-30, 261 US sessions) on a **pinned, frozen universe**, export the trades, and analyse
the export with a fixed 9-step diagnostic that is allowed to say "no edge". Then change
**one knob per arm**, re-run the **identical** window, and keep a change only if it survives
(i) a calibration gate, (ii) an out-of-sample holdout that selection never touched, and
(iii) a split-half check. Hermes drives the loop; a human approves every code change before
it is committed.

Three things this plan refuses to do, because they are how paper-trading studies lie:

1. Quote win rate as if it were expectancy.
2. Recommend a rule because it improved the in-sample total.
3. Claim an effect from a sample that cannot resolve it.

---

## 1. The honest starting point (measured 2026-11-01, not quoted from memory)

Read directly from the operator's live US ledger (`data/cache/paper_account.json`, read-only)
via `PaperAccount.closed_snapshot()` + `trade_r_multiple()`:

| Metric | Value |
|---|---|
| Closed trades | **9** (0 open) |
| Realized cash | **−$3,542.31** on $100,000 (−3.54%) |
| Winners | 1 (NOW, `take_profit`, +$2,646.84) |
| Losers | 8, **all `stop_loss`, all exactly `r = −1.00`** |
| Sum R | **−4.64** |
| Mean R | **−0.516** (sd 1.369, 95% CI **−1.56 … +0.54**) |
| Risk per trade | $611–$799 (6.1–8.0% of the flat $10,000 notional) |
| Mean hold | 12.2 bars (`position_marks`) |

Three facts fall out of that table, and they set the entire design of this campaign:

**F1 — The stop cap is the binding constraint, not the pattern.**
Eight of nine exits are `r = −1.00` to the cent. That is arithmetic, not a clean result: the
per-signal ATR stop (`clamp(1.5×ATR14, 3%, 8%)`, `patterns_v2/signals.py:60-62`) is pinned at
its **8% ceiling** for essentially the whole population. Pattern-level win rates computed from
this book would be measuring the ceiling, not the pattern.

**F2 — The book is one trade.** Remove NOW and the book is −$6,189 for −8.00R. At n=9 a single
winner is 100% of the P&L sign. Any conclusion drawn from this ledger alone is a conclusion
about one double-bottom in NOW.

**F3 — The sample cannot support a verdict, and neither can a single year.**
sd ≈ 1.37R. Trades needed for 80% power: **59 for a 0.5R edge, 92 for 0.4R, 163 for 0.3R,
367 for 0.2R**. The detector's measured base rate is 0.01–0.06 breakouts per symbol-year, so a
2,000-name universe emits ~20–120 signals/year and — after the DII gate removes ~62% — roughly
**8–46 fills**. A one-year, 2,000-name arm therefore produces a sample that can only detect a
*large* effect. This is why §4 extends the window backwards and why §6 forbids per-pattern
verdicts on small cells.

**F4 — The ledger's `pnl` field is not dollars.** Summing `trade.pnl` across the nine trades
gives **+$8.04**; realized cash says **−$3,542.31**. `BacktestTrade.pnl` is an R-unit number
and the export multiplies it by `qty` *after* computing `r = r_multiple(t, exit)`
(`utils/trade_export.py:262-278`). Any analysis script that reads `trade.pnl` as money
inverts the sign of the book. The analyzer must reconcile `Σ(r × risk) − fees == Δcash` before
it is allowed to produce a finding (the **calibration gate**, §6.0).

Reproduce the baseline table (this is the seed of `scripts/self_improve_analyze.py`):

```sh
cd ~/codes/trading && .venv/bin/python - <<'PY'
import statistics
from core.paper_trader import PaperAccount
from core.backtester import trade_r_multiple, trade_risk_dollars
a = PaperAccount.load(market="us")
cl = a.closed_snapshot()
rows = [(t.symbol, t.pattern, trade_r_multiple(t, t.exit_price), t.exit_reason,
         trade_risk_dollars(t), t.pnl * t.qty, len(t.position_marks or [])) for t in cl]
for r in sorted(rows, key=lambda x: (x[2] if x[2] is not None else 0)):
    print("%-6s %-16s r=%6.2f %-12s risk=%8.2f pnl=%8.2f marks=%3d" % r)
rs = [r[2] for r in rows if r[2] is not None]
print("n=%d sumR=%.2f meanR=%.3f sd=%.3f" % (len(rs), sum(rs), statistics.mean(rs),
                                              statistics.pstdev(rs)))
print("cash=%.2f (delta from 100000 = %.2f)" % (a.cash, a.cash - a.initial_capital))
PY
```

---

## 2. What "behave as an excellent trader" means operationally

Discretion is not a strategy; these are the constraints the campaign is judged against. Each
one maps to a check in §6 or §7.

1. **Expectancy, not accuracy.** Judge on mean R and its confidence interval, then dollars at a
   defined sizing rule. A 32% win rate with 3R winners is a good book; a 60% win rate that
   donates 0.8R per winner is not.
2. **Risk first.** Every trade states its risk in R before entry; no position is opened whose
   worst-case gap (prior close → open) exceeds 2R without acknowledging it. Dollar risk must
   be *equal per trade*, or explicitly declared otherwise (`risk_pct`, see §7 U2).
3. **One decision per trade, made before the outcome.** Pre-registered hypotheses (§11 C) with
   predicted sign and kill criteria. No hypothesis invented after seeing the losing trades.
4. **The sample dictates the claim.** Quote n, sd, CI, and the minimum detectable effect with
   every verdict. "No evidence" is a result and must be written as one.
5. **Mechanical vs fitted.** Separate invariants (a stop inside half an ATR is inside the noise;
   give-back must be a fraction of R, never of price) from sample-fitted choices (specific k,
   specific trail multiple). Only the first class may ship without out-of-sample support.
6. **Attribute before advising.** If one trade is >25% of |P&L|, report the book with and
   without it and lead with the residual.
7. **Liquidity and gap risk are part of the strategy.** ADV20 and median share volume are entry
   constraints, not footnotes; a name that gaps 40% at the open is an event, not a bug, and the
   only defences are size and blackout windows — no stop distance fixes it.
8. **The live forward book is sacred.** It is never tuned on. It is the actual out-of-sample.

---

## 3. What exists in the codebase (the surfaces this plan uses to the full)

| Need | Surface | Notes |
|---|---|---|
| 1-year replay of *patterns_v2* | `PaperBook.start(...)` / `POST /api/paper/start` with `patterns_v2=true`, `use_stream=true`, `stream_start`, `duration_days` | `main.py --paper` **cannot** do this: `run_paper()` accepts no `patterns_v2` kwarg |
| Historical bars over WebSocket | `data/stream_server.py` (`--papertrade-stream`), bars from `/api/history` via `data/history.load_daily_tape_rows` | `tape_query` widens the load automatically for a past `start_ts` (`limit ≈ lookback + days_since_start + 40`) |
| Export | `GET /api/paper/export?market=us` → `utils/trade_export.build_paper_trade_export` | same schema as the UI Export button and `--export-trades-log` |
| Realized fills without touching the book | fresh in-memory `PaperAccount` + `queue_position` → `fill_pending` → `on_bar` | how a variant is tested without a second 1-year run (§8) |
| Detector-level statistics | `patterns_v2.patterns.detect(h,l,c)` (full history) and `patterns_v2.signals.detect_trade_signals(..., latest_bar_only=False)` | the scanner only ever asks for the latest bar |
| Gate forensics | `logs/paper_signals_<market>.jsonl` (every detected signal with `status`/`reason`) | must be copied to scratch **before** any pytest run — the suite has truncated this file to 0 bytes before |
| Visual audit | `ChartRenderer.render(...)`; web Replay tab via `POST /api/replay/upload` | charts the *actual* bar path of each trade |
| Cross-check | `BacktestService` / `StreamReplay` presets | note: replay applies **no DII gate** — never compare a replay number to a paper number on this gate |
| Provenance | `core/pattern_provenance` (`engine_sha256`, `row_payload`), `/pattern_versions/` | every closed trade carries the exact code hash it ran under |

Measured environment facts that constrain the setup:

- `daily_bars`: 1972-06-01 → **2026-10-30**, 17,998 symbols, 4.35M rows in the target window.
- `data/barcache/stream_tapes/us` is **stale** (ends 2024-06-28, 3.2 GB). It is *not* the source
  for the stream server, so it does not block a 2025-11 → 2026-10 replay; the stream server
  reads `daily_bars`/history API. Do not rebuild it for this campaign.
- Sessions in the target window: **261** distinct `bar_date` (US-symbol filter: 258; PH: 244).
  The authoritative count for an arm is `scan_stats.sim_days` in its export — never assume.

---

## 4. Experiment design

### 4.1 Arms

| Arm | Window | Universe | Rules | Purpose |
|---|---|---|---|---|
| **A0** | 2025-11-03 → 2026-10-30 | 2,000 (ADV ≥ $20M) | shipped defaults (`volume_gate` on, `pattern_only` off) | production-equivalent baseline |
| **A0L** | same | same | `pattern_only=true`, `volume_gate=false` | isolate pattern + exit engine (no confidence/regime filters) |
| **A1…An** | same | same (pinned) | one knob changed from A0L | the hypotheses in §11 C |
| **A0-12y** | 2014-11-01 → 2026-10-30 | point-in-time (8.5k → 16k/yr) | shipped defaults | sample-size escalation + regime coverage (§12.1) |
| **A0-7k** | same as A0 | 7,900 (all quoted) | shipped defaults | universe sensitivity; cost of liquidity |
| **A0-500** | same as A0 | 500 | shipped defaults | concentration check (does the result survive fewer names?) |
| **PH-1y** | same | 244 (whole PH board) | PH profile (long-only) | separate book, separate currency; never pooled with US |

Escalation rule: if **A0L closes < 100 trades**, `A0-12y` is mandatory before *any* strategy
change is proposed — it takes MDE from 0.62R to ~0.19R. A quiet book is not a reason to loosen the
detector; it is a reason to buy more sample. (Where the trades come from is a compute question;
§12 is about the information half of it.)

### 4.2 Out-of-sample discipline

- **Primary validation is purged walk-forward, not one holdout** (§12.3): 6 folds across the
  window, embargo ≥ the longest hold, sign must hold in ≥5 of 6.
- **Holdout**: 2026-08-01 → 2026-10-30 is the final confirmation only, never used to choose a
  knob.
- **Split-half**: odd vs even sessions, and first-half vs second-half, must agree in sign. A
  result that lives entirely in one half is a finding about one half.
- **The live forward book** (the real, wall-clock paper ledger) is the only true out-of-sample
  and is never part of any arm.

### 4.3 Universe pinning (reproducibility, and an honest bias statement)

`TVClient.fetch_universe_cached` caches today's screener to
`data/cache/symbols_america_value_<n>_adv20000000.json` with a 6-hour TTL and **re-fetches when
stale**. Baseline and variant therefore see different universes unless it is pinned:

```sh
cd ~/codes/trading
# freeze once, from the campaign's first fetch:
.venv/bin/python -c 'import json,pathlib;from data.tv_client import TVClient
rows=TVClient.fetch_universe_cached(2000,"us")
pathlib.Path("experiments/universe_us_2000.json").write_text(json.dumps(rows))
print(len(rows),"symbols pinned")'
# before every arm, restore the same list and refresh its mtime so the TTL check passes:
cp experiments/universe_us_2000.json data/cache/symbols_america_value_2000_adv20000000.json
```

**Bias this does not remove, and the report must say so:** the universe is *today's* liquid
top-N. Names that delisted or fell below the ADV floor during the window are absent
(survivorship), and names that became liquid recently are present for bars where they were not
tradeable (look-ahead in the universe, not in the signal). Every finding is therefore
conditional on "liquid-today names", and a strategy that survives here has *passed* a screen
it did not choose. Say this in one sentence in every report; do not bury it.

### 4.4 What the arms do **not** measure

No real fills, no queue position, no borrow/short locate, no partial fills, no corporate-action
adjustments beyond the stored bars, no intraday path inside a daily bar (a stop and a target
touched in the same session resolve by the engine's documented order, not by reality), no
PH liquidity reality for thin names. Any claim must fit inside these limits.

---

## 5. Setup (do this exactly, in order)

### 5.1 Branch, worktree, environment

```sh
cd ~/codes/trading
git switch self-improve            # created from main; the campaign lives here
git log --oneline -1
.venv/bin/python -V                # 3.14; system python lacks pandas/loguru
mkdir -p experiments/_operator_state experiments/_bars
```

Commit the plan before running anything so the campaign's rules are dated.

### 5.2 Preconditions / flat-book gate

The engine stamps `engine_sha256` (sha256 of `core/backtester.py` + `core/execution.py`) into
every position and **raises** on the next bar if it changed. Two books must be flat before any
engine-file change or restart:

```sh
cd ~/codes/trading
.venv/bin/python -c 'import json
for m in ("","_ph"):
    d=json.load(open(f"data/cache/paper_account{m}.json"))
    print(m or "us", "open", len(d.get("positions") or []), "pending", len(d.get("pending_entries") or []))'
ss -ltnp | grep -E '8765|8080' || true     # stream server + web service
systemctl --user is-active trading-web.service
```

Refuse to start an arm if either book shows open positions or pending entries, or if the stream
port 8765 is held by another market.

### 5.3 Back up operator state (non-negotiable — `data/` is off-limits to destroy)

```sh
cd ~/codes/trading
cp data/cache/paper_account.json     experiments/_operator_state/paper_account.us.$(date +%Y%m%dT%H%M).json
cp data/cache/paper_account_ph.json  experiments/_operator_state/paper_account.ph.$(date +%Y%m%dT%H%M).json
cp logs/paper_signals_us.jsonl       experiments/_operator_state/paper_signals_us.$(date +%Y%m%dT%H%M).jsonl 2>/dev/null || true
```

Restore at the end of the campaign (§5.9). **Preferred alternative**: land the ledger-path
override in §7 U0 first, so arms write to `experiments/ledger_<arm>.json` and the operator's
ledger is never opened, reset, or overwritten at all.

### 5.4 Data freshness

```sh
cd ~/codes/trading
.venv/bin/python main.py --check-db --check-db-market us     # non-zero exit ⇒ stale
#   if stale: .venv/bin/python main.py --update-db
```

Do not start a campaign on stale bars; a missing final week biases every hold-time statistic.

### 5.5 Web service, auth, health

The books are owned by the web service (port 8080, HTTP Basic). MCP is a proxy to it.

```sh
cd ~/codes/trading && bash restart.sh
systemctl --user show -p ActiveEnterTimestamp --value trading-web.service
curl -s -o /dev/null -w '%{http_code}\n' -u "$WEB_UI_USERNAME:$WEB_UI_PASSWORD" \
  http://localhost:8080/api/paper/status?market=us      # expect 200
```

`WEB_UI_USERNAME`/`WEB_UI_PASSWORD` come from `.env` (a second account may live in
`WEB_UI_USERS`). **Do not print `.env`.** A 503 in the first seconds after a restart is pool
warm-up — retry once before diagnosing.

### 5.6 Launch one arm

The MCP tool `paper_start` does **not** expose `patterns_v2` or `duration_days`; launch from the
API directly with the full `PaperStartRequest`:

```sh
cd ~/codes/trading && .venv/bin/python - <<'PY'
import httpx, os, json, datetime as dt
from dotenv import load_dotenv; load_dotenv(".env")
ARM = "A0L"
body = {"market": "us", "n_symbols": 2000, "use_stream": True,
        "stream_start": "2025-11-03", "duration_days": 261,
        "patterns_v2": True, "pattern_only": True, "volume_gate": False,
        "collect_first": False, "indicators_only": False}
c = httpx.Client(base_url="http://localhost:8080", timeout=120,
                 auth=(os.environ["WEB_UI_USERNAME"], os.environ["WEB_UI_PASSWORD"]))
print("start:", c.post("/api/paper/start", json=body).text)
json.dump({"arm": ARM, "started": dt.datetime.now(dt.timezone.utc).isoformat(),
           "request": body}, open(f"experiments/{ARM}.request.json", "w"), indent=2)
PY
```

Guardrails before pressing go: back up the signal log first (`cp logs/paper_signals_us.jsonl
experiments/<arm>/signals_pre.jsonl`), and reset the log between arms
(`POST /api/paper/reset-logs`) so per-arm rejection counts are clean.

### 5.7 Monitor, then collect

```sh
# poll (a scan-paced replay advances one session per completed scan cycle)
curl -s -u "$WEB_UI_USERNAME:$WEB_UI_PASSWORD" 'http://localhost:8080/api/paper/status?market=us' \
 | .venv/bin/python -c 'import json,sys;d=json.load(sys.stdin);b=(d.get("books") or d).get("us",d);print({k:b.get(k) for k in ("running","status","closed_count","open_count")}, b.get("scan_stats"))'
```

Expected cost: **≈45–75 min per 1-year arm at 2,000 names** (analysis-bound: ~10 s/scan after
the detector tuning), ~4–6 h for `A0-4y`, plus one preload of the universe. Record the measured
wall clock in the arm's `request.json`; do not trust this estimate afterwards.

When `duration_days` is reached (or the tapes run out) the book stops itself. Then:

```sh
cd ~/codes/trading
ARM=A0L
mkdir -p experiments/$ARM
curl -s -u "$WEB_UI_USERNAME:$WEB_UI_PASSWORD" 'http://localhost:8080/api/paper/export?market=us' \
  > experiments/$ARM/export.json
cp logs/paper_signals_us.jsonl experiments/$ARM/signals_us.jsonl
cp data/cache/paper_account.json experiments/$ARM/ledger_us.json
ss -ltnp | grep 8765 || echo "stream server down (good)"
.venv/bin/python -c "import json;d=json.load(open('experiments/$ARM/export.json'));b=[x for x in d['books'] if x['market']=='us'][0];print(b['closed_count'], b.get('scan_stats'))"
```

**Freeze the artifacts.** `experiments/` is git-ignored (mutable run data); the *reports* are
committed under `docs/`. An arm is not "done" until its `export.json`, `signals_us.jsonl`, and
`report.json` exist and hash-match the arm's `request.json`.

### 5.8 Between arms

```sh
POST /api/paper/stop {"market":"us"}          # or curl -X POST -d '{"market":"us"}'
POST /api/paper/reset {"market":"us"}         # fresh ledger for the next arm  (DESTRUCTIVE)
ss -ltnp | grep 8765 && echo "stream still up — kill it before changing stream_start"
```

Resetting is destructive by design and is exactly why §5.3 exists. If U0 (ledger override) is
landed, replace both calls with the arm's own ledger path and skip the reset entirely.

### 5.9 Restore the operator's book

```sh
cd ~/codes/trading
cp experiments/_operator_state/paper_account.us.<stamp>.json data/cache/paper_account.json
cp experiments/_operator_state/paper_signals_us.<stamp>.jsonl logs/paper_signals_us.jsonl
bash restart.sh
```

Then verify: `closed_count` equals the backup's count and `cash` matches to the cent.

---

## 6. The analysis (critical by construction)

One script: `scripts/self_improve_analyze.py`. It takes an export + the arm's signal log +
a cached bars file and emits `report.json` (machine) and a markdown section (human). It refuses
to emit findings if step 0 fails.

### 6.0 Step 0 — calibration gate (hard fail)

Reconcile the export against the money:

- `Σ over closed trades of (r × risk_dollars) − fees  ==  cash_final − cash_initial` (to the cent,
  allowing the book's own `txn_cost_pct`).
- `fees ≈ n × notional × txn_cost_pct × 2`; express the round trip as a fraction of R
  (`2·0.001/stop_pct` ⇒ 0.025R at an 8% stop, 0.067R at a 3% stop). **This is the per-trade
  hurdle** and it shrinks as stops widen — quote it before comparing any two stop regimes.
- If the reconciliation fails, stop. A mismatched export means the field map is wrong, and every
  downstream number is fiction.

### 6.1 Metrics and exit mix

n, win%, PF, mean/median R with sd and 95% CI (t critical, df = n−1), `exit_reason_breakdown`,
hold in **bars** (not `days_held` — paper trades never populate `days_held`, so `summary`'s
`Avg hold: 0.0d` is a reporting bug, not a finding).

### 6.2 Uniformity fingerprint

`len({round(pnl_pct,3)}) == 1` across losers ⇒ the cap, not the pattern, is the binding
constraint; every per-pattern win rate below is measuring the cap. Report the count at
`|r + 1| < 0.001`.

### 6.3 Stop realism vs ATR14

For each trade: `atr_pct` at the decision bar, ratio `stop_pct / atr_pct`. Report min/median/max
and the count below 1.0 (inside a normal bar) and below 0.5 (inside the noise). A stop inside
one ATR stops the trade on noise, and the fix is an ATR-relative stop — not a bigger blanket cap.

### 6.4 Entry-bar adverse excursion

`(entry − low)/entry` for BUY, `(high − entry)/entry` for SELL, on the fill bar. Excursion
beyond the stop distance means the fill bar itself stopped the trade: a placement defect, not a
pattern failure.

### 6.5 Direction via MFE (computed without the stop)

Max favourable excursion in R over 5/10/20 bars using the risk the engine actually took. Also
count "reached ≥1R" and "reached ≥2R" and, of those, how many still lost. If most trades reach
≥1R after being stopped, entries are fine and exits are the defect. If few ever reach +1R, the
defect is entry quality and **no exit variant will fix it** — say so and stop tuning exits.

### 6.6 Winner give-back

`max(r over daily_marks) − final_r`, in R, for every winner and every stopped trade. Compare to
`trail_giveback_r` and to target distance. If targets sit 3–6R out while the trail caps upside
below that, the R:R is decorative. Quote the trail's arming floor (`arm − giveback`; with the
shipped 2R/2R the first trail stop is at breakeven, i.e. the trail protects nothing until +2R).

### 6.7 Fill vs signal price

`|entry − signal_price| / signal_price`, compared to the stop distance. Median gap ≈ 0.7× the
stop ⇒ next-open fills randomize the geometry relative to the pattern; gaps > 1× the stop ⇒ the
structural level was unreachable and the entry is not the pattern's entry.

### 6.8 Attribution

Sort by |P&L|. If the top trade is >25% of the total, print the book with and without it and
lead with the residual. Verify any >20% single-bar loss against the bars (open vs prior close,
volume vs 60-session median): a real event gaps the open on multiples of median volume and the
engine filling there is *correct modelling* — do not propose a stop fix for it. Then name what
would have changed it: position size, or an entry blackout.

### 6.9 Gate economics (free — no re-run)

From the signal log's rejected rows, replay the **rejected and accepted cohorts under one
identical rule set** (same stop, same trail, same max hold, same target policy). Report both
means and both n. A gate with no demonstrated selection edge costs sample size. Classify DII
rejections by side and breach direction (above-band vs below-band) and quote median rejected
breadth — "N rejected by DII" is not an analysis. Watch for the honest counter-result: removing
a gate can improve mean R while worsening total dollars, because the extra trades each lose a
little. State both.

### 6.10 Per-pattern and per-bucket tables — with FDR control

Per pattern, per side, per ATR bucket, per ADV bucket, per price bucket: `n, meanR, net meanR,
win%, CI`. **No pattern is dropped or promoted on n < 30, and no pattern is dropped without
Benjamini–Hochberg control across the tested family.** Bucket before thresholding: a winning
cut-off is usually one bucket carrying the result. Precedent from this repo: the share-price
bucket split cleanly (sub-$5 ≈ −0.8R on a 7% win rate), while ATR buckets were non-monotonic
and an "ATR band" filter would have been fitted noise with a plausible story.

### 6.11 Power statement (mandatory in every report)

Given the arm's sd and n, print the minimum detectable effect: `MDE = (t + 0.84) · sd / √n`, and
the n needed for 0.2/0.3/0.5R. If MDE > the effect being claimed, the report says **"unresolved
at this n"** and names what sample size would settle it.

### 6.12 Claims we will not make

- "The strategy works" from a positive total with n < 100.
- "Pattern X is broken" from < 30 trades of pattern X.
- "Removing the gate helped" without the dollars and the R, both.
- "The trail is fine" while quoting only winners.
- Anything about intraday fills, borrow, or PH thin-name fills.

---

## 7. Code adjustment protocol

### 7.1 Knob inventory (the legal levers, their blast radius)

| # | Knob | File:line | Now | Changes | `engine_hash`? | Tests that encode it |
|---|---|---|---|---|---|---|
| U0 | paper ledger path override (tooling) | `core/paper_trader.py` load/save | none | lets arms use their own ledger; operator book untouched | no | new test: default path unchanged |
| U1 | `STOP_ATR_MULT` | `patterns_v2/signals.py:60` | 1.5 | initial stop width | **no** | `patterns_v2/test_patternsv2.py` |
| U2 | `STOP_PCT_FLOOR` / `CEIL` | `signals.py:61-62` | 3% / 8% | the cap that binds (F1) | no | same |
| U3 | `TRAIL_ARM_R` / `TRAIL_GIVEBACK_R` | `signals.py:64-65` | 2.0 / 2.0 | when/ how far the trail ratchets | no | `core/test_patternsv2_exits.py` (pin the ladder in the fixture) |
| U4 | DII band | `analysis/pattern_dii.py:12-15` | 16–40 BUY / 40–60 SELL | ~62% of signals never reach the book | no | 5 fixtures incl. `core/test_scanner_dii_gate.py` |
| U5 | price floor / ADV floor / universe order | `core/market.py:34`, profile | $10 / $20M | the population | no | `core/test_market.py` |
| U6 | position sizing | `core/engine_defaults.py` (`risk_pct`, default 0.0, override `TRADING_RISK_PCT`) | flat $10k | dollar risk per trade | no | `test_backtest_paper_parity` pins $10k |
| U7 | exit ladder / fill model | `core/backtester.py`, `core/execution.py` | causal-v1 | anything about how a stop fills | **YES** | flat-book precondition; do not add the superseded hash to `_COMPATIBLE_EXIT_ENGINE_HASHES` |

Rules: **one knob per arm**; never combine two; never tune a knob that another arm changed;
record the exact constant values in the arm's `request.json` plus the `engine_sha256` of every
closed trade in the export (it is stamped per trade — use it to prove the arm ran the code you
think it did).

### 7.2 Sequence for a change

1. Arm report (A0L) exists, calibration gate passed, holdout scored.
2. Hypothesis chosen from §11 C (or a new one, pre-registered before the arm runs).
3. Land the change as its own commit on `self-improve` — constant, docstring rationale, and the
   re-pinned tests *in the same commit*.
4. Re-pin tests that assert literals to assert *relationships* (`TRAIL_GIVEBACK_R * cap`), not
   numbers, or every future tuning breaks them again.
5. Run the variant arm on the pinned universe and window. Compare on: sumR, meanR + CI, net
   meanR after fees, dollars under the fixed-notional model **and** at equal risk per trade,
   exit-reason mix, max drawdown in R.
6. Accept only if: same sign on the holdout; same sign in both split halves; not driven by ≤2
   names; and the effect exceeds the arm's MDE.
7. Write the accept/reject decision with its numbers into `docs/self-improve-findings.md`,
   including the rejected arms (a rejected arm is a result).
8. Ship to `main` only after a human approves, via a clean-worktree run of the test suite
   (`scripts/verify_in_clean_worktree.sh`) so inherited failures are not mistaken for new ones.

### 7.3 Implementation notes (gotchas that will otherwise cost a day)

- `_effective_stop` takes the *nearer* of the structural stop and `entry·(1±cap)`; the
  structural stop must stay intact so charts keep showing the pattern's real levels. Never "fix"
  a cap by editing `_levels`.
- `EngineConfig` is frozen and flat-notional for `.cjs` parity: new sizing must be a
  default-off knob, and it must be applied at `_open_position_locked` (the second, winning size
  call) — `opening_candidate()` sizes the queued signal first and gets overwritten.
- Paper sells are simulated against stored bars; there is no locate. Any short-side result that
  depends on shorting a sub-$10 name is fiction.
- A `stop_loss` exit can have positive PnL (gap-through stop fills at the open). Never assume
  `stop_loss` ⇒ loss; read `daily_marks`.
- Deploying any `core/backtester.py` / `core/execution.py` edit with positions open raises on
  the next bar. Campaign arms must be flat *before* the restart, not after.

---

## 8. Testing a variant without a second 1-year run (the fast path)

A full arm is hours. Most hypotheses are exit-rule questions and can be answered in minutes by
driving the real account over the *exported* trades' own bars:

```python
# per signal: fresh in-memory book (no disk), real _check_exit / trail arming / gap fills
acc = PaperAccount(market="us", txn_cost_pct=0.001, slippage_pct=0.0)
acc.assume_session_open = True
sig.signal_bar_timestamp = <aware datetime>; sig.qty = <qty>; sig.price = <entry open>
acc.queue_position(sig, decision_bar, store)
for bar in bars_after:                      # store.apply_candle each bar
    if acc.pending_entries: acc.fill_pending(sym, "1d", bar, store)
    closed = acc.on_bar(sym, bar, "1d")     # non-empty ⇒ closed
```

Two hard rules:

1. **Calibrate before believing anything**: run it with the shipped rules and require it to
   reproduce the arm's per-trade `r` and `exit_reason` exactly (print `sim / actual / OK|DIFF`
   and a reproduced-N/M count). An uncalibrated simulator produces confident, wrong advice.
2. **Trail direction**: `stop = min(stop, ts) if short else max(stop, ts)`. Inverted, a short's
   trail never tightens, silently degrades to no-trailing, and inflates every variant's R.

Only a hypothesis that survives the simulator gets a full arm. That keeps the campaign at
hours per week instead of hours per question.

---

## 9. Hermes manages the loop

### 9.1 State machine (one step per invocation, resumable)

`experiments/campaign_state.json`:

```json
{"campaign": "self-improve-11_1", "arm": "A0L", "step": "collect",
 "arms_done": [], "pending_approval": null, "started_at": "...", "updated_at": "..."}
```

Steps: `prepare → preflight → launch → poll → collect → analyze → propose → await_approval →
commit → next_arm → report`. `poll` never blocks: it reads `/api/paper/status`, records
`scan_stats.sim_days`, and if `closed_count` has not moved and `sim_days` has not advanced for
20 minutes, it declares the arm **stalled** and writes a diagnostic (stream server down? API
timeout? no new sessions?) rather than silently waiting.

### 9.2 Cadence

| Job | When | What |
|---|---|---|
| `self-improve-step` | every 2 h | advance one step of §9.1 |
| `self-improve-daily-digest` | 21:00 local | post the arm's numbers + open questions to the Discord thread |
| live forward book | business as usual | untouched; the true OOS |

Hermes-side guardrails the step script must enforce, in code (not in prose):

- refuse to launch if either book is non-flat, or the stream port is occupied by another market;
- refuse to commit if `git status --porcelain` shows files outside the arm's declared knob set;
- refuse to publish: never `git push`;
- hard abort the arm after N hours of no `sim_days` progress, and kill the stream server;
- after 3 consecutive failed steps, park the campaign and post one message — no retry storms;
- every artifact path is under `experiments/<arm>/`; nothing writes to `data/` except the pinned
  universe-cache copy (§4.3);
- approval gate: a `propose` step writes `experiments/<arm>/PROPOSAL.md` (hypothesis, diff,
  predicted sign, kill rule) and waits for a human "approve" in chat. Hermes never self-approves
  a strategy change.

### 9.3 What Hermes reports (and does not)

Reports: arm completion, calibration-gate pass/fail, metric table with CIs, MDE, holdout sign,
split-half sign, attribution, and the accept/reject decision with its rationale. It does not
editorialize a small sample into a conclusion, and it does not present an uncalibrated replay.

---

## 10. Deliverables and acceptance criteria

| # | Deliverable | Where | Done when |
|---|---|---|---|
| D1 | This plan, committed on `self-improve` | `docs/self-improve-11_1.md` | committed before the first arm |
| D2 | Arm runner | `scripts/self_improve_run.sh` | launches/collects one arm from `experiments/config/<arm>.json`, idempotent |
| D3 | Analyzer | `scripts/self_improve_analyze.py` | §6 steps 0–11 all emitted; fails closed on calibration |
| D4 | Campaign driver | `scripts/self_improve_step.py` | resumable state machine, guardrails in code |
| D5 | Baseline arm record | `experiments/A0L/` (+ `A0`) | export + signals + report + engine hash recorded |
| D6 | Findings | `docs/self-improve-findings.md` | per-arm table, accept/reject log, mechanical-vs-fitted split |
| D7 | Shipped change (if any) | `main` | holdout + split-half agree, suite green in a clean worktree, human approved |
| D8 | Termination record | `docs/self-improve-findings.md` | §12 criterion met; k (search size), null distribution, DSR at close, unresolved list |

A campaign with **zero** accepted changes and a well-supported "no measurable edge at n=NN" is a
successful campaign. That outcome is more valuable than a knob that improved a total.

---

## 12. Termination policy — the limit is information, not compute

This campaign may run on a local model, so arm-running and analysis are effectively free. That
removes the *effort* cap and changes nothing about the *information* cap. Three quantities stay
finite no matter how much compute is available: **independent trades**, **alpha**, and **unique
out-of-sample sessions**. Free compute can be spent on all three — it buys samples, folds, and
null distributions, never extra trades from the same window.

### 12.1 What free compute legitimately buys (spend it here)

1. **A point-in-time universe** — kills the survivorship bias §4.3 admits to. Build the symbol
   list per rebalance from trailing ADV *in `daily_bars`*, not from today's screener. The data
   supports it: 8,499 symbols with ≥200 bars in 2014, rising to 16,132 in 2026.
2. **A 12-year window** (2014-11 → 2026-10) instead of one year — the only legitimate way to
   buy trades, and it spans 2015–16 chop, 2020 crash, 2022 bear, 2023–26 recovery.
3. **A second, independent sample**: `hourly_bars` (2022-10-24 → 2026-10-30, 13,733 symbols,
   37.4M bars). Daily bars cannot resolve whether a stop or a target was touched first inside a
   session; hourly bars can. That is a different experiment, not a bigger one.
4. **Many out-of-sample folds** instead of one 3-month holdout (§12.3).
5. **A real null distribution** — 1,000 synthetic campaigns on block-bootstrapped returns (§12.2).

### 12.2 What it cannot buy — and why unbounded arms is *worse*

Each arm's mean R has standard error `se = sd/√n`. Selecting the best of k arms biases the
winner's estimate upward by roughly `se · √(2 ln k)`:

| n (trades/arm) | se | k=8 | k=100 | k=1000 |
|---|---|---|---|---|
| 40 (1 year) | 0.216R | **+0.44R** | +0.65R | +0.80R |
| 175 (4 years) | 0.104R | +0.21R | +0.31R | +0.38R |
| 400 (12 years) | 0.069R | +0.14R | +0.21R | +0.25R |

Compare with the MDE at n=40, **0.62R**. At a one-year arm, the bias from searching *eight* arms
already rivals the effect size the arm can detect; searching a thousand guarantees a "winner"
from pure noise. **Free compute makes overfitting cheaper faster than it makes discovery easier.**

So: no hard k cap (the cap was a compute rule and compute is free now), but no unpenalised
winner either. Every candidate is judged against the **best-of-k null**, and the reported winner
carries a **Deflated Sharpe Ratio** — the standard correction for "I searched k times":

- Build the null empirically: re-run the entire search (same arms, same gates, same detector)
  over block-bootstrapped or date-shuffled bars, 1,000 times, and record the distribution of the
  *best* arm's mean R in each synthetic campaign. The real winner must clear its 95th percentile.
- The **multiplicity ledger** is what makes this computable: every arm ever run, including
  abandoned ones, with its hypothesis and result. An uncounted arm is an uncorrected look, and
  the ledger — not the model's memory — is the record.

### 12.3 Validation: purged walk-forward, not a single holdout

One 3-month holdout is 60 sessions of information — a fixed quantity that free compute cannot
enlarge. Use **purged K-fold** instead: 6 folds across the 12-year window, each with an embargo of
at least the longest hold (e.g. 60 sessions) so a trade straddling a boundary cannot leak into the
next fold. That yields 6 non-overlapping OOS windows from the same data. Each fold is smaller, so
quote per-fold n and require the sign to hold in **≥5 of 6 folds** — a stricter, not looser, bar
than "passed the holdout". The live forward book remains the only true out-of-sample and the final
arbiter (kill switch, §12.4.4).

### 12.4 The stop rule (information-based, whichever binds first)

1. **Null test fails.** The best arm's mean R sits inside the 95th percentile of the best-of-k
   null ⇒ nothing was found. Report the search size k and the null, and stop.
2. **No mechanical lever remains.** Everything left is a fitted parameter whose OOS requirement
   exceeds what the data can supply. Ship nothing further; write the unresolved list with the n
   each would need.
3. **Data exhausted.** Every partition examined — 12-year daily, hourly, PH, point-in-time
   universe variants. There is no unexamined sample left to buy.
4. **Live-book kill switch.** If the live book's rolling 20-trade mean R falls below its
   pre-campaign baseline by more than the CI on two consecutive evaluations, revert the last
   accepted change.
5. **6 weeks wall clock** — an operational guard only, so the campaign does not become the
   program.

**The one-line rule:** it stops when the next arm cannot clear the null that k arms create. Not
when the tokens run out — when the information does.

> Practical note for a locally-hosted agent model: nothing above depends on the model's
> discipline. The calibration gate, the multiplicity ledger, and the null test must live in
> `scripts/self_improve_*.py` as code that fails closed. A long campaign driven by a 30B-class
> model will drift from the protocol at some point; the scripts are the safeguard, not the
> prompt.

---

## 11. Risks, and how this plan fails

| Risk | Mitigation |
|---|---|
| Survivorship / today's-liquid universe | stated in every report; `A0-7k` and `A0-500` bracket it |
| One regime | `A0-4y` spans 2022 bear → 2023–26 recovery; per-year tables |
| Overfitting across arms | pre-registration + holdout + split-half + MDE gate; rejected arms published |
| Detector non-determinism (~few units drift per run) | re-run both arms before reading a small P&L gap; report the drift |
| Stream/API failure mid-arm | stall detector, resume via `resolve_stream_start` (`sim_now` resumes the ledger), never restart-from-scratch silently |
| `pytest` truncates `logs/paper_signals_*.jsonl` | snapshot to `experiments/` before any test run |
| Operator book destroyed by reset | §5.3 backups, and U0 ledger override preferred |
| Quiet book read as "broken strategy" | escalation rule (§4.1): buy sample, never loosen detection to manufacture signals |
| Confusing replay with paper | `StreamReplay` has **no DII gate**; never compare a preset number to a paper number |

**How this fails without anyone noticing:** an arm is compared to a baseline captured under a
different universe, a different `engine_sha256`, or a stale export. Guard: every comparison
asserts equal `engine_sha256` (except the arm that intentionally changed it), equal pinned
universe hash, and equal `settings.stream_start`/`duration_days` before printing a delta.

---

## Appendix A — Pre-registered hypothesis register

Write the prediction **before** the arm runs; kill criteria are binding.

| ID | Hypothesis | Mechanism | Prediction | Kill rule |
|---|---|---|---|---|
| H1 | The 8% `STOP_PCT_CEIL` is inside noise for high-ATR names | 8/9 losers at exactly −1.00R; ceiling binds | `A0L` shows `stop_pct/atr_pct` < 1.0 on >40% of trades; removing the ceiling (k×ATR, no cap) improves net meanR | rejected if the gain is carried by ≤2 names, or fails on holdout, or loses in dollars at equal risk |
| H2 | Flat $10k notional makes dollar risk vary ~3:1 with stop width | risk $611–799 in the baseline for the same 10k | equal-risk sizing (`TRADING_RISK_PCT`) leaves meanR unchanged, cuts max DD in R and in dollars | rejected if meanR moves (it should not) — a move means sizing leaks into entries |
| H3 | Next-open fills degrade the pattern's geometry | structural stop is often 10–25% away; entry gap ≈ fraction of stop | median `|entry−signal|/stop` > 0.3 | if ≈0, drop H3 and stop worrying about entry slippage |
| H4 | The DII band removes more edge than noise | 62% of an already-tiny flow is rejected | rejected cohort's net meanR ≥ accepted cohort's | rejected if accepted > rejected by > MDE; report both dollars and R either way |
| H5 | Sub-$10 names are structurally worse | repo precedent: sub-$5 ≈ −0.8R | price buckets monotone in meanR | if non-monotone, keep the floor as-is and drop the sub-$10 expansion |
| H6 | The 2R/2R trail is a brake, not an exit strategy | arming floor = 0R protection until +2R | trail exits are <10% of closes; removing the trail changes little | if trail exits >25%, re-measure give-back with the shipped geometry |
| H7 | Some pattern has negative expectancy | per-pattern n will finally exceed 30 | ≥1 pattern with meanR CI entirely < 0 after FDR | no pattern dropped on n < 30 or without BH control |
| H8 | Long-only/PH constraints hide half the edge | US profile is not long-only; PH is | short-side meanR ≈ long-side, or the side mix explains the book | if the short side is worse, it must survive on liquid names before being disabled |

## Appendix B — Export field map (what the analyzer may trust)

`books[]`: `market, label, currency, long_only, session, running, status, settings, use_stream,
duration_days, cash, equity, open_count, closed_count, exposure, metrics, summary,
account_model, pending_entries, order_events, scan_stats, scan_timing, signal_logs,
open_positions, closed_trades`.

`closed_trades[]`: `symbol, action, pattern, qty, entry, exit, stop, target, pnl (DOLLARS),
pnl_pct, r (computed at export), hold_days (always 0 for paper — ignore), hold_bars,
exit_reason, decision_date, opened/closed (wall clock), sim_opened/sim_closed (bar timestamps),
requested_rules/resolved_rules (incl. `engine_sha256`), time_exit_bars_*, daily_marks,
laya_assessment, chart_annotations`.

`daily_marks[]`: `date, sim_bar, close, unrl_pct, mtm, r, value, status, bars, stop, target` —
one row per session held; the last mark's `close` **is** the exit fill, which reveals which stop
actually fired.

`signal_logs[]`: **only the most recent scan session** is retained (all `ts` within minutes).
Never compute a window-wide rejection rate from it — use the arm's `signals_us.jsonl`.

Trust `closed_trades` + `daily_marks` over `open_positions` (which can be stale/empty).

## Appendix C — Copy-paste day-0 checklist

```sh
cd ~/codes/trading
git switch self-improve && git log --oneline -1
.venv/bin/python -V
.venv/bin/python main.py --check-db --check-db-market us
ss -ltnp | grep -E '8765|8080' || true
systemctl --user is-active trading-web.service
# backups (§5.3)  →  flat-book gate (§5.2)  →  universe pin (§4.3)
# baseline A0 → A0L  → analyzer (§6)  → findings (§10 D6)
```
