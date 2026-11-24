"""Reviewed, explicit per-source adapters; missing rules remain blockers.

The catalog identifies the daily entry trigger and execution policy for each research strategy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from core.experiments.trade_dna import trade_dna_setup
from core.experiments.trendlines import trendline_setups
from indicators._math import dema, ema, supertrend_arrays, wilder_atr

VERSION = "experiments-v3"
RESEARCH_HOLD_BARS = 20
RESEARCH_NOTE = (
    "One fixed-notional position per symbol and variant. Enter at the next eligible open "
    "and schedule an exit after 20 sessions. Short entries require US assumed borrow."
)
TRADE_DNA_POLICY = "trade-dna-weekly-daily-v1"
PYRAMID_POLICY = "bearish-pullback-two-legs-v1"
SETUP_POLICY = "daily-setup-exits-v1"
MEASUREMENT_POLICY = "daily-measurements-v1"
EVENT_POLICY = "daily-events-v1"
FITNESS = {331, 350, 374, 412, 418, 429, 432, 439}


@dataclass
class Variant:
    name: str
    warmup: int
    entry: np.ndarray
    exit: np.ndarray
    evidence: Callable[[int], dict]
    kind: str = "event-study"
    policy: dict = field(default_factory=dict)


SPECS = {
    40: {
        "scope": "SPY daily 20-session breakout / 10-session low or 2.5 ATR trail",
        "kind": "trades", "markets": ["us"], "symbols": ["SPY"],
        "parameters": {"entry_window": 20, "exit_window": 10, "atr_period": 14,
                       "trail_atr": 2.5, "risk_fraction": 0.005, "exposure_cap": 1.0},
        "assumptions": ["Wilder ATR; trailing high-water mark uses completed closes.",
                        "Test the prior stop at the close, then update the trail for the next decision.",
                        "Close exits fill next open; gaps can exceed planned risk.",
                        "Whole shares, finite cash, no leverage; the first eligible date may arm an entry."],
        "limitations": ["Implements the visible SPY example; external hosted-skill automation is not included."],
    },
    406: {
        "scope": "Four source EMA panels, evaluated as separate long-only accounts",
        "kind": "trades", "markets": ["us", "ph"],
        "parameters": {"pairs": [[10, 50], [8, 21], [20, 50]], "or_panel": [10, 50, 100]},
        "assumptions": ["Daily close EMA, adjust=False seeded at the first available close.",
                        "Warm-up is five times the slowest EMA length, plus a prior bar.",
                        "Next-open fills; one position per symbol/variant, no duplicate entry while held.",
                        "The fourth panel preserves cross-up OR close above EMA100.",
                        "Independent fixed-notional positions; no invented protective stop or target."],
        "limitations": ["Each variant is a separate comparison; their capital and P&L are not pooled.",
                        "Finite portfolio cash/exposure constraints are not modeled for these panels."],
    },
    48: {
        "scope": "Completed three-candle FVG geometry and midpoint references only",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"outer_bars": 3, "minimum_gap": 0, "outcome_horizons": [5, 20]},
        "assumptions": ["Daily stock candles; strict outer-wick non-overlap, no extra size filter.",
                        "Forward returns start at the next observed open and are descriptive outcomes."],
        "limitations": ["Trade entry, stop/invalidation ambiguities, retest policy and sizing remain blocked.",
                        "A geometric gap is not evidence of resting orders or guaranteed future filling."],
    },
    56: {
        "scope": "Rolling Z-score extreme and trend-context observations only",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"lookback": 50, "smoothing": 3, "extreme": 2,
                       "trend_level": 1, "std_ddof": 1, "outcome_horizons": [5, 20]},
        "assumptions": ["Daily close; sample rolling standard deviation, EMA3 adjust=False.",
                        "Observe fresh threshold entries; no unverified momentum-column formula is inferred."],
        "limitations": ["Momentum-color confirmation, divergence pivots, dynamic Z-stop and trading exits remain blocked.",
                        "Z-score extremes are not calibrated reversal probabilities."],
    },
    145: {
        "scope": "Rolling Z-score baseline; mean-reversion and trend feature studies",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"lookback": 50, "smoothing": 3, "extreme": 2,
                       "trend_level": 1, "std_ddof": 1, "outcome_horizons": [5, 20]},
        "assumptions": ["Daily close, sample deviation and EMA3; emit fresh threshold observations only."],
        "limitations": ["Only the defined score component runs; unspecified momentum, divergence and order policies remain blocked."],
    },
    353: {
        "scope": "20/50/100 EMA alignment observations, without invented pullback entries",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"periods": [20, 50, 100], "outcome_horizons": [5, 20]},
        "assumptions": ["Daily close EMA seeded at first available close; 501-bar warm-up.",
                        "Record a fresh bullish 20>50>100 alignment; persistent alignment is not a fresh cross."],
        "limitations": ["The source's pullback confirmation, stops and exits are unspecified; trading remains blocked."],
    },
    368: {
        "scope": "Source 50/200 averages and prior-20-session Donchian observations",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"averages": [50, 200], "donchian": 20, "outcome_horizons": [5, 20]},
        "assumptions": ["Simple 50/200 averages as an explicit moving-average convention.",
                        "Donchian comparison excludes the signal bar and uses a completed closing break."],
        "limitations": ["The opinion grades and other indicators are not implemented as trade rules; exits are unspecified."],
    },
}

for _number in (385, 433):
    SPECS[_number] = {
        "scope": "OHLC candle anatomy measurements only; pressure labels are not orders",
        "kind": "event-study", "markets": ["us", "ph"],
        "parameters": {"body": "abs(close-open)", "upper_wick": "high-max(open,close)",
                       "lower_wick": "min(open,close)-low"},
        "assumptions": ["Measure each completed daily candle without inventing a rejection threshold."],
        "limitations": ["No support/resistance classifier, entry, exit or forecast direction is inferred.",
                        "OHLC measurements cannot identify trader intent or future control."],
    }

for _number, _scope, _parameters, _limitations in (
    (4, "EMA34 high/close/low channel measurements only", {"ema_period":34,"sources":["high","close","low"]},
     ["Volume profile, sector data, volatility formulas and trading rules remain blocked."]),
    (25, "9/20/50 EMA chart-layout measurements only", {"ema_periods":[9,20,50]},
     ["Session VWAP requires intraday data/reset definitions; pullback trading is not implemented."]),
    (110, "Completed prior-day high/low/midpoint references only", {"reference":"previous completed daily bar"},
     ["The intraday midpoint-before-boundary sequence, candle detector and volume baseline remain blocked."]),
    (120, "Stochastic 5/3/3 measurements only", {"k_length":5,"k_smoothing":3,"d_smoothing":3},
     ["Trendline anchors, extreme thresholds and bounce/break trading rules remain blocked."]),
    (167, "Stochastic 5/3/3 component of the repost only", {"k_length":5,"k_smoothing":3,"d_smoothing":3},
     ["Shared tutorial with source120: not independent evidence. Trendline trading remains blocked."]),
    (184, "Writeup-defined three-candle FVG geometry only", {"outer_bars":3,"minimum_gap":0,"outcome_horizons":[5,20]},
     ["The geometry is the writeup's additional research definition, not an exact numerical video rule.",
      "Resting-order claims, retests, invalidation and trade execution remain unverified/blocked."]),
    (258, "DEMA200 measurements from the surviving lesson only", {"dema_length":200},
     ["The truncated Supertrend configuration, all entries and exits remain blocked."]),
    (311, "DEMA200 measurements only", {"dema_length":200,"source":"close"},
     ["Supertrend settings and signal-location stop are unresolved; no side-of-DEMA entry filter is invented."]),
    (394, "MACD12/26/9 measurements only", {"fast":12,"slow":26,"signal":9},
     ["Session VWAP, volume/candle thresholds and the combined trade policy remain unresolved."]),
    (400, "Nine-period SMA context measurements only", {"sma_period":9},
     ["Active-session/volume thresholds, reversal-candle definitions and trading rules remain blocked."]),
    (414, "Bullish EMA9/21 arming-cross observations only", {"fast":9,"slow":21,"outcome_horizons":[5,20]},
     ["The crossover is explicitly not an entry. Retest/hold, expiry and risk/exit policies remain blocked."]),
    (431, "Bearish EMA50/200 context-cross observations only", {"fast":50,"slow":200,"outcome_horizons":[5,20]},
     ["BOS hierarchy, the unnamed curve, pullback entries, pyramiding and exits remain blocked."]),
):
    SPECS[_number] = {
        "scope":_scope, "kind":"event-study", "markets":["us","ph"], "parameters":_parameters,
        "assumptions":["Measure the defined component on completed daily stock bars; this does not reproduce an intraday trading sequence.",
                       "Close source where unspecified; recursive EMA/DEMA seeded at the first available close with five-period-length warm-up.",
                       "Neutral measurements have no inferred trade or forecast direction."],
        "limitations":_limitations,
    }

SPECS[115] = {
    "adapter_version": "experiments-v4",
    "scope": "Trade DNA bearish engulfing at resistance · weekly/daily adaptation",
    "kind": "trades", "markets": ["us"], "requires_borrow": True,
    "family_id": "trade-dna-resistance", "policy_id": TRADE_DNA_POLICY,
    "source_strategy_implemented": False,
    "tested_label": "Weekly resistance rejection · daily bearish engulfing · short to prior support",
    "parameters": {"context": "completed weekly swings", "confirmation": "daily close", "level_lookback_weeks": 12, "swing_neighbors": 1, "resistance_tolerance_pct": 1,
                   "consolidation_bars": 2, "body_mean_bars": 20, "stop_buffer_pct": 0.1, "minimum_reward_risk": 1},
    "assumptions": [
        "Use confirmed swings from the preceding 12 completed weeks. Both neighboring weeks must have closed before consolidation starts.",
        "Require two overlapping daily candles closing within 1% of resistance, a touch of resistance, and a bearish real body engulfing the preceding bullish body and at least the prior 20-body mean.",
        "Enter at the next session open with assumed borrow. Require at least 1R of room at confirmation and fill.",
        "Set the stop 0.1% above the higher of resistance and the three-bar setup high. Target the nearest confirmed weekly swing low below the signal close.",
        "Stop and target activate on entry. Gaps execute at the open, both levels touched executes the stop first, and insufficient exit liquidity retries at the next open."
    ],
    "limitations": ["The lesson leaves timeframe pairing, level selection, thresholds and sizing discretionary. These weekly/daily equity rules are a versioned interpretation."],
}
# Source folders may share exactly the same tested formula and execution policy.
RESEARCH_FAMILIES = (
    ((4,), "ema34-slope", "Fresh positive or negative EMA34 close slope"),
    ((25,), "ema9-20", "EMA9 crosses EMA20 in either direction"),
    ((48, 184), "outer-wick-gap", "Three-bar outer-wick gap, in the gap direction"),
    ((56, 145), "smoothed-z", "Smoothed Z enters ±2 (fade) or exceeds +1 (long trend)"),
    ((110,), "prior-range", "Fresh close above prior high or below prior low"),
    ((385, 433), "candle-color", "Direction changes between successive non-doji candles"),
    ((120, 167), "stochastic-cross", "Stochastic 5/3/3 K crosses D"),
    ((258, 311), "dema200-cross", "Close crosses DEMA200"),
    ((353,), "ema-alignment", "Fresh bullish EMA20 > EMA50 > EMA100 alignment"),
    ((368,), "sma-and-donchian", "SMA50/200 crosses or prior-20 range breaks in separate books"),
    ((394,), "macd-cross", "MACD12/26 crosses its EMA9 signal"),
    ((400,), "sma9-cross", "Close crosses SMA9"),
    ((414,), "ema9-21-up", "Buy on EMA9 crossing above EMA21"),
    ((431,), "ema50-200-cross", "Long on EMA50 crossing above EMA200 or short on a cross below"),
)
SOURCE_GAPS = {
    4: "The EMA channel supplies context alongside participation, volatility and sector information.",
    25: "The lesson looks for bullish pullbacks. The crossover omits VWAP, EMA50 and pullback confirmation and adds shorts.",
    48: "The lesson waits for a gap revisit and illustrates midpoint entry or intraday rejection, a recent-high objective and ambiguous stops.",
    184: "The three-bar geometry comes from the writeup. Entry and invalidation are unspecified.",
    56: "Threshold crossings omit momentum, persistence, divergence, higher-timeframe context and the Z-based stop and objective.",
    145: "The score alone omits momentum, trend persistence, divergence, higher-timeframe context and Z-based exits.",
    110: "The source sequences an inside open, midpoint visit and candle/volume setup at the edge. A daily breakout can point in the opposite direction.",
    120: "The bounce needs a trendline touch and exit from an extreme. The breakout needs a structure change and trendline break. Both use structural risk and a 2R target.",
    167: "This repost shares tutorial 120. The oscillator cross omits the trendline bounce or structural breakout, structural stop and 2R target.",
    258: "The surviving DEMA lesson ends before Supertrend settings and orders are established.",
    311: "The lesson uses plotted Supertrend signals and a stop at the signal location. A DEMA cross omits both.",
    353: "The lesson illustrates pullbacks during established alignment. An alignment change can precede them.",
    368: "The source ranks indicators and suggests studying a closing range break. It leaves orders, exits and risk open.",
    385: "The lesson reads wick rejection in context. Candle color changes can occur with no wicks.",
    433: "The lesson uses wick direction, length and location to interpret control. Candle color alone omits these conditions.",
    394: "The lesson combines MACD with session VWAP, histogram direction, directional candles and volume.",
    400: "The lesson illustrates bullish reversal candles above SMA9 with bottom-area volume during an active session. The crossover adds shorts.",
    414: "The bullish crossover starts the watch. The lesson waits for a return to the EMA region and evidence that it holds.",
    431: "The short example uses bearish structure breaks, pullbacks, additions and an opposing break for exit. A two-sided EMA cross omits that sequence.",
}

HISTORICAL_STUDIES = {}
for numbers, family, trigger in RESEARCH_FAMILIES:
    for number in numbers:
        spec = SPECS[number]
        HISTORICAL_STUDIES[number] = {**spec, "parameters": dict(spec["parameters"])}
        spec.update(kind="trades", adapter_version="experiments-v5", family_id=family, measurement_id=family,
                    policy_id="research-hold20-v3", source_strategy_implemented=False,
                    tested_label=f"{trigger} · 20-session research trade")
        spec["parameters"].update(hold_bars=RESEARCH_HOLD_BARS, trigger=trigger,
                                  outcome_horizons=[RESEARCH_HOLD_BARS], outcome_basis="all eligible triggers, gross open-to-open")
        spec["scope"] = spec["tested_label"]
        spec["assumptions"] = [RESEARCH_NOTE]
        spec["limitations"] = [SOURCE_GAPS[number], "The entry trigger and timed exit are daily research assumptions."]
# Preserve the published v5 definitions for pinned strategy revisions.
V5_RESEARCH = {number: dict(SPECS[number]) for number in HISTORICAL_STUDIES}
retest_label = "Bullish EMA9/21 cross, later EMA-zone retest and bullish close above EMA9"
SPECS[414].update(adapter_version="experiments-v6", family_id="ema9-21-retest",
                  measurement_id="ema9-21-retest", scope=retest_label,
                  tested_label=f"{retest_label} · 20-session research trade",
                  parameters={**SPECS[414]["parameters"], "trigger": retest_label},
                  assumptions=[RESEARCH_NOTE, "Arm at the completed bullish cross. On a later session require the low inside the current EMA21–EMA9 region and a green close above EMA9. Cancel on a low below EMA21 or loss of alignment. One entry per cross."],
                  limitations=["The daily hold test, expiry by invalidation, fixed size and timed exit are research choices."])
def adapt(numbers: tuple[int, ...], family: str, trigger: str, assumption: str, limitation: str) -> None:
    """Publish a reviewed daily adaptation while retaining the v5 replay metadata."""
    for number in numbers:
        spec = SPECS[number]
        tested = f"{trigger} · 20-session research trade"
        spec.update(adapter_version="experiments-v6", family_id=family, measurement_id=family,
                    scope=tested, tested_label=tested, parameters={**spec["parameters"], "trigger": trigger},
                    assumptions=[RESEARCH_NOTE, assumption], limitations=[limitation])


adapt((4,), "ema34-channel-break",
      "Fresh close outside the EMA34 channel in the direction of its slope",
      "Trade fresh directional agreement of close, channel slope and price versus the prior 20-session volume-profile peak. Allocate each bar’s volume to typical price in eight equal bins. Require a range at most 2x ATR14.",
      "This chart-context lesson supplies no orders. Daily bars approximate volume at price. Sector comparisons require external series.")
adapt((25,), "ema-pullback-vwap",
      "Bullish EMA9/20 pullback and recovery above rolling VWAP",
      "Use the EMA9–20 zone, a close back above EMA9, and a 20-session volume-weighted typical price. EMA50 is displayed as context.",
      "Daily OHLCV cannot reproduce session VWAP. The long trigger and holding period are research choices.")
adapt((353,), "aligned-ema-pullback",
      "Bullish pullback within established EMA20/50/100 alignment",
      "Require alignment on consecutive closes, a low in the EMA20–50 zone and a green close above EMA20. Distinct pullbacks can trigger within one trend.",
      "The zone and confirmation quantify discretionary examples. Exits and sizing are experiment assumptions.")
adapt((385, 433), "confirmed-wick-rejection",
      "Confirmed wick rejection at a five-session extreme",
      "Require a dominant wick at least twice the body at a prior five-session extreme, then a next-bar close beyond the rejection candle in the indicated direction.",
      "The lessons teach descriptive wick readings. The ratios, context window, confirmation and exits are research choices.")
adapt((110,), "prior-box-midpoint-rejection",
      "Inside open and midpoint visit followed by a later box-edge rejection",
      "Freeze the preceding daily range. Require the next open inside it and a midpoint visit, then a hammer, shooting star or engulfing rejection at the original edge on the following day with 2x prior 20-day average volume.",
      "Spreading the sequence across sessions is a daily adaptation. Daily candles cannot establish the ordering of intraday visits.")
adapt((394,), "macd-vwap-volume",
      "MACD cross with directional candle, volume and rolling VWAP confirmation",
      "On the cross bar require a same-direction body spanning at least half the range, above-average volume against the prior 20 sessions and price on the indicated side of 20-session volume-weighted typical price. The cross establishes histogram direction.",
      "Rolling daily VWAP substitutes for the unspecified intraday anchor. Thresholds and exits are assumptions.")
adapt((400,), "sma9-bullish-reversal",
      "Bullish reversal above SMA9 following volume at a local bottom",
      "Use a five-session low on above-prior-20-session mean volume. Confirm a bullish hammer, engulfing body or three-candle morning star on its completed close above SMA9.",
      "The daily volume condition approximates an active session. Candle geometry, exits and size are research choices.")
def setup_exits(numbers: tuple[int, ...], description: str) -> None:
    for number in numbers:
        spec = SPECS[number]
        label = spec["parameters"]["trigger"] + " · " + description
        spec.update(scope=label, tested_label=label, policy_id=SETUP_POLICY)
        spec["assumptions"] = ["Fixed notional, next-open fills, 20-session maximum hold. "
                               "Frozen price levels activate on entry. A gap fills at the open and "
                               "a bar touching both levels takes the stop first.", *spec["assumptions"][1:]]


adapt((48,), "bull-gap-midpoint-target",
      "Bullish gap midpoint retest with recent-high objective",
      "Freeze the newest bullish outer-wick gap and trailing 20-bar high at formation. Require a later midpoint touch and close above it. Use the first candle low as the stop.",
      "Use a recovered sweep of a five-bar low within ten prior sessions, a close above the prior five highs, and rising EMA20 below price. These quantify discretionary context; the 15-minute entry and alternate stop are separate choices.")
adapt((184,), "gap-midpoint-recovery",
      "Directional gap midpoint revisit and recovery",
      "Track the most recent outer-wick gap, enter after a later midpoint touch and directed close, and invalidate at the far gap edge.",
      "This independently specified entry, invalidation and expiry make the retracement concept testable. Candle gaps cannot verify resting orders.")
setup_exits((48,), "first-candle stop / recent-high target")
setup_exits((184,), "far-edge stop / timed exit")
setup_exits((110,), "edge stop / midpoint target")
adapt((56, 145), "z-momentum-applications",
      "Separate confirmed Z reversion, persistent trend and pivot-divergence books",
      "Approximate column momentum with the daily change in smoothed Z. Reversion needs turning momentum between 2 and 2.5 in magnitude, exits on a close at zero or the adverse 2.5 boundary. Trend needs three closes above +1, positive momentum and positive prior completed weekly Z. Divergence compares consecutively confirmed one-neighbor swings.",
      "Daily/weekly confluence replaces the illustrated intraday periods. Column reconstruction, swing width and the 20-session time cap are research assumptions.")
setup_exits((56, 145), "Z exits / 20-session cap")
adapt((258,), "dema-supertrend-aligned",
      "Supertrend flip on the aligned side of DEMA200",
      "Choose Wilder ATR10 with 3x bands, require close on the indicated side of DEMA200, and freeze the signal candle extreme as stop.",
      "The truncated lesson supplies no complete Supertrend or trade settings. The combined signal is an independent research definition.")
adapt((311,), "supertrend-signal-stop",
      "Supertrend flip with DEMA200 context and signal-candle stop",
      "Use close DEMA200 for context and ATR10/3x Supertrend direction changes as orders. Freeze the signal candle low for longs or high for shorts.",
      "The source leaves the script settings and signal-location price unresolved. This adaptation uses the candle extreme and a time cap.")
setup_exits((258, 311), "signal-candle stop / timed exit")
adapt((120, 167), "trendline-bounce-break",
      "Separate trendline bounce and structural-break trades with 2R objectives",
      "Connect the last two strict two-neighbor pivots known before the session. Use a 0.5% zone. Bounces require K leaving 20/80 and a close back on trend. Breaks require a weakening opposite swing sequence and a closing break. Buffer the structural stop by 0.1% and calculate 2R from the fill.",
      "Daily pivot selection, band settings and buffers quantify the discretionary drawing. The repost shares the original strategy.")
setup_exits((120, 167), "structural stop / 2R target")
adapt((368,), "ranked-tool-studies",
      "Separate SMA cross, Donchian break and volume-confirmed Donchian books",
      "Compare the same 20-session exit, costs and sizing for three predeclared triggers. The volume variant requires breakout-bar volume above the prior 20-session mean.",
      "The three books study concrete examples. They cannot validate the eight subjective grades or reproduce a source trading system.")
adapt((431,), "bearish-bos-pullback",
      "Bearish structure break, EMA confirmation and later short pullback entries",
      "Arm the bearish EMA50/200 cross only after a close below a prior ten-session low in the preceding 20 bars. Sell a later red close below EMA50 after a touch. Permit one distinct addition. Each leg uses half the notional budget; both share the original stop above the signal high and EMA200. Exit on a close above the preceding ten-session high or the time cap.",
      "The daily structure windows, exposure cap, stop buffer and pullback definition are assumptions. The unnamed curve is omitted.")
setup_exits((431,), "two short legs / opposing structure exit")
SPECS[431].update(policy_id=PYRAMID_POLICY, markets=["us"], requires_borrow=True)
for number, family in ((40, "spy-breakout"), (406, "ema-panels")):
    SPECS[number].update(family_id=family, policy_id=family + "-v3",
                         tested_label=SPECS[number]["scope"], source_strategy_implemented=True)


def definition(number: int) -> dict:
    """Catalog availability is an explicit reviewed registry, not inferred code."""
    if number in SPECS:
        return {"availability": "ready", "adapter_version": SPECS[number].get("adapter_version", VERSION),
                "blocker": None, **SPECS[number]}
    if number in FITNESS:
        blocker = "Non-trading fitness source: no OHLCV experiment or trading rules."
    else:
        blocker = "The source does not yet supply a complete, verified daily experiment specification."
    return {"availability": "blocked", "kind": "blocked", "scope": None,
            "adapter_version": VERSION, "blocker": blocker, "parameters": {},
            "assumptions": [], "limitations": []}


def cross_above(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    result = np.zeros(len(a), dtype=bool)
    result[1:] = (a[1:] > b[1:]) & (a[:-1] <= b[:-1])
    return result


def fresh(condition: np.ndarray) -> np.ndarray:
    return condition & ~np.r_[False, condition[:-1]]


def book(name: str, warmup: int, entries, evidence: Callable[[int], dict]) -> Variant:
    """Fixed-notional research book. The 20-session exit is not a source rule."""
    signed = np.asarray(entries, dtype=int)
    return Variant(name, warmup, signed, np.zeros(len(signed), dtype=bool), evidence,
                   kind="trades", policy=research_policy())


def pyramid_policy() -> dict:
    return {**setup_policy(), "two_short_legs": True}


def setup_policy() -> dict:
    return {"setup_exits": True, "hold_bars": RESEARCH_HOLD_BARS}


def research_policy() -> dict:
    return {"hold_bars": RESEARCH_HOLD_BARS, "research_execution": True}


def spy_policy(atr: np.ndarray) -> dict:
    return {"finite_account": True, "risk_fraction": 0.005, "trail_atr": 2.5, "atr": atr}


def signed_cross(up: np.ndarray, down: np.ndarray) -> np.ndarray:
    entries = np.zeros(len(up), dtype=int)
    up_b, down_b = np.asarray(up, dtype=bool), np.asarray(down, dtype=bool)
    entries[up_b] = 1
    entries[down_b] = -1
    entries[up_b & down_b] = 0
    return entries


def candle_turns(open_: np.ndarray, close: np.ndarray) -> np.ndarray:
    color = np.where(close > open_, 1, np.where(close < open_, -1, 0)).astype(int)
    turns = np.zeros(len(color), dtype=int)
    prior = 0
    for i, side in enumerate(color):
        if side:
            if prior and side != prior:
                turns[i] = side
            prior = side
    return turns


def variants(number: int, df: pd.DataFrame) -> list[Variant]:
    """All rolling/recursive calculations use past data only."""
    close = df.close.to_numpy(dtype=float)
    high, low = df.high.to_numpy(dtype=float), df.low.to_numpy(dtype=float)
    empty = np.zeros(len(df), dtype=bool)
    if number == 115:
        entries, readings = trade_dna_setup(df)
        return [Variant("weekly-resistance-engulfing-short", 20, entries, empty, readings.__getitem__,
                        kind="trades", policy={"short_bracket": True})]
    if number in {385, 433}:
        open_ = df.open.to_numpy(dtype=float)
        body = np.abs(close - open_)
        upper = high - np.maximum(close, open_)
        lower = np.minimum(close, open_) - low
        prior_low = df.low.shift().rolling(5).min().to_numpy()
        prior_high = df.high.shift().rolling(5).max().to_numpy()
        bullish = (low <= prior_low) & (lower >= 2 * body) & (lower > upper)
        bearish = (high >= prior_high) & (upper >= 2 * body) & (upper > lower)
        entries = signed_cross(np.r_[False, bullish[:-1]] & (close > df.high.shift().to_numpy()),
                               np.r_[False, bearish[:-1]] & (close < df.low.shift().to_numpy()))
        return [book("candle-anatomy", 6, entries,
                     lambda i: {"body": float(abs(close[i] - open_[i])),
                                "upper_wick": float(high[i] - max(close[i], open_[i])),
                                "lower_wick": float(min(close[i], open_[i]) - low[i]),
                                "range": float(high[i] - low[i]),
                                "prior_rejection_low": bool(i and bullish[i-1]),
                                "prior_rejection_high": bool(i and bearish[i-1])})]
    if number in {4,25,110,120,167,258,311,394,400}:
        values, entries, warm = {}, np.zeros(len(df), dtype=int), 0
        if number == 4:
            for name in ("high","close","low"):
                line = ema(df[name].to_numpy(dtype=float),34)
                values[f"ema34_{name}"] = line
                values[f"ema34_{name}_slope"] = np.r_[np.nan,np.diff(line)]
            slope = values["ema34_close_slope"]
            finite = np.isfinite(slope)
            above = close > values["ema34_high"]
            below = close < values["ema34_low"]
            # Approximate prior participation by assigning each daily bar's volume to its typical price.
            typical = (high + low + close) / 3
            volumes = df.volume.to_numpy(dtype=float)
            control = np.full(len(df), np.nan)
            for i in range(20, len(df)):
                window = typical[i-20:i]
                if volumes[i-20:i].sum() > 0:
                    weights, edges = np.histogram(window, bins=8, weights=volumes[i-20:i])
                    peak = int(weights.argmax())
                    control[i] = (edges[peak] + edges[peak+1]) / 2
            atr = wilder_atr(high, low, close, 14)
            orderly = (high - low) <= 2 * atr
            values.update(profile_control=control, atr14=atr)
            entries = signed_cross(fresh(finite & (slope > 0) & above & (close > control) & orderly),
                                   fresh(finite & (slope < 0) & below & (close < control) & orderly))
            warm = 171
        elif number == 25:
            values = {f"ema{n}":ema(close,n) for n in (9,20,50)}
            values["ema9_minus_20"] = values["ema9"]-values["ema20"]
            typical = (df.high + df.low + df.close) / 3
            vwap = (typical * df.volume).rolling(20).sum() / df.volume.rolling(20).sum().replace(0, np.nan)
            values["rolling_vwap20"] = vwap.to_numpy()
            bias = values["ema9"] > values["ema20"]
            pullback = (low <= values["ema9"]) & (low >= values["ema20"])
            entries = fresh(bias & pullback & (close > values["ema9"]) & (close > vwap.to_numpy())).astype(int)
            warm = 251
        elif number == 110:
            prior_high,prior_low=df.high.shift(1).to_numpy(),df.low.shift(1).to_numpy()
            values={"prior_high":prior_high,"prior_low":prior_low,"prior_midpoint":(prior_high+prior_low)/2}
            o = df.open.to_numpy()
            midpoint = values["prior_midpoint"]
            inside = (o >= prior_low) & (o <= prior_high)
            visited = (low <= midpoint) & (high >= midpoint)
            # Split the sequence across completed sessions so OHLC never implies an intrabar path.
            armed = np.r_[False, (inside & visited)[:-1]]
            floor = df.low.shift(2).to_numpy()
            ceiling = df.high.shift(2).to_numpy()
            body = np.abs(close - o)
            heavy = (df.volume >= 2 * df.volume.shift().rolling(20).mean()).to_numpy()
            prior_o, prior_c = df.open.shift().to_numpy(), df.close.shift().to_numpy()
            bull = (close > o) & (((o - low) >= 2 * body) | ((prior_o > prior_c) & (o <= prior_c) & (close >= prior_o)))
            bear = (close < o) & (((high - o) >= 2 * body) | ((prior_o < prior_c) & (o >= prior_c) & (close <= prior_o)))
            entries = signed_cross(armed & heavy & bull & (low <= floor) & (close > floor) & (close < (floor+ceiling)/2),
                                   armed & heavy & bear & (high >= ceiling) & (close < ceiling) & (close > (floor+ceiling)/2))
            values.update(stop_loss=np.where(entries > 0, low, high), take_profit=(floor + ceiling) / 2)
            values.update(setup_floor=floor, setup_ceiling=ceiling, midpoint_visited_prior=armed)
            warm = 21
        elif number in {120,167}:
            lowest,highest=df.low.rolling(5).min(),df.high.rolling(5).max()
            k=(100*(df.close-lowest)/(highest-lowest).replace(0,np.nan)).rolling(3).mean()
            values={"k":k.to_numpy(),"d":k.rolling(3).mean().to_numpy()}
            bounce, touches, breakout, breaks = trendline_setups(df, values["k"])
            return [Variant("trendline-bounce", 8, bounce, empty, touches.__getitem__, kind="trades", policy=setup_policy()),
                    Variant("trendline-break", 8, breakout, empty, breaks.__getitem__, kind="trades", policy=setup_policy())]
        elif number in {258,311}:
            values={"dema200":dema(close,200)}
            trend, line, atr = supertrend_arrays(high, low, close, 10, 3.)
            flip = np.r_[False, np.diff(trend) != 0]
            entries = np.where(flip, trend, 0).astype(int)
            if number == 258:
                entries = np.where(entries * (close - values["dema200"]) > 0, entries, 0)
            values.update(supertrend=line, atr10=atr, stop_loss=np.where(entries > 0, low, high))
            warm=1001
        elif number == 394:
            line=ema(close,12)-ema(close,26)
            signal=ema(line,9)
            values={"macd":line,"signal":signal,"histogram":line-signal}
            typical = (df.high + df.low + df.close) / 3
            vwap = (typical * df.volume).rolling(20).sum() / df.volume.rolling(20).sum().replace(0, np.nan)
            body = close - df.open.to_numpy()
            volume_mean = df.volume.shift().rolling(20).mean()
            strong = (np.abs(body) >= 0.5 * (high - low)) & (df.volume > volume_mean).to_numpy()
            values.update(vwap20=vwap.to_numpy(), body=body, volume_baseline=volume_mean.to_numpy())
            entries = signed_cross(cross_above(line, signal) & (body > 0) & (close > vwap) & strong,
                                   cross_above(signal, line) & (body < 0) & (close < vwap) & strong)
            warm=139
        elif number == 400:
            values={"sma9":df.close.rolling(9).mean().to_numpy()}
            o = df.open
            body = (df.close - o).abs()
            green = df.close > o
            hammer = green & ((o - df.low) >= 2 * body) & ((df.high - df.close) <= body)
            engulf = green & (df.close.shift() < o.shift()) & (o <= df.close.shift()) & (df.close >= o.shift())
            star = (df.close.shift(2) < o.shift(2)) & (body.shift() < body.shift(2) / 2) & green & (df.close > (o.shift(2) + df.close.shift(2)) / 2) & (df.high.shift() < o.shift(2))
            bottom = df.low <= df.low.shift().rolling(5).min()
            active = df.volume > df.volume.shift().rolling(20).mean()
            bottom_volume = bottom & active
            pattern = (hammer & bottom_volume) | (engulf & (bottom_volume | bottom_volume.shift(1))) | (star & bottom_volume.shift(1))
            entries = (pattern & (close > values["sma9"])).to_numpy(dtype=int)
            values.update(hammer=hammer.to_numpy(), engulfing=engulf.to_numpy(), morning_star=star.to_numpy())
            warm=21
        def measured(i, values=values):
            reading = {}
            for key, series in values.items():
                value = float(series[i])
                reading[key] = value if np.isfinite(value) else None
            return reading
        if number in {258, 311}:
            return [Variant("supertrend-flip", warm, entries, empty, measured,
                            kind="trades", policy=setup_policy())]
        if number == 110:
            return [Variant("box-edge-rejection", warm, entries, empty, measured,
                            kind="trades", policy=setup_policy())]
        return [book("component-measurements", warm, entries, measured)]
    if number == 414:
        fast, slow = ema(close, 9), ema(close, 21)
        cross = cross_above(fast, slow)
        entries = np.zeros(len(df), dtype=int)
        armed = False
        for i in range(1, len(df)):
            if cross[i]:
                armed = True
            elif fast[i] <= slow[i] or low[i] < slow[i]:
                armed = False
            elif armed and low[i] <= fast[i] < close[i] and close[i] > df.open.iat[i]:
                entries[i] = 1
                armed = False
        return [book("cross-retest-hold", 106, entries,
                     lambda i: {"ema9": float(fast[i]), "ema21": float(slow[i]),
                                "cross_up": bool(cross[i]), "retest_held": bool(entries[i])})]
    if number == 431:
        fast, slow = ema(close, 50), ema(close, 200)
        cross = cross_above(slow, fast)
        prior_low = df.low.shift().rolling(10).min().to_numpy()
        prior_high = df.high.shift().rolling(10).max().to_numpy()
        downside = close < prior_low
        upside = close > prior_high
        entries = np.zeros(len(df), dtype=int)
        armed = False
        for i in range(20, len(df)):
            if upside[i] or fast[i] >= slow[i]:
                armed = False
            elif cross[i]:
                armed = bool(downside[i-20:i].any())
            elif armed and high[i] >= fast[i] and close[i] < fast[i] and close[i] < df.open.iat[i]:
                entries[i] = -1
        # A later, distinct rejection can add a second half-sized leg.
        entries = -fresh(entries < 0).astype(int)
        return [Variant("bearish-structure-pullbacks", 1001, entries, upside,
                        lambda i: {"ema50": float(fast[i]), "ema200": float(slow[i]),
                                   "stop_loss": float(max(high[i], slow[i]) * 1.001),
                                   "opposing_break": bool(upside[i])},
                        kind="trades", policy=pyramid_policy())]
    if number == 40:
        upper = df.high.rolling(20).max().shift(1).to_numpy()
        lower = df.low.rolling(10).min().shift(1).to_numpy()
        atr = wilder_atr(high, low, close, 14)
        return [Variant("spy-breakout", 21, (close > upper).astype(int), close < lower,
                        lambda i: {"prior_20_high": float(upper[i]), "prior_10_low": float(lower[i]),
                                   "atr14": float(atr[i])}, kind="trades",
                        policy=spy_policy(atr))]
    if number == 406:
        out = []
        for fast, slow, or_panel in [(10, 50, False), (8, 21, False), (20, 50, False), (10, 50, True)]:
            a, b = ema(close, fast), ema(close, slow)
            c = ema(close, 100)
            crossed = cross_above(a, b)
            entries = crossed | ((close > c) if or_panel else empty)
            def evidence(i, a=a, b=b, c=c, fast=fast, slow=slow, or_panel=or_panel, crossed=crossed):
                values = {f"ema{fast}": float(a[i]), f"ema{slow}": float(b[i]), "crossed_up": bool(crossed[i])}
                if or_panel:
                    values.update(ema100=float(c[i]), operator="OR", price_above_100=bool(close[i] > c[i]))
                return values
            out.append(Variant(f"ema-{fast}-{slow}" + ("-or-100" if or_panel else ""),
                               5 * (100 if or_panel else slow) + 1, entries.astype(int),
                               cross_above(b, a), evidence, kind="trades"))
        return out
    if number in {48, 184}:
        entries = np.zeros(len(df), dtype=int)
        readings = [{} for _ in range(len(df))]
        active = None
        if number == 48:
            floor = df.low.shift().rolling(5).min().to_numpy()
            swept = (low < floor) & (close > floor)
            prior_ceiling = df.high.shift().rolling(5).max().to_numpy()
            trend = ema(close, 20)
        for i in range(2, len(df)):
            if active is not None:
                side, lower, upper, stop, objective = active
                midpoint = (lower + upper) / 2
                failed = low[i] <= stop if side > 0 else high[i] >= stop
                touched = low[i] <= midpoint <= high[i]
                held = close[i] > midpoint if side > 0 else close[i] < midpoint
                if failed:
                    active = None
                elif touched and held:
                    if objective is None or (objective - close[i]) * side > 0:
                        entries[i] = side
                        readings[i] = {"gap_low": float(lower), "gap_high": float(upper),
                                       "midpoint": float(midpoint), "stop_loss": float(stop),
                                       "take_profit": float(objective) if objective is not None else None}
                    active = None
            if low[i] > high[i-2]:
                if number == 48:
                    qualifies = (swept[max(0, i-10):i].any() and close[i] > prior_ceiling[i]
                                 and close[i] > trend[i] > trend[i-1])
                    if not qualifies:
                        continue
                target = max(high[max(0, i-19):i+1]) if number == 48 else None
                stop = low[i-2] if number == 48 else high[i-2]
                active = (1, high[i-2], low[i], stop, target)
            elif number == 184 and high[i] < low[i-2]:
                active = (-1, high[i], low[i-2], low[i-2], None)
        return [Variant("gap-midpoint-retest", 101 if number == 48 else 2, entries, empty, readings.__getitem__,
                        kind="trades", policy=setup_policy())]
    if number in {56, 145}:
        mean = df.close.rolling(50).mean()
        dev = df.close.rolling(50).std(ddof=1).replace(0, np.nan)
        z = ((df.close - mean) / dev).ewm(span=3, adjust=False).mean().where(dev.notna()).to_numpy()
        momentum = np.r_[np.nan, np.diff(z)]
        oversold = (z < -2) & (z > -2.5) & (momentum > 0)
        overbought = (z > 2) & (z < 2.5) & (momentum < 0)
        weeks = pd.to_datetime(df.date).dt.to_period("W-FRI")
        weekly = df.close.groupby(weeks).last()
        weekly_z = ((weekly - weekly.rolling(50).mean()) / weekly.rolling(50).std().replace(0, np.nan)).ewm(span=3, adjust=False).mean()
        prior_week = weeks.map(weekly_z.shift()).to_numpy(dtype=float)
        sustained = (pd.Series(z > 1).rolling(3).sum().to_numpy() == 3)
        trend = fresh(sustained & (momentum > 0) & (prior_week > 0))
        divergence = np.zeros(len(df), dtype=int)
        last_low = last_high = None
        for i in range(2, len(df)):
            pivot = i - 1
            if low[pivot] < min(low[i-2], low[i]):
                if last_low is not None and low[pivot] < low[last_low] and z[pivot] > z[last_low] and momentum[i] > 0:
                    divergence[i] = 1
                last_low = pivot
            if high[pivot] > max(high[i-2], high[i]):
                if last_high is not None and high[pivot] > high[last_high] and z[pivot] < z[last_high] and momentum[i] < 0:
                    divergence[i] = -1
                last_high = pivot
        def z_evidence(i, branch):
            def reading(series):
                return float(series[i]) if np.isfinite(series[i]) else None
            return {"z": reading(z), "momentum": reading(momentum), "prior_week_z": reading(prior_week),
                    "branch": branch, "calibrated_probability": False}
        branches = (("z-reversion-long", fresh(oversold).astype(int), (z <= -2.5) | (z >= 0)),
                    ("z-reversion-short", -fresh(overbought).astype(int), (z >= 2.5) | (z <= 0)),
                    ("z-trend", trend.astype(int), z <= 1),
                    ("z-divergence", divergence, empty))
        return [Variant(name, 55, side, exits, lambda i, branch=name: z_evidence(i, branch),
                        kind="trades", policy=setup_policy()) for name, side, exits in branches]
    if number == 353:
        a, b, c = (ema(close, n) for n in (20, 50, 100))
        aligned = (a > b) & (b > c)
        retest = (low <= a) & (low >= b) & (close > a) & (close > df.open.to_numpy())
        entries = fresh(aligned & np.r_[False, aligned[:-1]] & retest).astype(int)
        return [book("bullish-alignment", 501, entries,
                     lambda i: {"ema20": float(a[i]), "ema50": float(b[i]), "ema100": float(c[i])})]
    if number == 368:
        a, b = (df.close.rolling(n).mean().to_numpy() for n in (50, 200))
        upper = df.high.rolling(20).max().shift(1).to_numpy()
        lower = df.low.rolling(20).min().shift(1).to_numpy()
        entries = np.where(fresh(close > upper), 1, np.where(fresh(close < lower), -1, 0))
        volume_mean = df.volume.shift().rolling(20).mean().to_numpy()
        volume_confirmed = np.where(df.volume.to_numpy() > volume_mean, entries, 0)
        return [book("volume-confirmed-donchian", 21, volume_confirmed,
                     lambda i: {"prior_20_high": float(upper[i]), "prior_20_low": float(lower[i]),
                                "prior_volume_mean": float(volume_mean[i])}),
                book("average-cross-context", 201,
                     np.where(cross_above(a, b), 1, np.where(cross_above(b, a), -1, 0)),
                     lambda i: {"sma50": float(a[i]), "sma200": float(b[i])}),
                book("prior-20-donchian", 21, entries,
                     lambda i: {"prior_20_high": float(upper[i]), "prior_20_low": float(lower[i])})]
    raise ValueError(f"No runnable adapter for source {number}")
