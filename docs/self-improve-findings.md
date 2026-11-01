# Self-improve findings

Record for the campaign in `docs/self-improve-11_1.md`. **A rejected arm is a
result.** This file is the decision log: every arm that ran, its numbers, and
the accept/reject call with its rationale. The analyzer appends an arm's
numbers automatically (`<!-- arm:... -->` markers keep it idempotent); humans
write the decisions.

Status: **campaign not started.** No arm has run. Nothing below is a finding.

---

## 0. Pre-campaign baseline (measured 2026-11-01, not quoted from memory)

Read from the operator's live US ledger (`data/cache/paper_account.json`,
read-only) via `PaperAccount.closed_snapshot()` + `trade_r_multiple()`:

| Metric | Value |
|---|---|
| Closed trades | 9 (0 open) |
| Realized cash | −$3,542.31 on $100,000 |
| Winners | 1 (NOW, `take_profit`, +$2,646.84) |
| Losers | 8, all `stop_loss`, all exactly `r = −1.00` |
| Sum R | −4.64 |
| Mean R | −0.516 (sd 1.369, 95% CI −1.56 … +0.54) |
| Risk per trade | $611–$799 |
| Mean hold | 12.2 bars |

These three facts frame every arm:

- **F1** Eight of nine exits are `r = −1.00` to the cent — the 8% stop ceiling
  binds, so pattern-level win rates from that book measure the cap.
- **F2** Removing NOW leaves −$6,189 / −8.00R: at n=9 one trade is the sign.
- **F3** sd ≈ 1.37R ⇒ 59 trades for 80% power at 0.5R, 92 at 0.4R, 163 at
  0.3R, 367 at 0.2R. One 2,000-name year cannot settle a small edge.
- **F4** `pnl` in the export is per-share dollars; only `pnl × qty` is money.
  The calibration gate reconciles `Σ(r × risk) − fees == Δcash` before any
  finding is emitted.

This section is context, not a verdict: the live book is the true
out-of-sample and is never tuned on.

---

## 1. Arm records

Appended by the `analyze` step, one section per arm, each carrying: the
calibration gate, n, mean/median R with 95% CI, net mean R after fees, dollars,
exit mix, hold in bars, the MDE, attribution, gate economics, bucket tables
with BH-controlled q-values, and the simulator's reproduction count.

| Arm | Window | Universe | Rules | Status |
|---|---|---|---|---|
| A0 | 2025-11-03 → 2026-10-30 | 2,000 (ADV ≥ $20M) | shipped defaults | pending |
| A0L | same | same | `pattern_only`, no volume gate | pending |
| A0-500 | same | 500 | shipped defaults | pending |
| A0-7k | same | 7,900 | shipped defaults | pending |
| A0-12y | 2014-11-01 → 2026-10-30 | 2,000 | shipped defaults | pending |
| PH-1y | same as A0 | 244 (whole PH board) | PH profile (long-only) | pending |
| A1…An | same as A0L | same (pinned) | one knob changed from A0L | register with `scripts/self_improve_run.sh variant --arm A1 --knob KEY=VALUE --file PATH` |

Escalation rule: if **A0L closes fewer than 100 trades**, `A0-12y` is mandatory
before any strategy change is proposed. A quiet book is a reason to buy sample,
never a reason to loosen the detector.

Universe bias that every record states in one sentence: findings are
conditional on *liquid-today names* — delisted names are absent (survivorship)
and recently-liquid names are visible before they were tradeable (look-ahead in
the universe, not in the signal).

---

## 2. Accept / reject log

Format for each decision (the driver writes the numeric part, a human writes
the decision):

| Arm | Hypothesis | Decision | Holdout sign | Split-half sign | Effect vs MDE | Commit |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — |

Rules the log enforces (§7.2.6):

- accept only if the holdout agrees in sign, both split halves agree, the
  result is not carried by ≤2 names, and the effect exceeds the arm's MDE;
- a rejected arm is recorded with its numbers, not deleted;
- no pattern is dropped or promoted below n = 30, and no family is judged
  without Benjamini–Hochberg control.

