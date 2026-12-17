"""003 crop demand, satellite observations, stress index, ML registry & jobs.

Revision ID: 003_crop_demand_and_ml
Revises: 002_water_network
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.db.base import Base
import app.models  # noqa: F401

revision = "003_crop_demand_and_ml"
down_revision = "002_water_network"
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

    # 1. Extend existing crops & crop_calendars tables
    _add_column_if_missing("crops", sa.Column("max_height_m", sa.Float(), server_default="1.0", nullable=False))
    _add_column_if_missing("crops", sa.Column("default_efficiency", sa.Float(), server_default="0.6", nullable=False))
    _add_column_if_missing("crops", sa.Column("is_paddy", sa.Boolean(), server_default=sa.false(), nullable=False))
    _add_column_if_missing("crops", sa.Column("puddling_mm", sa.Float(), server_default="0.0", nullable=False))
    _add_column_if_missing("crops", sa.Column("percolation_mm_day", sa.Float(), server_default="0.0", nullable=False))
    _add_column_if_missing(
        "crops",
        sa.Column(
            "source_reference",
            sa.String(200),
            server_default="FAO-56 Table 12 / APWRD Agronomy Manual",
            nullable=False,
        ),
    )
    _add_column_if_missing("crops", sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False))
    _add_column_if_missing("crops", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    _add_column_if_missing("crop_calendars", sa.Column("is_override", sa.Boolean(), server_default=sa.false(), nullable=False))
    _add_column_if_missing("crop_calendars", sa.Column("notes", sa.Text(), nullable=True))

    # 2. Ensure all newly added Prompt 5 tables exist (safe idempotent create_all for new tables)
    new_tables = [
        "satellite_observations",
        "ingestion_runs",
        "non_ag_demand_norms",
        "village_demand_periods",
        "village_stress_indices",
        "ml_model_registry",
        "demand_jobs",
    ]
    missing_tables = [t for t in new_tables if not inspector.has_table(t)]
    if missing_tables:
        Base.metadata.create_all(
            bind=bind,
            tables=[Base.metadata.tables[t] for t in missing_tables if t in Base.metadata.tables],
        )

    # 3. Optional TimescaleDB hypertables on PostgreSQL
    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                PERFORM create_hypertable('satellite_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('village_demand_periods', 'period_start_at', if_not_exists => TRUE, migrate_data => TRUE);
            EXCEPTION
                WHEN undefined_file OR feature_not_supported OR undefined_function THEN
                    RAISE NOTICE 'TimescaleDB hypertable skipped for Prompt 5 demand tables.';
            END $$;
            """
        )


def downgrade() -> None:
    pass
