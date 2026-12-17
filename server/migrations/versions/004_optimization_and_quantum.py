"""004 optimization trajectories, LP dual shadow prices, QUBO/QAOA experiments & benchmarks.

Revision ID: 004_optimization_and_quantum
Revises: 003_crop_demand_and_ml
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.db.base import Base
import app.models  # noqa: F401
from app.models.regions import JSONType

revision = "004_optimization_and_quantum"
down_revision = "003_crop_demand_and_ml"
branch_labels = None
depends_on = None


def _col_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    return {c["name"] for c in inspect(bind).get_columns(table_name)}


def _add_column_if_missing(table_name: str, column: sa.Column[object]) -> None:
    if column.name not in _col_names(table_name):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    dialect = bind.dialect.name

    # 1. Extend allocation_runs for full Prompt 6 reproducibility & lifecycle
    _add_column_if_missing("allocation_runs", sa.Column("uncertainty_mode", sa.String(24), server_default="single", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("scenario", sa.String(24), server_default="normal", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("fairness_metric", sa.String(32), server_default="max_min", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("objective_mode", sa.String(24), server_default="weighted", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("horizon_weeks", sa.Integer(), server_default="4", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("progress_pct", sa.Integer(), server_default="0", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("weights_json", JSONType, nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("config_json", JSONType, nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("safety_checks_json", JSONType, nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("input_snapshot_hash", sa.String(64), nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("solver_version", sa.String(80), nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("random_seed", sa.Integer(), server_default="42", nullable=False))
    _add_column_if_missing("allocation_runs", sa.Column("execution_time_ms", sa.Float(), nullable=True))
    _add_column_if_missing("allocation_runs", sa.Column("error_message", sa.Text(), nullable=True))

    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                ALTER TABLE allocation_runs DROP CONSTRAINT IF EXISTS ck_allocation_runs_valid_solver_mode;
                ALTER TABLE allocation_runs ADD CONSTRAINT ck_allocation_runs_valid_solver_mode CHECK (
                    solver_mode IN ('milp_highs', 'lp_highs', 'qaoa_sim', 'classical_baseline', 'hybrid')
                );
                ALTER TABLE allocation_runs DROP CONSTRAINT IF EXISTS ck_allocation_runs_valid_allocation_status;
                ALTER TABLE allocation_runs ADD CONSTRAINT ck_allocation_runs_valid_allocation_status CHECK (
                    status IN ('draft', 'queued', 'running', 'completed', 'completed_pending_approval',
                               'failed', 'cancelled', 'approved', 'rejected', 'superseded')
                );
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )

    # 2. Ensure newly added Prompt 6 tables exist idempotently
    new_tables = [
        "allocation_period_deliveries",
        "allocation_edge_flows",
        "allocation_reservoir_trajectories",
        "allocation_constraint_shadows",
        "quantum_experiment_runs",
        "optimizer_benchmarks",
    ]
    missing_tables = [t for t in new_tables if not inspector.has_table(t)]
    if missing_tables:
        Base.metadata.create_all(
            bind=bind,
            tables=[Base.metadata.tables[t] for t in missing_tables if t in Base.metadata.tables],
        )


def downgrade() -> None:
    pass