---

## 3. Mechanical vs fitted

Only the first class ships without out-of-sample support (§2.5).

| Class | Examples | Requires |
|---|---|---|
| Mechanical / invariant | stop inside half an ATR is inside the noise; give-back is a fraction of R, never of price; trail direction per side | code review + unit tests |
| Fitted | specific k, specific trail multiple, specific ATR band | holdout + ≥5/6 purged folds + MDE gate |

---

## 4. Multiplicity ledger and the null test

`experiments/multiplicity_ledger.jsonl` records **every** arm ever run,
including abandoned ones: arm, event, hypothesis, knob files, config hash,
engine hash, n, mean R, MDE, decision. `scripts/self_improve_run.sh status`
prints the current search size k.

The winner is judged against a **best-of-k null**: the whole search re-run on
block-bootstrapped or date-shuffled bars, 1,000 times, recording the
distribution of the best arm's mean R. The real winner must clear its 95th
percentile. An uncounted arm is an uncorrected look, and the ledger — not
anyone's memory — is the record.

Bias floor to quote before reading any delta:

| n (trades/arm) | se | k=8 | k=100 | k=1000 |
|---|---|---|---|---|
| 40 (1 year) | 0.216R | +0.44R | +0.65R | +0.80R |
| 175 (4 years) | 0.104R | +0.21R | +0.31R | +0.44R |
| 400 (12 years) | 0.069R | +0.14R | +0.21R | +0.25R |

---

## 5. Termination record (§12)

Appended by the campaign's `report` step when the stop rule fires. The stop
rule is information-based: the campaign stops when the next arm cannot clear
the null that k arms create — not when the tokens run out.

Named stop conditions:

1. **Null test fails** — the best arm's mean R is inside the 95th percentile of
   the best-of-k null. Nothing was found; report k and the null.
2. **No mechanical lever remains** — everything left is a fitted parameter. Ship
   nothing further; write the unresolved list with the n each would need.
3. **Data exhausted** — 12-year daily, hourly, PH and point-in-time universes
   all examined.
4. **Live-book kill switch** — the live book's rolling 20-trade mean R falls
   below its pre-campaign baseline by more than the CI on two consecutive
   evaluations ⇒ revert the last accepted change.
5. **6 weeks wall clock** — operational guard only.

Unresolved list: every hypothesis whose required n exceeds the sample it
received is listed here rather than shipped as a change.

---

## 6. Claims we will not make

- "The strategy works" from a positive total with n < 100.
- "Pattern X is broken" from < 30 trades of pattern X.
- "Removing the gate helped" without both the dollars and the R.
- "The trail is fine" while quoting only winners.
- Anything about intraday fills, borrow, or PH thin-name fills.

---

## 7. How to run one arm (short runbook)

```sh
cd ~/codes/trading
# 0. one-time: the web service must write an arm ledger, not the operator's (U0)
#    restart it with TRADING_PAPER_LEDGER_DIR=$PWD/experiments/ledgers
scripts/self_improve_run.sh prepare   --arm A0L    # config + pinned universe
scripts/self_improve_run.sh preflight --arm A0L    # backups, DB freshness, flat book, ledger gate
scripts/self_improve_run.sh launch    --arm A0L    # reset the arm ledger, pin, census, POST start
# poll until done (or let the driver's poll step do it):
scripts/self_improve_run.sh poll      --arm A0L    # 20 min with no progress ⇒ STALLED.txt + port freed
scripts/self_improve_run.sh collect   --arm A0L    # export + census + ledger, hashed
.venv/bin/python scripts/self_improve_analyze.py --arm A0L \
    --export experiments/A0L/export.json \
    --signals experiments/A0L/signals_stream.jsonl \
    --bars experiments/_bars --out experiments/A0L --fetch-bars --allow-db
# accept/reject -> decisions -> docs/self-improve-findings.md
```

Guardrails a change must clear before the driver commits it:

