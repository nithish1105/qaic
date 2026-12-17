"""005 admin portal operations: settings, alert rules, soil reports queue, scheduled reports, import wizard, two-person approvals.

Revision ID: 005_admin_portal_operations
Revises: 004_optimization_and_quantum
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.db.base import Base
import app.models  # noqa: F401

revision = "005_admin_portal_operations"
down_revision = "004_optimization_and_quantum"
branch_labels = None
depends_on = None


def _col_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    return {c["name"] for c in inspect(bind).get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    dialect = bind.dialect.name

    if "is_visible_to_farmers" not in _col_names("allocation_runs"):
        with op.batch_alter_table("allocation_runs") as batch_op:
            batch_op.add_column(
                sa.Column("is_visible_to_farmers", sa.Boolean(), server_default=sa.false(), nullable=False)
            )

    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                ALTER TABLE allocation_runs DROP CONSTRAINT IF EXISTS ck_allocation_runs_valid_allocation_status;
                ALTER TABLE allocation_runs ADD CONSTRAINT ck_allocation_runs_valid_allocation_status CHECK (
                    status IN ('draft', 'queued', 'running', 'completed', 'completed_pending_approval',
                               'awaiting_second_approval', 'failed', 'cancelled', 'approved', 'rejected',
                               'superseded', 'withdrawn')
                );
                ALTER TABLE allocation_approvals DROP CONSTRAINT IF EXISTS ck_allocation_approvals_valid_approval_decision;
                ALTER TABLE allocation_approvals ADD CONSTRAINT ck_allocation_approvals_valid_approval_decision CHECK (
                    decision IN ('approved', 'rejected', 'withdrawn')
                );
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )

    new_tables = [
        "system_settings",
        "alert_rules",
        "soil_reports",
        "scheduled_reports",
        "import_wizard_jobs",
    ]
    missing = [t for t in new_tables if not inspector.has_table(t)]
    if missing:
        Base.metadata.create_all(
            bind=bind,
            tables=[Base.metadata.tables[t] for t in missing if t in Base.metadata.tables],
        )


def downgrade() -> None:
    pass
