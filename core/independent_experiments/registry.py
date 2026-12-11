"""Explicit native dispatch from checked, saved descriptors."""
from __future__ import annotations

from core.independent_experiments import (
    exp_048_fvg_retest, exp_056_rolling_z, exp_110_prior_day_box, exp_145_z_trend,
    exp_353_ema_pullback, exp_406_ema_panels, exp_url_fvg,
)
from core.independent_experiments.execution import STOP_LOSS_ASSUMPTION

PROGRAMS = {
    exp_048_fvg_retest.SOURCE_ID: exp_048_fvg_retest.run,
    exp_056_rolling_z.SOURCE_ID: exp_056_rolling_z.run,
    exp_110_prior_day_box.SOURCE_ID: exp_110_prior_day_box.run,
    exp_145_z_trend.SOURCE_ID: exp_145_z_trend.run,
    exp_353_ema_pullback.SOURCE_ID: exp_353_ema_pullback.run,
    exp_406_ema_panels.SOURCE_ID: exp_406_ema_panels.run,
}
_DESCRIPTIONS = (
    (exp_048_fvg_retest, "1h and 4h fair-value gaps require lower-timeframe confirmation and a sweep followed by a structure break. Each tests a 50% limit and a 15m rejection. Trader Dale’s separate 30m setup groups nearby gaps and tests a candle 1 limit with size and estimated volume filters."),
    (exp_056_rolling_z, "4h Rolling Z-score reversion and trend trades with divergence guides"),
    (exp_110_prior_day_box, "Daily Range Reversals · 15m tutorial engulfing and wick entries, midpoint and 2R exits"),
    (exp_145_z_trend, "4h Rolling Z-Score Trend reversion and trend trades with divergence guides"),
    (exp_353_ema_pullback, "Bullish EMA20 > EMA50 > EMA100 alignment on 1h or 4h bars. Research replay tests pullback entries and compares EMA50 and EMA20 exits."),
    (exp_406_ema_panels, "Four long-only EMA books and an EMA100 entry-filter comparison"),
)
DESCRIPTORS = {
    module.SOURCE_ID: {
        **module.SOURCE, "label": "custom code", "requirements": list(module.REQUIREMENTS),
        "kind": "trades",
        "markets": ["us", "ph"] if module is exp_406_ema_panels else ["us"],
        "scope": scope, "assumptions": [*module.ASSUMPTIONS, STOP_LOSS_ASSUMPTION],
        "limitations": [row["observed"] for row in module.EVIDENCE if row["label"] == "Unresolved"],
    }
    for module, scope in _DESCRIPTIONS
}

# URL-generated sources are not in the shipped catalog and must not enlarge PROGRAMS/DESCRIPTORS,
# whose keys are asserted against the shipped manifest. They use the same native contract.
_URL_SCOPE = "US-equity 4h/1h fair-value-gap adaptation of the gold lesson: lower-timeframe confirmation, sweep, structure break, first return, 50% limit and 15m rejection. No gold feed; the 4h bucket is a partial US session."
GENERATED_DESCRIPTORS = {
    exp_url_fvg.SOURCE_ID: {
        **exp_url_fvg.SOURCE, "label": "custom code",
        "requirements": list(exp_url_fvg.REQUIREMENTS), "kind": "trades", "markets": ["us"],
        "scope": _URL_SCOPE,
        "assumptions": [*exp_url_fvg.ASSUMPTIONS, STOP_LOSS_ASSUMPTION],
        "limitations": [row["observed"] for row in exp_url_fvg.EVIDENCE if row["label"] == "Unresolved"],
    }
}
GENERATED_PROGRAMS = {exp_url_fvg.SOURCE_ID: exp_url_fvg.run}


def checked_descriptor(source: dict) -> dict | None:
    descriptor = DESCRIPTORS.get(source["id"])
    if descriptor and descriptor["writeup_sha256"] == source["writeup_sha256"]:
        return descriptor.copy()
    return None


def program(source: dict):
    descriptor = source["native"]
    identity = source["id"]
    saved = DESCRIPTORS.get(identity) or GENERATED_DESCRIPTORS.get(identity)
    if descriptor != saved:
        raise ValueError(f"Native evaluator for {identity} differs from its saved descriptor")
    run = PROGRAMS.get(identity) or GENERATED_PROGRAMS[identity]
    return run