1. `preflight` refused a non-flat book, the operator's ledger, or stale bars;
2. `experiments/config/<arm>.json` declares the only files the edit may touch
   (`knobs` + `files`), and `git status` shows nothing else;
3. the driver diffed the coder's edit against §7.1 and recorded it
   (`.venv/bin/python scripts/self_improve_step.py --review`);
4. a human wrote `experiments/<arm>/decision.json`;
5. no attribution trailer, and the driver never pushes.

The daily digest (`--digest`, or `self-improve-daily-digest.timer`) appends the
day's numbers and open questions to §2/§5 of this file.

The whole loop is also driven one step at a time by
`scripts/self_improve_step.py` (or the `self-improve-step.timer`); the state
lives in `experiments/campaign_state.json` and is resumable.

**Automated mode.** `self-improve-step.timer` runs the deterministic step
runner every 2 minutes: prepare → preflight → launch → poll (until the book
stops on its own) → collect → analyze → commit → next arm. There is no model in
that path; the guardrails are the scripts. Baseline arms (no declared knob
files) skip the proposal/approval steps and commit only this record — the
approval gate exists for *strategy changes*, and a variant arm still stops at
`await_approval` until a human writes `experiments/<arm>/decision.json`.

**Nothing stops the loop.** A failure is classified and handled by the driver,
never left waiting for a human:

| Failure | Action |
|---|---|
| web service unreachable | restart the unit (bounded wait), retry — never converts to a skipped arm |
| stale `daily_bars` | run `main.py --update-db` once per 30 min window, retry |
| stalled arm (20 min no progress) | free the stream port, stop the book, collect what exists, move on |
| calibration gate failed | arm recorded as `failed_calibration`, next arm launches |
| commit guard refuses a change | change recorded as `change_rejected`, next arm launches |
| anything else | 3 bounded retries, then the arm is skipped and recorded |

Every outcome lands in `experiments/multiplicity_ledger.jsonl`, so an
autonomous skip is still an accounted arm. `--unpark` exists for a human, but
the automated path never needs it.

---

## 8. Known gaps before the first arm

Two §12 instruments are **not implemented yet**. They are research work that
needs the scanner re-run inside the loop, not artifacts of this tooling:

1. **Point-in-time universe (§12.1.1).** `A0-12y` currently pins *today's*
   liquid 2,000, so its 2014–2026 run still carries the survivorship bias
   described in §1. Per-rebalance symbol lists built from trailing ADV in
   `daily_bars` require a scanner that accepts a changing universe; until then
   the 12-year arm answers a different question than the one asked.
2. **Empirical best-of-k null (§12.2).** The multiplicity ledger records k and
   `scripts/self_improve_run.sh status` prints it, but the null distribution of
   the *best* arm's mean R (1,000 block-bootstrapped or date-shuffled
   campaigns, detector and gates re-run) is not produced yet. Until it is,
   the DSR correction cannot be computed and §12.4.1 cannot fire on evidence.

Both are pre-registered as gaps so no report can quietly claim them. The
per-fold table in each arm record is a sign check, not a purged walk-forward;
the folds must be re-run to carry the acceptance gate.

<!-- arm:A0L:c90de5cc1221 -->

# Arm A0L — US analysis

Generated 2026-11-01T21:31:41.969088+00:00
Engine hashes: eecb5d16351cad5c8034a5e85f024040d0b6218bc43e69cf0ebd50f3efcc01df
Ledger: /home/engine-33ai/codes/trading/experiments/ledgers/paper_account.json

> every finding is conditional on 'liquid-today names': the pinned universe came from today's screener, so delisted names are absent (survivorship) and recent liquidity is visible before it existed (look-ahead in the universe, not in the signal)

## §6.0 Calibration gate

- passed: **yes**
- Σ(r × risk) = -7018.81, fees = 215.35, Δcash = -7234.10, residual = -0.05 (tolerance 0.12)
- per-trade hurdle: 0.03R (median stop 0.06)

## §6.1 Metrics and exit mix

