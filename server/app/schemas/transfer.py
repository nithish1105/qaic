"""Pydantic v2 contracts for the Godavari-Krishna Inter-Basin Transfer Scenario Module."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class TransferWeightsSchema(BaseModel):
    deficit: float = Field(default=1.0, ge=0.0, le=100.0)
    fairness: float = Field(default=0.40, ge=0.0, le=100.0)
    loss: float = Field(default=0.10, ge=0.0, le=100.0)
    storage: float = Field(default=0.05, ge=0.0, le=100.0)
    transfer: float = Field(default=0.12, ge=0.0, le=100.0)
    protect_godavari: float = Field(default=0.45, ge=0.0, le=100.0)
    energy: float = Field(default=0.05, ge=0.0, le=100.0)
    future_storage_godavari: float = Field(default=0.18, ge=0.0, le=100.0)
    future_storage_krishna: float = Field(default=0.15, ge=0.0, le=100.0)


class TransferPresetItem(BaseModel):
    key: str
    label: str
    description: str
    weights: dict[str, Any]
    policy_disclosure: str


class TransferPrecheckResponse(BaseModel):
    can_run: bool
    constraints_defined: bool
    errors: list[str]
    warnings: list[str]
    missing_constraints: list[dict[str, str]]
    godavari_reservoirs: int
    krishna_reservoirs: int
    krishna_villages_with_demand: int
    transfer_links_count: int
    constraints_count: int


class TransferScenarioSetCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    scope_district_lgd: int | None = 510
    project_code: str | None = None
    season: Literal["kharif", "rabi", "zaid"] = "kharif"
    year: int = Field(default=2025, ge=2000, le=2050)
    horizon_weeks: int = Field(default=8, ge=1, le=24)
    inflow_mode: Literal["single_pair", "matrix_3x3", "robust"] = "single_pair"
    godavari_inflow_scenario: Literal["dry", "normal", "wet"] = "normal"
    krishna_inflow_scenario: Literal["dry", "normal", "wet"] = "dry"
    link_ids: list[str] | None = None
    legal_constraint_ids: list[str] | None = None
    constraint_set_version: str = Field(default="active-v1", max_length=64)
    objective_preset: Literal[
        "balanced",
        "protect_source_basin",
        "maximize_shortage_relief",
        "low_transfer_cost",
        "custom",
    ] = "balanced"
    objective_mode: Literal["weighted", "lexicographic"] = "weighted"
    custom_weights: TransferWeightsSchema | None = None
    carry_over_fraction: float = Field(default=0.15, ge=0.0, le=0.80)
    donor_protection_fraction: float = Field(default=0.20, ge=0.0, le=0.80)
    operating_hours_per_week: float = Field(default=168.0, ge=1.0, le=168.0)
    min_run_weeks: int = Field(default=1, ge=1, le=12)
    enforce_min_run_length: bool = False
    user_defined_profile_mcm: list[float] | None = None
    random_seed: int = 42


class TransferScenarioItem(BaseModel):
    id: str
    scenario_set_id: str
    allocation_run_id: str | None = None
    scenario_code: str
    family_type: str
    title: str
    godavari_inflow_scenario: str
    krishna_inflow_scenario: str
    feasibility_status: str
    governance_status: str
    recommended_by: str | None = None
    recommended_rationale: str | None = None
    recommended_at: datetime | None = None
    presented_by: str | None = None
    presented_authority_name: str | None = None
    presented_notes: str | None = None
    presented_at: datetime | None = None
    total_transfer_mcm: float
    total_transfer_tmc: float
    total_loss_mcm: float
    total_energy_mwh: float
    user_profile_mcm: list[float] | None = None
    weekly_profile: list[dict[str, Any]] = Field(default_factory=list)
    godavari_impact: dict[str, Any] = Field(default_factory=dict)
    krishna_impact: dict[str, Any] = Field(default_factory=dict)
    value_of_transfer: dict[str, Any] = Field(default_factory=dict)
    legal_compliance: dict[str, Any] = Field(default_factory=dict)
    risk_summary: dict[str, Any] = Field(default_factory=dict)
    explanations: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[dict[str, Any]] = Field(default_factory=list)
    sensitivity: dict[str, Any] | None = None
    reservoir_trajectories: list[dict[str, Any]] = Field(default_factory=list)
    input_snapshot_hash: str | None = None
    solver_version: str | None = None
    random_seed: int
    is_demo: bool
    created_at: datetime
    completed_at: datetime | None = None


class TransferScenarioSetItem(BaseModel):
    id: str
    set_code: str
    title: str
    description: str | None = None
    scope_district_lgd: int | None = None
    project_code: str | None = None
    season: str
    year: int
    horizon_weeks: int
    inflow_mode: str
    godavari_inflow_scenario: str
    krishna_inflow_scenario: str
    link_ids: list[str] = Field(default_factory=list)
    legal_constraint_ids: list[str] = Field(default_factory=list)
    constraint_set_version: str
    objective_preset: str
    objective_mode: str
    weights: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict)
    precheck: dict[str, Any] = Field(default_factory=dict)
    status: str
    progress_pct: int
    is_demo: bool
    notice: str = "Scenario analysis only. Water transfer decisions and operations remain with authorized authorities."
    created_by: str
    created_at: datetime
    completed_at: datetime | None = None
    scenarios: list[TransferScenarioItem] = Field(default_factory=list)


class TransferScenarioSetStatusResponse(BaseModel):
    id: str
    set_code: str
    status: str
    progress_pct: int
    scenarios_total: int
    feasible_count: int
    infeasible_count: int
    blocked_count: int
    scenarios: list[TransferScenarioItem] = Field(default_factory=list)


class TransferImpactResponse(BaseModel):
    scenario_id: str
    scenario_code: str
    basin: Literal["godavari", "krishna"]
    feasibility_status: str
    impact: dict[str, Any]
    value_of_transfer: dict[str, Any]
    weekly_profile: list[dict[str, Any]]
    trajectories: list[dict[str, Any]]
    explanations: dict[str, Any]
    is_demo: bool
    notice: str = "Scenario analysis only. Water transfer decisions and operations remain with authorized authorities."


class TransferMarkRecommendedRequest(BaseModel):
    rationale: str = Field(min_length=5, max_length=2000)


class TransferPresentToAuthorityRequest(BaseModel):
    authority_name: str = Field(min_length=3, max_length=160)
    notes: str = Field(min_length=5, max_length=2000)
