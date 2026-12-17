"""Solver-independent optimization data structures, configuration, and snapshot hashing."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Literal

FairnessMetric = Literal["max_min", "head_tail_gap", "gini", "proportional_fair"]
ObjectiveMode = Literal["weighted", "lexicographic"]
UncertaintyMode = Literal["single", "robust", "scenario_suite"]

DEMAND_CLASSES = ("drinking", "livestock_ind", "approved_request", "irrigation")
ALL_DEMAND_CLASSES = (
    "drinking",
    "environmental_flow",
    "delta",
    "livestock_ind",
    "approved_request",
    "irrigation",
)

PRIORITY_CLASS_WEIGHTS: dict[str, float] = {
    "drinking": 1000.0,
    "environmental_flow": 500.0,
    "delta": 120.0,
    "livestock_ind": 25.0,
    "approved_request": 3.0,
    "irrigation": 1.0,
}

SECONDS_PER_WEEK = 7.0 * 86400.0


@dataclass(frozen=True)
class SourceInput:
    reservoir_id: str
    code: str
    name_en: str
    source_node_id: str
    dead_storage_m3: float
    live_storage_m3: float
    initial_storage_m3: float
    max_release_m3s: float
    inflows_by_scenario: dict[str, list[float]]  # m3 per period
    evap_m3_per_period: list[float]
    basin_code: str = "krishna"
    carry_over_fraction: float | None = None
    env_flow_m3s: float = 0.0
    downstream_req_m3s: float = 0.0


@dataclass(frozen=True)
class EdgeInput:
    edge_id: str
    edge_code: str
    edge_type: str
    from_node_id: str
    to_node_id: str
    from_node_code: str
    to_node_code: str
    capacity_m3s: float
    min_flow_m3s: float
    loss_coefficient: float
    is_transfer: bool = False
    transfer_link_id: str | None = None
    allow_rotation: bool = False


@dataclass(frozen=True)
class TransferLinkInput:
    link_id: str
    code: str
    name_en: str
    from_reservoir_id: str
    to_reservoir_id: str | None
    from_node_id: str | None
    to_node_id: str | None
    max_transfer_m3s: float
    loss_fraction: float
    donor_protection_fraction: float = 0.20
    min_flow_m3s: float = 0.0
    energy_cost_kwh_mcm: float = 0.0
    operating_hours_per_week: float = 168.0
    min_run_weeks: int = 1
    seasonal_active_weeks: tuple[int, ...] | None = None
    fixed_transfer_mcm_by_period: tuple[float, ...] | None = None
    capacity_scale: float = 1.0


@dataclass(frozen=True)
class VillageDemandInput:
    village_lgd_code: int
    village_name_en: str
    node_id: str
    reach_position: str  # "head" | "middle" | "tail"
    demands_by_scenario: dict[str, dict[tuple[int, str], float]]  # scenario -> (t, class) -> m3
    basin_code: str = "krishna"
    is_virtual_basin_unit: bool = False
    unit_code: str | None = None


@dataclass(frozen=True)
class LegalConstraintInput:
    code: str
    title: str
    constraint_type: str  # tribunal_award | agreement | environmental_flow | drinking_water_reserve
    applies_to_type: str  # node | edge | basin | transfer_link | reservoir
    applies_to_id: str
    limit_value_si: float
    original_unit: str
    period: str
    source_document: str


@dataclass(frozen=True)
class OptimizerWeights:
    deficit: float = 1.0
    fairness: float = 0.35
    loss: float = 0.08
    storage: float = 0.05
    transfer: float = 0.04
    protect_godavari: float = 0.0
    energy: float = 0.0
    future_storage_godavari: float = 0.0
    future_storage_krishna: float = 0.0


@dataclass(frozen=True)
class OptimizerConfig:
    horizon_weeks: int = 4
    scenario: str = "normal"  # dry | normal | wet | robust
    uncertainty_mode: UncertaintyMode = "single"
    fairness_metric: FairnessMetric = "max_min"
    objective_mode: ObjectiveMode = "weighted"
    weights: OptimizerWeights = field(default_factory=OptimizerWeights)
    carry_over_fraction: float = 0.15
    enable_warabandi_rotation: bool = False
    enable_transfer_binary: bool = False
    enforce_hard_drinking: bool = False
    enable_source_protection_gate: bool = False
    enforce_min_run_length: bool = False
    run_type: str = "basin_allocation"
    scenario_pairs: tuple[tuple[str, str], ...] | None = None
    random_seed: int = 42


@dataclass(frozen=True)
class OptimizationProblemInstance:
    sources: list[SourceInput]
    all_node_ids: list[str]
    edges: list[EdgeInput]
    transfer_links: list[TransferLinkInput]
    villages: list[VillageDemandInput]
    legal_constraints: list[LegalConstraintInput]
    config: OptimizerConfig
    period_labels: list[str]
    escape_node_ids: list[str] = field(default_factory=list)
    approved_requests_summary: list[dict[str, Any]] = field(default_factory=list)
    is_demo: bool = True

    def snapshot_hash(self) -> str:
        """Compute deterministic SHA-256 hash of problem inputs and optimizer configuration."""
        payload: dict[str, Any] = {
            "sources": [
                {
                    "code": s.code,
                    "dead": round(s.dead_storage_m3, 1),
                    "live": round(s.live_storage_m3, 1),
                    "init": round(s.initial_storage_m3, 1),
                    "inflows": {k: [round(x, 1) for x in v] for k, v in sorted(s.inflows_by_scenario.items())},
                }
                for s in sorted(self.sources, key=lambda x: x.code)
            ],
            "edges": [
                (e.edge_code, round(e.capacity_m3s, 3), round(e.loss_coefficient, 4), e.allow_rotation)
                for e in sorted(self.edges, key=lambda x: x.edge_code)
            ],
            "villages": [
                {
                    "lgd": v.village_lgd_code,
                    "reach": v.reach_position,
                    "demands": {
                        sc: [[t, k, round(val, 1)] for (t, k), val in sorted(dmap.items())]
                        for sc, dmap in sorted(v.demands_by_scenario.items())
                    },
                }
                for v in sorted(self.villages, key=lambda x: x.village_lgd_code)
            ],
            "constraints": [
                (c.code, c.constraint_type, c.applies_to_type, c.applies_to_id, round(c.limit_value_si, 3))
                for c in sorted(self.legal_constraints, key=lambda x: x.code)
            ],
            "transfers": [
                {
                    "code": lk.code,
                    "cap_m3s": round(lk.max_transfer_m3s, 3),
                    "loss": round(lk.loss_fraction, 4),
                    "scale": round(lk.capacity_scale, 4),
                    "hrs": round(lk.operating_hours_per_week, 2),
                    "min_run": lk.min_run_weeks,
                    "fixed": [round(float(x), 4) for x in lk.fixed_transfer_mcm_by_period]
                    if lk.fixed_transfer_mcm_by_period is not None
                    else None,
                }
                for lk in sorted(self.transfer_links, key=lambda x: x.code)
            ],
            "config": {
                "horizon": self.config.horizon_weeks,
                "scenario": self.config.scenario,
                "uncertainty": self.config.uncertainty_mode,
                "fairness": self.config.fairness_metric,
                "obj_mode": self.config.objective_mode,
                "weights": self.config.weights.__dict__,
                "carry_over": self.config.carry_over_fraction,
                "rotation": self.config.enable_warabandi_rotation,
                "src_gate": self.config.enable_source_protection_gate,
                "pairs": list(self.config.scenario_pairs) if self.config.scenario_pairs else None,
                "seed": self.config.random_seed,
            },
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


@dataclass
class SolvedVillageSummary:
    village_lgd_code: int
    village_name_en: str
    reach_position: str
    demand_m3: float
    allocated_m3: float
    deficit_m3: float
    satisfaction_pct: float
    explanation: str


@dataclass
class SolvedAllocationResult:
    status: str  # "completed_pending_approval" | "failed"
    solver_name: str
    solver_version: str
    objective_value: float
    solve_time_ms: float
    fairness_metrics: dict[str, Any]
    proportional_baseline: dict[str, Any]
    village_summaries: list[SolvedVillageSummary]
    period_deliveries: list[dict[str, Any]]
    edge_flows: list[dict[str, Any]]
    reservoir_trajectories: list[dict[str, Any]]
    constraint_shadows: list[dict[str, Any]]
    safety_checks: dict[str, Any]
    explanations: list[str]
    scenario_outcomes: dict[str, Any] = field(default_factory=dict)
    basin_metrics: dict[str, Any] = field(default_factory=dict)
    transfer_summary: dict[str, Any] = field(default_factory=dict)
    infeasibility_diagnostics: list[dict[str, Any]] = field(default_factory=list)