| metric | value |
|---|---|
| n | 11 |
| win% | 18.2 |
| profit factor | 0.23 |
| mean R | -0.80 (sd 2.45) |
| 95% CI | -2.44 … 0.85 |
| net mean R (after fees) | -0.83 |
| sum R | -8.75 |
| dollars | -7234.10 |
| hold (bars, median) | 9.0 |

Exit mix: `{"stop_loss": 9, "take_profit": 2}`

## §6.2 Uniformity fingerprint

- 8 trades at |r + 1| < 0.001; 9 losers with 7 distinct exit values
- loser exits are not uniform in R

## §6.3 Stop realism vs ATR14

- stop/ATR ratio min 0.85 / median 1.50 / max 1.68 (n=11)
- inside one ATR: 1 (9.1%); inside half an ATR: 0

## §6.4 Entry-bar adverse excursion

- median 0.02 of price, max 0.06
- 0 fills had the stop inside the entry bar (placement defect, not a pattern failure)

## §6.5 Direction without the stop (MFE)

| window | n | median R | ≥1R | ≥2R | ≥1R then lost |
|---|---|---|---|---|---|
| mfe_5b | 11 | 0.90 | 5 | 0 | 3 |
| mfe_10b | 11 | 1.05 | 6 | 0 | 4 |
| mfe_20b | 11 | 1.32 | 8 | 3 | 6 |

Reading: 6/11 trades reached >= 1R without the stop: entries are fine and any defect is in the exit engine

## §6.6 Winner give-back

- trail 2.00R arm / 2.00R give-back ⇒ first trail stop at 0.00R
- mean give-back: winners 0.00R, stops 1.96R, max 6.39R

## §6.7 Fill vs signal price

- median gap 0.00 of price = 0.07× the stop (n=11); 0 gaps beyond one stop

## §6.8 Attribution

- EFOR is 35% of |P&L|; lead with the residual (n=10, -3192.82)
- total -7234.10, residual -3192.82 over n=10 (mean R -0.22)

## §6.9 Gate economics

- stream rows 61: 11 accepted, 39 rejected
- by gate: `{"dii": 32, "min_price": 7}`
- DII: by side `{"SELL": 14, "BUY": 18}`, median rejected bulls 67.95, directions `{"SELL/below-band": 4, "SELL/above-band": 10, "BUY/below-band": 3, "BUY/above-band": 15}`
- accepted cohort: n=11, mean R -0.80, sd 2.45, sum -8.75, skipped `{}`
- rejected cohort: n=0, mean R —, sd —, sum —, skipped `{"unfilled_or_unresolved": 39}`
- verdict: insufficient replayed rows in one cohort

## §6.10 Bucket tables (BH-controlled)

### pattern

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| double_bottom | 4 | -2.38 | -2.41 | 0.0 | [-6.77, 2.01] | 0.366 | no |
| double_top | 4 | 0.04 | 0.01 | 25.0 | [-3.28, 3.36] | 0.970 | no |
| descending_channel | 2 | 0.80 | 0.75 | 50.0 | [-22.04, 23.64] | — | no |
| falling_wedge | 1 | -1.00 | -1.04 | 0.0 | [—, —] | — | no |

### side

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| BUY | 6 | -1.32 | -1.36 | 16.7 | [-4.39, 1.75] | 0.638 | no |
| SELL | 5 | -0.17 | -0.20 | 20.0 | [-2.48, 2.15] | 0.852 | no |

### price

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 10-20 | 6 | -0.40 | -0.44 | 16.7 | [-1.94, 1.14] | 0.533 | no |
| 100+ | 2 | 1.09 | 1.04 | 50.0 | [-25.42, 27.59] | — | no |
| 20-50 | 2 | -3.76 | -3.79 | 0.0 | [-38.79, 31.27] | — | no |
| 50-100 | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |

### atr

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 0.02-0.04 | 4 | 0.04 | 0.00 | 25.0 | [-3.28, 3.36] | 0.970 | no |
| 0.04-0.06 | 4 | -2.38 | -2.41 | 0.0 | [-6.77, 2.01] | 0.366 | no |
| 0.06-0.1 | 2 | -1.00 | -1.03 | 0.0 | [-1.00, -1.00] | — | no |
| 0-0.02 | 1 | 2.60 | 2.53 | 100.0 | [—, —] | — | no |

