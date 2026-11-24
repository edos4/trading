"""Replay immutable experiment bundles under trusted signal and policy contracts."""
from __future__ import annotations

from dataclasses import replace
from typing import Callable

import pandas as pd

from core.experiments import adapters, rules
from core.experiments.contracts import RevisionBundle
from core.experiments.strategy_validation import (
    EMA_POLICY, FIXED_PYTHON_POLICY, PYTHON_VERSION, RESEARCH_POLICY, SPY_POLICY, parse_rules, python_variants,
)
from indicators._math import wilder_atr


class ReplayCancellation:
    def __init__(self, callback: Callable[[], bool]):
        self.callback = callback

    def is_set(self) -> bool:
        return self.callback()


def format_contract(format_: str) -> str | None:
    return {"rules": rules.VERSION, "python": PYTHON_VERSION, "notes-only": None}.get(format_)


def revision_variants(frozen: dict, df: pd.DataFrame, cancel: Callable[[], bool]) -> list[adapters.Variant]:
    bundle = RevisionBundle.from_files({name: text.encode() for name, text in frozen["files"].items()})
    if (bundle.bundle_hash != frozen["bundle_hash"] or bundle.format != frozen["format"]
            or frozen["contract_version"] != format_contract(bundle.format)):
        raise ValueError("Frozen experiment revision failed its bundle or evaluator integrity check")
    policy_id = frozen["policy_id"]
    if policy_id == SPY_POLICY:
        atr = wilder_atr(df.high.to_numpy(dtype=float), df.low.to_numpy(dtype=float), df.close.to_numpy(dtype=float), 14)
        policy = adapters.spy_policy(atr)
    elif policy_id == RESEARCH_POLICY:
        policy = adapters.research_policy()
    elif policy_id == adapters.PYRAMID_POLICY:
        policy = adapters.pyramid_policy()
    elif policy_id == adapters.SETUP_POLICY:
        policy = adapters.setup_policy()
    elif policy_id == adapters.TRADE_DNA_POLICY:
        policy = {"short_bracket": True}
    elif policy_id in {adapters.EVENT_POLICY, adapters.MEASUREMENT_POLICY}:
        policy = {"neutral": True} if policy_id == adapters.MEASUREMENT_POLICY else {}
    elif policy_id in {EMA_POLICY, rules.VERSION, FIXED_PYTHON_POLICY}:
        policy = {}
    else:
        raise ValueError("Unknown frozen execution policy")
    if bundle.rules_json is not None and policy_id in {EMA_POLICY, rules.VERSION}:
        return rules.variants(parse_rules(bundle.rules_json).model_dump(), df)
    if bundle.strategy_py is None:
        raise ValueError("This frozen revision has no executable strategy")
    output = python_variants(bundle.strategy_py, df.to_dict("records"), allowed_sides=frozenset(frozen["allowed_sides"]),
                             allow_exits=policy_id in {SPY_POLICY, EMA_POLICY, FIXED_PYTHON_POLICY, adapters.SETUP_POLICY, adapters.PYRAMID_POLICY}, cancel=ReplayCancellation(cancel))
    kind = "event-study" if policy_id in {adapters.EVENT_POLICY, adapters.MEASUREMENT_POLICY} else "trades"
    return [replace(variant, kind=kind, policy=policy) for variant in output]
