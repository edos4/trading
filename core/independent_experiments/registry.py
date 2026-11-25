"""Explicit native dispatch. A saved descriptor identifies the checked module."""
from __future__ import annotations

from core.independent_experiments import exp_406_ema_panels

PROGRAMS = {
    exp_406_ema_panels.SOURCE_ID: exp_406_ema_panels.run,
}
DESCRIPTORS = {
    exp_406_ema_panels.SOURCE_ID: {
        **exp_406_ema_panels.SOURCE, "label": "custom code",
        "requirements": list(exp_406_ema_panels.REQUIREMENTS),
    },
}


def checked_descriptor(source: dict) -> dict | None:
    descriptor = DESCRIPTORS.get(source["id"])
    if descriptor and descriptor["writeup_sha256"] == source["writeup_sha256"]:
        return descriptor.copy()
    return None


def program(source: dict):
    descriptor = source["native"]
    identity = source["id"]
    if descriptor != DESCRIPTORS.get(identity):
        raise ValueError(f"Native evaluator for {identity} differs from its saved descriptor")
    return PROGRAMS[identity]