### adv

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 2e+07-5e+07 | 5 | -1.27 | -1.30 | 20.0 | [-5.54, 3.01] | 0.884 | no |
| 0-1e+07 | 3 | 0.20 | 0.15 | 33.3 | [-4.96, 5.35] | 0.884 | no |
| 5e+07-2e+08 | 2 | -1.00 | -1.04 | 0.0 | [-1.00, -1.00] | — | no |
| 2e+08+ | 1 | -1.00 | -1.04 | 0.0 | [—, —] | — | no |

Policy: no pattern is dropped or promoted below n=30, and every p-value is BH-controlled across its own family; bucket before thresholding

## §6.11 Power statement

- at n=11, sd=2.45R the smallest detectable effect is 2.27R; anything smaller is unresolved at this n
- n needed: `{"0.5R": 189, "0.4R": 296, "0.3R": 525, "0.2R": 1182}`

## §4.2 Validation signs

| split | n | mean R | sign |
|---|---|---|---|
| odd sessions | 5 | -0.17 | - |
| even sessions | 6 | -1.32 | - |
| first half | 5 | -0.55 | - |
| second half | 6 | -1.00 | - |
| holdout 2026-08-01+ | 1 | -1.00 | - |

Folds (sign must hold in ≥5 of 6):

| fold | from | to | n | mean R | sign |
|---|---|---|---|---|---|
| 1 | 2025-12-01 | 2026-01-19 | 3 | 1.59 | + |
| 2 | 2026-01-19 | 2026-03-10 | 1 | -1.00 | - |
| 3 | 2026-03-10 | 2026-04-28 | 1 | -6.51 | - |
| 4 | 2026-04-28 | 2026-06-17 | 5 | -1.00 | - |
| 5 | 2026-06-17 | 2026-08-05 | 0 | — | n/a |
| 6 | 2026-08-05 | 2026-09-24 | 1 | -1.00 | - |

- split-half agree: yes; fold agreement 4/6 (rule met: no)
- per-fold means from one run are not a purged walk-forward: the folds must be re-run to carry the acceptance gate

## §6.12 Claims we will not make

- "The strategy works" from a positive total with n < 100.
- "Pattern X is broken" from < 30 trades of pattern X.
- "Removing the gate helped" without both the dollars and the R.
- "The trail is fine" while quoting only winners.
- Anything about intraday fills, borrow, or PH thin-name fills.

### §8 Simulator calibration

- reproduced 11/11 trades (calibrated: yes)

<!-- arm:A0:135b58733243 -->

# Arm A0 — US analysis

Generated 2026-11-01T22:16:58.811042+00:00
Engine hashes: eecb5d16351cad5c8034a5e85f024040d0b6218bc43e69cf0ebd50f3efcc01df
Ledger: /home/engine-33ai/codes/trading/experiments/ledgers/paper_account.json

> every finding is conditional on 'liquid-today names': the pinned universe came from today's screener, so delisted names are absent (survivorship) and recent liquidity is visible before it existed (look-ahead in the universe, not in the signal)

## §6.0 Calibration gate

- passed: **yes**
- Σ(r × risk) = -1522.26, fees = 39.99, Δcash = -1562.25, residual = 0.01 (tolerance 0.03)
- per-trade hurdle: 0.03R (median stop 0.08)

## §6.1 Metrics and exit mix

| metric | value |
|---|---|
| n | 2 |
| win% | 0.0 |
| profit factor | 0.00 |
| mean R | -1.00 (sd 0.00) |
| 95% CI | -1.00 … -1.00 |
| net mean R (after fees) | -1.03 |
| sum R | -2.00 |
| dollars | -1562.25 |
| hold (bars, median) | 8.5 |

Exit mix: `{"stop_loss": 2}`

## §6.2 Uniformity fingerprint

