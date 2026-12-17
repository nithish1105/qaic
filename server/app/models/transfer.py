"""Godavari-Krishna inter-basin transfer scenario sets, scenarios, sensitivity, and governance records."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.regions import JSONType, _utcnow, _uuid_str


class TransferScenarioSet(Base):
    """Saved multi-scenario inter-basin comparison family (No Transfer baseline + transfer alternatives)."""

    __tablename__ = "transfer_scenario_sets"
    __table_args__ = (
        CheckConstraint(
            "inflow_mode IN ('single_pair', 'matrix_3x3', 'robust')",
            name="valid_transfer_inflow_mode",
        ),
        CheckConstraint(
            "status IN ('draft', 'queued', 'running', 'completed', 'completed_with_warnings', 'failed')",
            name="valid_transfer_set_status",
        ),
        Index("ix_trset_scope_district", "scope_district_lgd"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    set_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope_district_lgd: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    season: Mapped[str] = mapped_column(String(24), default="kharif", nullable=False)
    year: Mapped[int] = mapped_column(Integer, default=2025, nullable=False)
    horizon_weeks: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    inflow_mode: Mapped[str] = mapped_column(String(24), default="single_pair", nullable=False)
    godavari_inflow_scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    krishna_inflow_scenario: Mapped[str] = mapped_column(String(24), default="dry", nullable=False)
    link_ids_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    legal_constraint_ids_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    constraint_set_version: Mapped[str] = mapped_column(String(64), default="active-v1", nullable=False)
    objective_preset: Mapped[str] = mapped_column(String(48), default="balanced", nullable=False)
    objective_mode: Mapped[str] = mapped_column(String(24), default="weighted", nullable=False)
    weights_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    precheck_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TransferScenario(Base):
    """Individual transfer policy scenario backed by an AllocationRun (run_type='transfer_scenario')."""

    __tablename__ = "transfer_scenarios"
    __table_args__ = (
        CheckConstraint(
            "family_type IN ('no_transfer', 'conservative', 'moderate', 'recommended', 'user_defined')",
            name="valid_transfer_family_type",
        ),
        CheckConstraint(
            "feasibility_status IN ('pending', 'feasible', 'infeasible', 'constraint_not_defined', 'failed')",
            name="valid_transfer_feasibility",
        ),
        CheckConstraint(
            "governance_status IN ('analysis_only', 'recommended_for_discussion', 'presented_to_authority')",
            name="valid_transfer_governance",
        ),
        Index("ix_trsc_set_id", "scenario_set_id"),
        Index("ix_trsc_alloc_run", "allocation_run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    scenario_set_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_scenario_sets.id", ondelete="CASCADE"),
        nullable=False,
    )
    allocation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("allocation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    scenario_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    family_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    godavari_inflow_scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    krishna_inflow_scenario: Mapped[str] = mapped_column(String(24), default="dry", nullable=False)
    feasibility_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    governance_status: Mapped[str] = mapped_column(String(36), default="analysis_only", nullable=False)
    recommended_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    recommended_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    presented_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    presented_authority_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    presented_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    presented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    total_transfer_mcm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_transfer_tmc: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_loss_mcm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_energy_mwh: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    user_profile_mcm_json: Mapped[list[float] | None] = mapped_column(JSONType, nullable=True)
    weekly_profile_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    godavari_impact_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    krishna_impact_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    value_of_transfer_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    legal_compliance_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    risk_summary_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    explanations_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    assumptions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    sensitivity_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)

    input_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    solver_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    random_seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
