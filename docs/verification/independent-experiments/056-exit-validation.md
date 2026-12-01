# Experiment 056 exit validation

Long mean reversion was the only rule with positive realized expectancy in every window. Keep it as a standalone research result. The zero-line trend exit improved the win rate in each window, but its recent expectancy was slightly worse than the original trend rule and its drawdown was larger. Keep the zero-line exit as a research comparison.

## Results

The replay used 823 of 991 symbols. It excluded 112 for price-basis mismatches, 11 for insufficient daily-open coverage, and 45 for insufficient earlier warm-up. The original-period baseline counts and realized P&L reconcile to the included saved trades plus the corrected AMCR replay.

| Window | Rule | Closed trades | Win rate | Profit factor | Expectancy | Realized P&L | Max drawdown |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mar–Nov 2025 | Trend exit +1 | 2,484 | 35.14% | 1.27 | $88 | +$220K | $101K |
| Mar–Nov 2025 | Trend exit zero | 2,156 | 47.82% | 1.48 | $173 | +$373K | $120K |
| Mar–Nov 2025 | Long reversion | 984 | 49.59% | 1.09 | $34 | +$34K | $376K |
| Nov 2025–Nov 2026 | Trend exit +1 | 3,207 | 35.33% | 1.04 | $13 | +$42K | $251K |
| Nov 2025–Nov 2026 | Trend exit zero | 2,779 | 48.29% | 1.16 | $68 | +$188K | $242K |
| Nov 2025–Nov 2026 | Long reversion | 1,183 | 50.97% | 1.18 | $66 | +$78K | $155K |
| Jun–Nov 2026 | Trend exit +1 | 1,552 | 31.12% | 0.67 | −$120 | −$187K | $214K |
| Jun–Nov 2026 | Trend exit zero | 1,310 | 43.51% | 0.74 | −$122 | −$160K | $251K |
| Jun–Nov 2026 | Long reversion | 580 | 50.17% | 1.26 | $104 | +$60K | $155K |

Long reversion's earlier drawdown of $376K on $2.73M peak committed basis still warrants a separate cash-constrained test. The June–November window ended with $26K in marked net P&L after including open positions.

## Method

The comparison uses the frozen US data from batch `9debadd9d771407a8098b55cabc7a1bb`. Both trend runs use the original entry, the original costs and sizing, and the 20-session cap. One exits on a completed 4h close at or below +1 Z, and the other waits for a close at or below zero. Long mean reversion runs as its own comparison. Each window starts flat, with the preceding bars available to warm the indicator.

The later window overlaps the original period. Its trades can differ from grouping the original trades by entry date because it starts flat on June 1.

The price-basis screen requires a daily opening reference for at least 95% of a symbol’s frozen 4h bars. On every matched session, the 4h and daily opens must agree within 2% or two cents, whichever is larger. The matched universe has at least 50 warm-up bars before March 2025 and data in each comparison window. The code records the first mismatch per excluded symbol. The screen uses the full frozen tape and its current-universe snapshot, so the earlier dates are a historical comparison with look-ahead in universe selection. Open agreement checks the price basis between two streams and cannot detect adjustments missing from both.

For AMCR, the runner multiplies pre-split OHLC by five and divides volume by five on a replay copy. The saved daily opens confirm the scale on both sides of the January 15, 2026 trading date. [Amcor’s split announcement](https://www.amcor.com/media/news/amcor-completes-one-for-five-reverse-stock-split)

## Reproduce

```bash
.venv/bin/python -m scripts.review_experiment_056 9debadd9d771407a8098b55cabc7a1bb \
  --earlier-start 2025-03-01 --later-start 2026-06-01
```

The runner reads SQLite in query-only mode. The JSON includes the included symbols, exclusion reasons, input and code digests, and the after-cost metrics for each rule. Realized P&L excludes open positions at the end of the window. Drawdown uses the marked P&L curve across independent fixed-notional trades, with no shared cash cap.

## Cash-limited comparison and forward sample

Each rule also reports a `cash_limited` account. The account starts with the request's initial cash, reserves the same position budget for each accepted signal, and admits simultaneous orders in alphabetical symbol order. It includes open holdings in ending equity and measures drawdown at available 4h marks. The allocator uses entry opportunities and fills from the underlying independent replay, including its suppression of repeat entries while that replay holds a symbol.

Register a forward sample before its first session. The runner writes a new plan containing the dates, eligible symbols, seed dataset digest, code digests, execution settings, and endpoint request. It selects symbols from information in the completed seed and starts on the next US session after the registration date.

```bash
.venv/bin/python -m scripts.review_experiment_056 0ee9d04ae3434ed8ba7fb9a26e6e1bb8 \
  --freeze runs/experiment-056-validation/056-forward-plan.json --forward-sessions 60
```

After the final US session closes, submit the plan's `batch_request` to `POST /api/experiments/runs` and wait for the batch to complete. Score that batch with the registered code:

```bash
.venv/bin/python -m scripts.review_experiment_056 FORWARD_BATCH_ID \
  --forward-plan runs/experiment-056-validation/056-forward-plan.json
```

The runner preserves the seed warm-up bars and checks the saved forward tape against the frozen symbol list and price basis. Missing symbols are reported. The saved history provider still determines corporate action and delisting coverage, and simulated fills are subject to the replay's volume check. Use after-cost ending equity as the primary metric and inspect drawdown and data coverage before interpreting the comparison.

## Source-focused confirmation and ETF study

`scripts.review_experiment_056_source` runs a separate registered window after the original forward plan. The trend books share their US equity universe, three-close entry and +1 exit. The confirmation book also requires both Z readings above +2 at the entry decision. It uses the latest available completed same-session 1h reading. An alignment that arrives later leaves the original decision unchanged.

For SPY and QQQ, compare the ±1.6 lesson thresholds with ±2 using the same 50-bar lookback, EMA 3, adverse ±2.5 and first objective at zero. Long and short results are separate. Across all books, the 20-session cap and next-open execution are replay assumptions. Divergence remains an observation in the original experiment.

After the registered window closes, submit the plan's `batch_request` to `POST /api/experiments/runs`. Then score the saved batch:

```bash
.venv/bin/python -m scripts.review_experiment_056_source \
  runs/experiment-056-validation/056-source-forward-plan.json --batch SAVED_BATCH_ID
```

To score shorts, add `--borrow-csv PATH` with archived broker locate snapshots. The CSV columns are `symbol,known_at,expires_at,available_shares,annual_rate`. Timestamps are Unix seconds and rates are decimal annual rates. A locate must be known by signal time, cover the requested quantity through the next open, and fit the plan's annual borrow-rate cap. The replay charges the cap and reports blocked candidates. Results without borrow data leave short win rate unscored. Short results use fixed notional and do not model recall or a margin account. The report includes win rate, trade count, net P&L, drawdown, long cash accounts and per-symbol data coverage.