- 2 trades at |r + 1| < 0.001; 2 losers with 2 distinct exit values
- 2/2 losers filled at exactly -1.00R — the stop cap, not the pattern, is the binding constraint; per-pattern win rates below measure the cap

## §6.3 Stop realism vs ATR14

- stop/ATR ratio min 0.85 / median 1.18 / max 1.50 (n=2)
- inside one ATR: 1 (50.0%); inside half an ATR: 0

## §6.4 Entry-bar adverse excursion

- median 0.04 of price, max 0.06
- 0 fills had the stop inside the entry bar (placement defect, not a pattern failure)

## §6.5 Direction without the stop (MFE)

| window | n | median R | ≥1R | ≥2R | ≥1R then lost |
|---|---|---|---|---|---|
| mfe_5b | 2 | 0.27 | 1 | 0 | 1 |
| mfe_10b | 2 | 1.36 | 2 | 0 | 2 |
| mfe_20b | 2 | 1.77 | 2 | 1 | 2 |

Reading: 2/2 trades reached >= 1R without the stop: entries are fine and any defect is in the exit engine

## §6.6 Winner give-back

- trail 2.00R arm / 2.00R give-back ⇒ first trail stop at 0.00R
- mean give-back: winners —R, stops 1.17R, max 2.01R

## §6.7 Fill vs signal price

- median gap 0.01 of price = 0.18× the stop (n=2); 0 gaps beyond one stop

## §6.8 Attribution

- IE is 53% of |P&L|; lead with the residual (n=1, -742.04)
- total -1562.25, residual -742.04 over n=1 (mean R -1.00)

## §6.9 Gate economics

- stream rows 52: 2 accepted, 48 rejected
- by gate: `{"volume": 9, "dii": 32, "min_price": 7}`
- DII: by side `{"SELL": 14, "BUY": 18}`, median rejected bulls 67.95, directions `{"SELL/below-band": 4, "SELL/above-band": 10, "BUY/below-band": 3, "BUY/above-band": 15}`
- accepted cohort: n=2, mean R -1.00, sd 0.00, sum -2.00, skipped `{}`
- rejected cohort: n=46, mean R -0.20, sd 1.92, sum -9.41, skipped `{"still open at the end of the bars": 2}`
- verdict: the gate shows no demonstrated selection edge at this n — it costs sample size; quote both dollars and R before advising removal

## §6.10 Bucket tables (BH-controlled)

### pattern

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| descending_channel | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |
| double_bottom | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |

### side

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| BUY | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |
| SELL | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |

### price

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 10-20 | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |
| 50-100 | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |

### atr

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 0.04-0.06 | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |
| 0.06-0.1 | 1 | -1.00 | -1.03 | 0.0 | [—, —] | — | no |

### adv

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|
| 2e+07-5e+07 | 2 | -1.00 | -1.03 | 0.0 | [-1.00, -1.00] | — | no |

Policy: no pattern is dropped or promoted below n=30, and every p-value is BH-controlled across its own family; bucket before thresholding

## §6.11 Power statement

- n is too small to state a minimum detectable effect
- n needed: `{"0.5R": null, "0.4R": null, "0.3R": null, "0.2R": null}`

## §4.2 Validation signs

| split | n | mean R | sign |
|---|---|---|---|
| odd sessions | 1 | -1.00 | - |
| even sessions | 1 | -1.00 | - |
| first half | 1 | -1.00 | - |
| second half | 1 | -1.00 | - |
| holdout 2026-08-01+ | 0 | — | n/a |

Folds (sign must hold in ≥5 of 6):

| fold | from | to | n | mean R | sign |
|---|---|---|---|---|---|
| 1 | 2026-05-18 | 2026-05-21 | 1 | -1.00 | - |
| 2 | 2026-05-21 | 2026-05-25 | 0 | — | n/a |
| 3 | 2026-05-25 | 2026-05-29 | 0 | — | n/a |
| 4 | 2026-05-29 | 2026-06-02 | 0 | — | n/a |
| 5 | 2026-06-02 | 2026-06-06 | 0 | — | n/a |
| 6 | 2026-06-06 | 2026-06-10 | 1 | -1.00 | - |

