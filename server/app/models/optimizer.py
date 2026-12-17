"""Optimization trajectories, canal edge flows, LP dual shadow prices, QAOA experiments & benchmarks."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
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


class AllocationPeriodDelivery(Base):
    """Per-village, per-period, per-demand-class optimization recommendation."""

    __tablename__ = "allocation_period_deliveries"
    __table_args__ = (Index("ix_apd_run_period", "run_id", "period_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), nullable=False)
    village_lgd_code: Mapped[int] = mapped_column(ForeignKey("villages.lgd_code", ondelete="CASCADE"), nullable=False)
    period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    demand_class: Mapped[str] = mapped_column(String(32), default="irrigation", nullable=False)
    demand_m3: Mapped[float] = mapped_column(Float, nullable=False)
    allocated_m3: Mapped[float] = mapped_column(Float, nullable=False)
    deficit_m3: Mapped[float] = mapped_column(Float, nullable=False)
    reach_position: Mapped[str | None] = mapped_column(String(16), nullable=True)


class AllocationEdgeFlow(Base):
    """Canal / reach / transfer edge flow schedule and conveyance loss per period."""

    __tablename__ = "allocation_edge_flows"
    __table_args__ = (Index("ix_aef_run_period", "run_id", "period_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), nullable=False)
    edge_id: Mapped[str] = mapped_column(String(64), nullable=False)
    edge_code: Mapped[str] = mapped_column(String(64), nullable=False)
    edge_type: Mapped[str] = mapped_column(String(32), default="distributary", nullable=False)
    from_node_code: Mapped[str] = mapped_column(String(64), nullable=False)
    to_node_code: Mapped[str] = mapped_column(String(64), nullable=False)
    period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    flow_m3: Mapped[float] = mapped_column(Float, nullable=False)
    capacity_m3: Mapped[float] = mapped_column(Float, nullable=False)
    utilization_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    loss_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AllocationReservoirTrajectory(Base):
    """Reservoir water-balance storage, inflow, release, and carry-over trajectory."""

    __tablename__ = "allocation_reservoir_trajectories"
    __table_args__ = (Index("ix_art_run_period", "run_id", "period_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), nullable=False)
    reservoir_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reservoir_code: Mapped[str] = mapped_column(String(64), nullable=False)
    period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    start_storage_m3: Mapped[float] = mapped_column(Float, nullable=False)
    inflow_m3: Mapped[float] = mapped_column(Float, nullable=False)
    release_m3: Mapped[float] = mapped_column(Float, nullable=False)
    evap_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_transfer_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    end_storage_m3: Mapped[float] = mapped_column(Float, nullable=False)
    dead_storage_m3: Mapped[float] = mapped_column(Float, nullable=False)
    max_storage_m3: Mapped[float] = mapped_column(Float, nullable=False)


class AllocationConstraintShadow(Base):
    """Binding constraints, dual shadow prices from LP relaxation, and rule-based explanations."""

    __tablename__ = "allocation_constraint_shadows"
    __table_args__ = (Index("ix_acs_run", "run_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), nullable=False)
    constraint_key: Mapped[str] = mapped_column(String(120), nullable=False)
    constraint_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_code: Mapped[str] = mapped_column(String(80), nullable=False)
    period_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    limit_value_m3: Mapped[float] = mapped_column(Float, nullable=False)
    observed_value_m3: Mapped[float] = mapped_column(Float, nullable=False)
    slack_m3: Mapped[float] = mapped_column(Float, nullable=False)
    shadow_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_binding: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)


class QuantumExperimentRun(Base):
    """Experimental QUBO/QAOA simulator run record benchmarked against exact classical MILP."""

    __tablename__ = "quantum_experiment_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    allocation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("allocation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    n_villages: Mapped[int] = mapped_column(Integer, nullable=False)
    n_levels: Mapped[int] = mapped_column(Integer, nullable=False)
    n_periods: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    n_qubits: Mapped[int] = mapped_column(Integer, nullable=False)
    qubo_size: Mapped[int] = mapped_column(Integer, nullable=False)
    qubo_density: Mapped[float] = mapped_column(Float, nullable=False)
    p_depth: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    optimizer_name: Mapped[str] = mapped_column(String(24), default="COBYLA", nullable=False)
    shots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    noise_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    qubo_matrix_json: Mapped[list[list[float]]] = mapped_column(JSONType, default=list, nullable=False)
    convergence_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    bitstring_histogram_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    raw_feasibility_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    repaired_feasibility_rate: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    milp_objective: Mapped[float] = mapped_column(Float, nullable=False)
    qaoa_best_objective: Mapped[float] = mapped_column(Float, nullable=False)
    optimality_gap_pct: Mapped[float] = mapped_column(Float, nullable=False)
    sa_objective: Mapped[float | None] = mapped_column(Float, nullable=True)
    greedy_objective: Mapped[float | None] = mapped_column(Float, nullable=True)
    brute_force_objective: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class OptimizerBenchmark(Base):
    """Multi-size solver benchmark record (MILP, QAOA Simulator, Simulated Annealing, Greedy, Brute-Force)."""

    __tablename__ = "optimizer_benchmarks"
    __table_args__ = (Index("ix_bench_suite", "suite_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    suite_id: Mapped[str] = mapped_column(String(64), nullable=False)
    n_villages: Mapped[int] = mapped_column(Integer, nullable=False)
    n_levels: Mapped[int] = mapped_column(Integer, nullable=False)
    n_periods: Mapped[int] = mapped_column(Integer, nullable=False)
    n_qubits: Mapped[int] = mapped_column(Integer, nullable=False)
    circuit_depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    solver_name: Mapped[str] = mapped_column(String(48), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    objective_value: Mapped[float] = mapped_column(Float, nullable=False)
    optimality_gap_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    feasibility_rate: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    runtime_ms: Mapped[float] = mapped_column(Float, nullable=False)
    n_evals: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
