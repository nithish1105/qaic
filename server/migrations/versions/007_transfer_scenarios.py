"""007 inter-basin transfer scenario sets, scenarios & allocation_runs.run_type.

Revision ID: 007_transfer_scenarios
Revises: 006_farmer_portal_ocr_evidence
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.models.regions import JSONType

revision = "007_transfer_scenarios"
down_revision = "006_farmer_portal_ocr_evidence"
branch_labels = None
depends_on = None


def _table_names() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _col_names(table_name: str) -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    tables = _table_names()

    if "allocation_runs" in tables and "run_type" not in _col_names("allocation_runs"):
        with op.batch_alter_table("allocation_runs") as batch_op:
            batch_op.add_column(
                sa.Column("run_type", sa.String(32), server_default="basin_allocation", nullable=False)
            )
            batch_op.create_index("ix_alloc_runs_type", ["run_type"])

    if "transfer_scenario_sets" not in tables:
        op.create_table(
            "transfer_scenario_sets",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("set_code", sa.String(48), nullable=False, unique=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("scope_district_lgd", sa.Integer(), sa.ForeignKey("districts.lgd_code", ondelete="SET NULL"), nullable=True),
            sa.Column("project_code", sa.String(64), nullable=True),
            sa.Column("season", sa.String(24), server_default="kharif", nullable=False),
            sa.Column("year", sa.Integer(), server_default="2025", nullable=False),
            sa.Column("horizon_weeks", sa.Integer(), server_default="8", nullable=False),
            sa.Column("inflow_mode", sa.String(24), server_default="single_pair", nullable=False),
            sa.Column("godavari_inflow_scenario", sa.String(24), server_default="normal", nullable=False),
            sa.Column("krishna_inflow_scenario", sa.String(24), server_default="dry", nullable=False),
            sa.Column("link_ids_json", JSONType, nullable=False),
            sa.Column("legal_constraint_ids_json", JSONType, nullable=False),
            sa.Column("constraint_set_version", sa.String(64), server_default="active-v1", nullable=False),
            sa.Column("objective_preset", sa.String(48), server_default="balanced", nullable=False),
            sa.Column("objective_mode", sa.String(24), server_default="weighted", nullable=False),
            sa.Column("weights_json", JSONType, nullable=False),
            sa.Column("config_json", JSONType, nullable=False),
            sa.Column("precheck_json", JSONType, nullable=False),
            sa.Column("status", sa.String(32), server_default="queued", nullable=False),
            sa.Column("progress_pct", sa.Integer(), server_default="0", nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_trset_scope_district", "transfer_scenario_sets", ["scope_district_lgd"])

    if "transfer_scenarios" not in tables:
        op.create_table(
            "transfer_scenarios",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("scenario_set_id", sa.String(36), sa.ForeignKey("transfer_scenario_sets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("allocation_run_id", sa.String(36), sa.ForeignKey("allocation_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("scenario_code", sa.String(48), nullable=False, unique=True),
            sa.Column("family_type", sa.String(32), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("godavari_inflow_scenario", sa.String(24), server_default="normal", nullable=False),
            sa.Column("krishna_inflow_scenario", sa.String(24), server_default="dry", nullable=False),
            sa.Column("feasibility_status", sa.String(32), server_default="pending", nullable=False),
            sa.Column("governance_status", sa.String(36), server_default="analysis_only", nullable=False),
            sa.Column("recommended_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("recommended_rationale", sa.Text(), nullable=True),
            sa.Column("recommended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("presented_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("presented_authority_name", sa.String(160), nullable=True),
            sa.Column("presented_notes", sa.Text(), nullable=True),
            sa.Column("presented_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("total_transfer_mcm", sa.Float(), server_default="0", nullable=False),
            sa.Column("total_transfer_tmc", sa.Float(), server_default="0", nullable=False),
            sa.Column("total_loss_mcm", sa.Float(), server_default="0", nullable=False),
            sa.Column("total_energy_mwh", sa.Float(), server_default="0", nullable=False),
            sa.Column("user_profile_mcm_json", JSONType, nullable=True),
            sa.Column("weekly_profile_json", JSONType, nullable=False),
            sa.Column("godavari_impact_json", JSONType, nullable=False),
            sa.Column("krishna_impact_json", JSONType, nullable=False),
            sa.Column("value_of_transfer_json", JSONType, nullable=False),
            sa.Column("legal_compliance_json", JSONType, nullable=False),
            sa.Column("risk_summary_json", JSONType, nullable=False),
            sa.Column("explanations_json", JSONType, nullable=False),
            sa.Column("assumptions_json", JSONType, nullable=False),
            sa.Column("sensitivity_json", JSONType, nullable=True),
            sa.Column("input_snapshot_hash", sa.String(64), nullable=True),
            sa.Column("solver_version", sa.String(80), nullable=True),
            sa.Column("random_seed", sa.Integer(), server_default="42", nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_trsc_set_id", "transfer_scenarios", ["scenario_set_id"])
        op.create_index("ix_trsc_alloc_run", "transfer_scenarios", ["allocation_run_id"])

    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                ALTER TABLE allocation_runs DROP CONSTRAINT IF EXISTS ck_allocation_runs_valid_alloc_run_type;
                ALTER TABLE allocation_runs ADD CONSTRAINT ck_allocation_runs_valid_alloc_run_type CHECK (
                    run_type IN ('basin_allocation', 'transfer_scenario')
                );
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )


def downgrade() -> None:
    pass