- split-half agree: yes; fold agreement 2/6 (rule met: no)
- per-fold means from one run are not a purged walk-forward: the folds must be re-run to carry the acceptance gate

## §6.12 Claims we will not make

- "The strategy works" from a positive total with n < 100.
- "Pattern X is broken" from < 30 trades of pattern X.
- "Removing the gate helped" without both the dollars and the R.
- "The trail is fine" while quoting only winners.
- Anything about intraday fills, borrow, or PH thin-name fills.

### §8 Simulator calibration

- reproduced 2/2 trades (calibrated: yes)

<!-- arm:A0-500:23426429457e -->

# Arm A0-500 — US analysis

Generated 2026-11-01T22:52:34.758994+00:00
Engine hashes: —
Ledger: /home/engine-33ai/codes/trading/experiments/ledgers/paper_account.json

> every finding is conditional on 'liquid-today names': the pinned universe came from today's screener, so delisted names are absent (survivorship) and recent liquidity is visible before it existed (look-ahead in the universe, not in the signal)

## §6.0 Calibration gate

- passed: **yes**
- Σ(r × risk) = 0.00, fees = 0.00, Δcash = 0.00, residual = 0.00 (tolerance 0.02)
- per-trade hurdle: —R (median stop —)

## §6.1 Metrics and exit mix

| metric | value |
|---|---|
| n | 0 |
| win% | — |
| profit factor | — |
| mean R | — (sd —) |
| 95% CI | — … — |
| net mean R (after fees) | — |
| sum R | — |
| dollars | 0.00 |
| hold (bars, median) | — |

Exit mix: `{}`

## §6.2 Uniformity fingerprint

- 0 trades at |r + 1| < 0.001; 0 losers with 0 distinct exit values
- loser exits are not uniform in R

## §6.5 Direction without the stop (MFE)

| window | n | median R | ≥1R | ≥2R | ≥1R then lost |
|---|---|---|---|---|---|
| mfe_5b | 0 | — | 0 | 0 | 0 |
| mfe_10b | 0 | — | 0 | 0 | 0 |
| mfe_20b | 0 | — | 0 | 0 | 0 |

Reading: no bars — direction not measured

## §6.6 Winner give-back

- trail —R arm / —R give-back ⇒ first trail stop at —R
- mean give-back: winners —R, stops —R, max —R

## §6.7 Fill vs signal price

- median gap — of price = —× the stop (n=0); 0 gaps beyond one stop

## §6.8 Attribution

- no closed trades: the book is empty for this arm
- total 0.00, residual 0.00 over n=0 (mean R —)

## §6.9 Gate economics

- stream rows 8: 0 accepted, 8 rejected
- by gate: `{"dii": 6, "min_price": 1, "volume": 1}`
- DII: by side `{"SELL": 3, "BUY": 3}`, median rejected bulls 77.50, directions `{"SELL/above-band": 3, "BUY/above-band": 3}`
- simulator is not calibrated against this arm (no per-trade r reproduction): cohort means are not emitted

## §6.10 Bucket tables (BH-controlled)

### pattern

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|

### side

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|

### price

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|

### atr

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|

### adv

| bucket | n | mean R | net mean R | win% | 95% CI | q | resolvable |
|---|---|---|---|---|---|---|---|

Policy: no pattern is dropped or promoted below n=30, and every p-value is BH-controlled across its own family; bucket before thresholding

## §6.11 Power statement

- n is too small to state a minimum detectable effect
- n needed: `{"0.5R": null, "0.4R": null, "0.3R": null, "0.2R": null}`

## §6.12 Claims we will not make

- "The strategy works" from a positive total with n < 100.
- "Pattern X is broken" from < 30 trades of pattern X.
- "Removing the gate helped" without both the dollars and the R.
- "The trail is fine" while quoting only winners.
- Anything about intraday fills, borrow, or PH thin-name fills.

### §8 Simulator calibration

- reproduced 0/0 trades (calibrated: no)
