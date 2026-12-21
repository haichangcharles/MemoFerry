"""Opt-in selection among explicitly permitted search endpoints."""

from __future__ import annotations

import math
from types import MappingProxyType


def _number(value, upper=1e9):
    if (
        type(value) not in (int, float)
        or not 0 <= value <= upper
        or not math.isfinite(value)
    ):
        raise ValueError("Expected a bounded, nonnegative route metric")
    return float(value)


class AutoPolicy:
    """Quality minus configured penalties. Never sends traffic to probe candidates."""

    def __init__(
        self,
        offers,
        *,
        max_cost_usd=None,
        min_quality=0.0,
        cost_weight=0.0,
        latency_weight=0.0,
        error_weight=1.0,
    ):
        if not isinstance(offers, dict) or not offers:
            raise ValueError("Supply explicit search offers")
        self.min_quality = _number(min_quality, 1)
        self.max_cost_usd = None if max_cost_usd is None else _number(max_cost_usd)
        self.cost_weight = _number(cost_weight)
        self.latency_weight = _number(latency_weight)
        self.error_weight = _number(error_weight)
        profiles = {}
        for key, item in offers.items():
            if (
                not isinstance(key, str)
                or key == "auto"
                or not isinstance(item, dict)
                or "quality" not in item
                or set(item) - {"quality", "cost_usd", "latency_ms"}
            ):
                raise ValueError(
                    "Expected named offers with quality, optional cost_usd and latency_ms"
                )
            profiles[key] = (
                _number(item["quality"], 1),
                None if item.get("cost_usd") is None else _number(item["cost_usd"]),
                None if item.get("latency_ms") is None else _number(item["latency_ms"]),
            )
        self.offers = MappingProxyType(profiles)

    def rank(self, engines, history, *, filtered=False):
        ranked = []
        for key, (quality, cost, prior) in self.offers.items():
            spec = engines.get(key)
            if (
                not spec
                or "search" not in spec["operations"]
                or (filtered and not spec["metadata_filters"])
            ):
                continue
            if (
                quality < self.min_quality
                or (
                    cost is None and (self.max_cost_usd is not None or self.cost_weight)
                )
                or (self.max_cost_usd is not None and cost > self.max_cost_usd)
            ):
                continue
            state = history.get(key, {})
            ms = state.get("latency_ms", prior)
            if ms is None and self.latency_weight:
                continue
            errors = state.get("failure_rate", 0.0)
            score = (
                quality
                - self.cost_weight * (cost or 0.0)
                - self.latency_weight * (ms or 0.0) / 1000
                - self.error_weight * errors
            )
            ranked.append(
                dict(
                    engine=key,
                    score=round(score, 8),
                    quality=quality,
                    cost_usd=cost,
                    latency_ms=ms,
                    failure_rate=errors,
                )
            )
        if not ranked:
            raise ValueError("No eligible search route meets policy")
        return sorted(ranked, key=lambda v: (-v["score"], v["engine"]))
