"""Pydantic v2 contracts for MILP/LP optimization lifecycle, fairness, QUBO/QAOA lab & benchmarks."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class OptimizerWeightsSchema(BaseModel):
    deficit: float = Field(default=1.0, ge=0.0, le=100.0)
    fairness: float = Field(default=0.35, ge=0.0, le=100.0)
    loss: float = Field(default=0.08, ge=0.0, le=100.0)
    storage: float = Field(default=0.05, ge=0.0, le=100.0)
    transfer: float = Field(default=0.04, ge=0.0, le=100.0)


class ReducedQuantumConfigSchema(BaseModel):
    n_villages: int = Field(default=4, ge=2, le=12)
    n_levels: int = Field(default=2, ge=2, le=4)
    n_periods: int = Field(default=1, ge=1, le=2)
    p_depth: int = Field(default=2, ge=1, le=5)
    optimizer_name: Literal["COBYLA", "SPSA"] = "COBYLA"
    max_iter: int = Field(default=35, ge=5, le=200)
    n_restarts: int = Field(default=1, ge=1, le=5)
    mode: Literal["statevector", "shots"] = "statevector"
    shots: int = Field(default=512, ge=64, le=4096)
    noise_enabled: bool = False


class PreRunValidationResponse(BaseModel):
    can_run: bool
    errors: list[str]
    warnings: list[str]
    villages_with_demand: int
    active_edges: int
    constraints_loaded: int


class OptimizerRunCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    scope_district_lgd: int | None = 510
    project_code: str | None = None
    season: Literal["kharif", "rabi", "zaid"] = "kharif"
    year: int = Field(default=2025, ge=2000, le=2050)
    horizon_weeks: int = Field(default=4, ge=1, le=18)
    solver_mode: Literal["milp_highs", "lp_highs", "qaoa_sim"] = "milp_highs"
    uncertainty_mode: Literal["single", "robust"] = "single"
    scenario: Literal["dry", "normal", "wet"] = "normal"
    fairness_metric: Literal["max_min", "head_tail_gap", "gini", "proportional_fair"] = "max_min"
    objective_mode: Literal["weighted", "lexicographic"] = "weighted"
    weights: OptimizerWeightsSchema = Field(default_factory=OptimizerWeightsSchema)
    carry_over_fraction: float = Field(default=0.15, ge=0.0, le=0.8)
    enable_warabandi_rotation: bool = False
    enable_transfer_binary: bool = False
    enforce_hard_drinking: bool = False
    random_seed: int = 42
    reduced_instance: ReducedQuantumConfigSchema | None = None


class OptimizerApprovalActionRequest(BaseModel):
    comment: str = Field(min_length=5, max_length=2000)
    allow_drinking_override: bool = False


class OptimizerRunHeaderItem(BaseModel):
    id: str
    run_code: str
    title: str
    scope_district_lgd: int | None
    season: str
    solver_mode: str
    uncertainty_mode: str
    scenario: str
    fairness_metric: str
    objective_mode: str
    horizon_weeks: int
    status: str
    progress_pct: int
    objective_value: float | None = None
    fairness_gini: float | None = None
    input_snapshot_hash: str | None = None
    solver_version: str | None = None
    random_seed: int
    execution_time_ms: float | None = None
    safety_checks: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    weights: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    is_visible_to_farmers: bool = False
    approval_count: int = 0
    requires_two_person_approval: bool = False
    total_allocated_mcm: float | None = None
    is_demo: bool
    recommendation_notice: str = "Recommendations only. Dam and canal operations remain under authorized human control."
    created_at: datetime
    completed_at: datetime | None = None


class VillageAllocationRow(BaseModel):
    village_lgd_code: int
    village_name_en: str
    reach_position: str | None = None
    demand_mcm: float
    allocated_mcm: float
    deficit_mcm: float
    satisfaction_pct: float
    explanation: str | None = None


class PeriodDeliveryRow(BaseModel):
    village_lgd_code: int
    period_index: int
    scenario: str
    demand_class: str
    demand_m3: float
    allocated_m3: float
    deficit_m3: float
    reach_position: str | None = None


class OptimizerResultsResponse(BaseModel):
    run_id: str
    run_code: str
    status: str
    is_demo: bool
    villages: list[VillageAllocationRow]
    period_deliveries: list[PeriodDeliveryRow]
    scenario_outcomes: dict[str, Any] = Field(default_factory=dict)


class EdgeFlowRow(BaseModel):
    edge_id: str
    edge_code: str
    edge_type: str
    from_node_code: str
    to_node_code: str
    period_index: int
    flow_m3: float
    capacity_m3: float
    utilization_pct: float
    loss_m3: float
    is_open: bool


class SankeyNode(BaseModel):
    id: str
    name: str
    group: str


class SankeyLink(BaseModel):
    source: str
    target: str
    value: float
    loss_m3: float = 0.0
    utilization_pct: float = 0.0


class OptimizerFlowsResponse(BaseModel):
    run_id: str
    edges: list[EdgeFlowRow]
    sankey_nodes: list[SankeyNode]
    sankey_links: list[SankeyLink]


class OptimizerFairnessResponse(BaseModel):
    run_id: str
    fairness_metric_selected: str
    optimized_fairness: dict[str, Any]
    proportional_baseline: dict[str, Any]
    by_reach: list[dict[str, Any]]


class ReservoirTrajectoryRow(BaseModel):
    reservoir_id: str
    reservoir_code: str
    period_index: int
    start_storage_m3: float
    inflow_m3: float
    release_m3: float
    evap_m3: float
    net_transfer_m3: float
    end_storage_m3: float
    dead_storage_m3: float
    max_storage_m3: float


class ConstraintShadowRow(BaseModel):
    constraint_key: str
    constraint_type: str
    entity_code: str
    period_index: int
    limit_value_m3: float
    observed_value_m3: float
    slack_m3: float
    shadow_price: float
    is_binding: bool
    explanation_text: str


class OptimizerConstraintsResponse(BaseModel):
    run_id: str
    binding_and_shadow: list[ConstraintShadowRow]
    reservoir_trajectories: list[ReservoirTrajectoryRow]


class OptimizerComparisonResponse(BaseModel):
    runs: list[OptimizerRunHeaderItem]
    deltas: list[dict[str, Any]]


class QuboPreviewRequest(BaseModel):
    district_lgd: int | None = 510
    n_villages: int = Field(default=4, ge=2, le=12)
    n_levels: int = Field(default=2, ge=2, le=4)
    n_periods: int = Field(default=1, ge=1, le=2)
    p_depth: int = Field(default=2, ge=1, le=4)
    supply_ratio: float = Field(default=0.72, ge=0.2, le=1.0)
    fairness_weight: float = Field(default=0.45, ge=0.0, le=5.0)
    loss_weight: float = Field(default=0.08, ge=0.0, le=2.0)


class QuboPreviewResponse(BaseModel):
    n_villages: int
    n_levels: int
    n_periods: int
    n_alloc_qubits: int
    n_slack_qubits: int
    total_qubits: int
    max_qaoa_qubits: int
    within_simulator_limit: bool
    qubo_density: float
    lambda_onehot: float
    lambda_supply: float
    estimated_sim_seconds: float
    hardware_provider_enabled: bool
    hardware_notice: str
    qubo_matrix: list[list[float]]
    var_names: list[str]
    estimated_circuit_depth: int = 0
    estimated_single_qubit_gates: int = 0
    estimated_two_qubit_gates: int = 0
    estimated_total_gates: int = 0
    estimated_routed_coupling_depth: int = 0
    estimated_routed_swap_gates: int = 0
    gate_counts: dict[str, int] = Field(default_factory=dict)


class QaoaExperimentRequest(BaseModel):
    title: str = "QAOA Simulator vs HiGHS MILP Experiment"
    district_lgd: int | None = 510
    n_villages: int = Field(default=4, ge=2, le=10)
    n_levels: int = Field(default=2, ge=2, le=4)
    n_periods: int = Field(default=1, ge=1, le=2)
    p_depth: int = Field(default=2, ge=1, le=4)
    optimizer_name: Literal["COBYLA", "SPSA"] = "COBYLA"
    max_iter: int = Field(default=35, ge=10, le=120)
    n_restarts: int = Field(default=1, ge=1, le=3)
    mode: Literal["statevector", "shots", "ibm_qpu"] = "statevector"
    shots: int = Field(default=512, ge=64, le=2048)
    noise_enabled: bool = False
    compare_noisy: bool = False
    supply_ratio: float = Field(default=0.72, ge=0.2, le=1.0)
    fairness_weight: float = Field(default=0.45, ge=0.0, le=5.0)
    loss_weight: float = Field(default=0.08, ge=0.0, le=2.0)
    seed: int = 42


class QuantumHardwareStatusResponse(BaseModel):
    enabled: bool
    backend_name: str | None = None
    message: str
    max_hardware_qubits: int = 16


class QuantumExperimentItem(BaseModel):
    id: str
    title: str
    n_villages: int
    n_levels: int
    n_periods: int
    n_qubits: int
    qubo_size: int
    qubo_density: float
    p_depth: int
    optimizer_name: str
    shots: int | None = None
    seed: int
    noise_enabled: bool
    qubo_matrix: list[list[float]]
    convergence_history: list[dict[str, Any]]
    bitstring_histogram: list[dict[str, Any]]
    raw_feasibility_rate: float
    repaired_feasibility_rate: float
    milp_objective: float
    qaoa_best_objective: float
    optimality_gap_pct: float
    sa_objective: float | None = None
    greedy_objective: float | None = None
    brute_force_objective: float | None = None
    single_qubit_gates: int | None = None
    two_qubit_gates: int | None = None
    total_gates: int | None = None
    gate_counts: dict[str, int] = Field(default_factory=dict)
    routed_coupling_depth: int | None = None
    routed_two_qubit_gates: int | None = None
    routed_swap_gates: int | None = None
    execution_backend: str = "statevector_simulator"
    hardware_job_id: str | None = None
    hardware_job_status: str | None = None
    ideal_vs_noisy: dict[str, Any] | None = None
    summary: dict[str, Any]
    is_demo: bool
    created_at: datetime


class BenchmarkSuiteRequest(BaseModel):
    sizes: list[list[int]] = Field(default_factory=lambda: [[3, 2, 1], [4, 2, 1], [4, 3, 1], [5, 2, 1]])
    seeds: list[int] = Field(default_factory=lambda: [42, 43])
    p_depth: int = Field(default=1, ge=1, le=3)


class BenchmarkSuiteResponse(BaseModel):
    suite_id: str
    rows: list[dict[str, Any]]
    summary: list[dict[str, Any]]
    findings_text: str


class FarmerApprovedAllocationResponse(BaseModel):
    village_lgd_code: int
    village_name_en: str
    has_approved_plan: bool
    has_pending_plan: bool
    weekly_planned_m3: float
    satisfaction_pct: float
    approval_status_label: str
    plain_message: str
    recommendation_notice: str
    is_demo: bool


class OptimizerExplanationsResponse(BaseModel):
    run_id: str
    run_code: str
    summary_explanations: list[str]
    binding_explanations: list[str]
    village_explanations: list[dict[str, Any]]
    recommendation_notice: str = "Recommendations only. Dam and canal operations remain under authorized human control."

