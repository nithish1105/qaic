"""Deterministic fairness calculators and naive proportional baseline evaluator."""

from __future__ import annotations

import math
from typing import Any


def compute_deficit_ratios(delivered: list[float], demand: list[float]) -> list[float]:
    """Compute u[v]/demand[v] clamped to [0, 1] for positive demand villages."""
    ratios: list[float] = []
    for alloc, dem in zip(delivered, demand):
        if dem <= 1e-6:
            ratios.append(0.0)
        else:
            deficit = max(0.0, dem - alloc)
            ratios.append(min(1.0, max(0.0, deficit / dem)))
    return ratios


def compute_satisfaction_ratios(delivered: list[float], demand: list[float]) -> list[float]:
    """Compute g[v] = delivered[v]/demand[v] in [0, 1]."""
    return [max(0.0, min(1.0, 1.0 - d)) for d in compute_deficit_ratios(delivered, demand)]


def compute_gini_coefficient(delivered: list[float], demand: list[float]) -> float:
    """Exact discrete Gini coefficient over delivered-to-demand satisfaction ratios g[v].

    G = sum_{i<j} |g_i - g_j| / (n * sum_i g_i). Returns 0.0 when uniform or zero total.
    """
    ratios = compute_satisfaction_ratios(delivered, demand)
    n = len(ratios)
    if n <= 1:
        return 0.0
    total_r = sum(ratios)
    if total_r <= 1e-9:
        return 0.0
    pair_diff_sum = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            pair_diff_sum += abs(ratios[i] - ratios[j])
    return round(pair_diff_sum / (n * total_r), 6)


def compute_head_tail_disparity(
    delivered: list[float],
    demand: list[float],
    reaches: list[str],
) -> dict[str, float]:
    """Compute head vs tail average deficit ratio disparity."""
    d_ratios = compute_deficit_ratios(delivered, demand)
    head_vals = [d for d, r in zip(d_ratios, reaches) if r == "head"]
    mid_vals = [d for d, r in zip(d_ratios, reaches) if r == "middle"]
    tail_vals = [d for d, r in zip(d_ratios, reaches) if r == "tail"]
    head_avg = sum(head_vals) / len(head_vals) if head_vals else 0.0
    mid_avg = sum(mid_vals) / len(mid_vals) if mid_vals else 0.0
    tail_avg = sum(tail_vals) / len(tail_vals) if tail_vals else 0.0
    gap = tail_avg - head_avg
    return {
        "head_avg_deficit_ratio": round(head_avg, 4),
        "middle_avg_deficit_ratio": round(mid_avg, 4),
        "tail_avg_deficit_ratio": round(tail_avg, 4),
        "head_tail_gap": round(gap, 4),
        "abs_head_tail_gap": round(abs(gap), 4),
    }


def compute_proportional_fair_utility(delivered: list[float], demand: list[float], eps: float = 0.05) -> float:
    """Nash / proportional fair log utility sum_v ln(eps + g_v)."""
    sats = compute_satisfaction_ratios(delivered, demand)
    return round(sum(math.log(eps + g) for g in sats), 4)


def compute_all_fairness_metrics(
    delivered: list[float],
    demand: list[float],
    reaches: list[str],
) -> dict[str, Any]:
    """Return full fairness audit ledger for comparison across runs."""
    def_ratios = compute_deficit_ratios(delivered, demand)
    sats = compute_satisfaction_ratios(delivered, demand)
    ht = compute_head_tail_disparity(delivered, demand, reaches)
    return {
        "gini": compute_gini_coefficient(delivered, demand),
        "max_deficit_ratio": round(max(def_ratios, default=0.0), 4),
        "min_satisfaction_pct": round(min(sats, default=1.0) * 100.0, 2),
        "avg_satisfaction_pct": round((sum(sats) / max(1, len(sats))) * 100.0, 2),
        "proportional_fair_log_utility": compute_proportional_fair_utility(delivered, demand),
        **ht,
    }


def evaluate_naive_proportional_baseline(
    *,
    demand: list[float],
    reaches: list[str],
    total_available_at_field_m3: float,
) -> dict[str, Any]:
    """Simulate unoptimized upstream-biased baseline where head reaches draw first without equity constraints."""
    order = {"head": 0, "middle": 1, "tail": 2}
    indexed = sorted(range(len(demand)), key=lambda i: (order.get(reaches[i], 1), i))
    remaining = max(0.0, total_available_at_field_m3)
    delivered = [0.0] * len(demand)
    for i in indexed:
        give = min(demand[i], remaining)
        delivered[i] = give
        remaining -= give
    return compute_all_fairness_metrics(delivered, demand, reaches)
