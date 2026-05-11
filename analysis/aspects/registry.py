"""Map of section_code → context builder callable."""

from __future__ import annotations

from typing import Callable

_REGISTRY: dict[str, Callable] = {}


def register(section_code: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        _REGISTRY[section_code] = fn
        return fn
    return decorator


def get_builder(section_code: str) -> Callable:
    if section_code not in _REGISTRY:
        raise KeyError(f"No aspect builder registered for {section_code}")
    return _REGISTRY[section_code]


def all_codes() -> list[str]:
    return sorted(_REGISTRY.keys())


# Eagerly import builders so they self-register.
from analysis.aspects import l4_04_call_sequence  # noqa: E402,F401
from analysis.aspects import l3_2_feature_classes  # noqa: E402,F401
from analysis.aspects import l2_3_domain_entrypoints  # noqa: E402,F401
from analysis.aspects import l1_d_metrics  # noqa: E402,F401
