"""006 farmer portal, guided requests, soil OCR, evidence checker & multi-channel notifications.

Revision ID: 006_farmer_portal_ocr_evidence
Revises: 005_admin_portal_operations
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.models.regions import JSONType

revision = "006_farmer_portal_ocr_evidence"
down_revision = "005_admin_portal_operations"
branch_labels = None
depends_on = None


def _col_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    return {c["name"] for c in inspect(bind).get_columns(table_name)}


def _add_if_missing(table_name: str, columns: list[sa.Column]) -> None:
    existing = _col_names(table_name)
    missing = [col for col in columns if col.name not in existing]
    if not missing:
        return
    with op.batch_alter_table(table_name) as batch_op:
        for col in missing:
            batch_op.add_column(col)


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    _add_if_missing(
        "users",
        [
            sa.Column("preferred_locale", sa.String(8), server_default="en", nullable=False),
            sa.Column("farm_profile_json", JSONType, nullable=True),
            sa.Column("notification_prefs_json", JSONType, nullable=True),
            sa.Column("accessibility_prefs_json", JSONType, nullable=True),
            sa.Column("privacy_consent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deletion_reason", sa.Text(), nullable=True),
            sa.Column("onboarding_completed_at", sa.DateTime(timezone=True), nullable=True),
        ],
    )

    _add_if_missing(
        "water_requests",
        [
            sa.Column("client_draft_id", sa.String(80), nullable=True),
            sa.Column("reason_code", sa.String(48), nullable=True),
            sa.Column("crop_name", sa.String(120), nullable=True),
            sa.Column("affected_area_acres", sa.Float(), nullable=True),
            sa.Column("urgency_level", sa.String(24), server_default="normal", nullable=False),
            sa.Column("approved_volume_mcm", sa.Float(), nullable=True),
            sa.Column("season", sa.String(24), nullable=True),
            sa.Column("year", sa.Integer(), nullable=True),
            sa.Column("soil_report_id", sa.String(36), nullable=True),
            sa.Column("evidence_gps_json", JSONType, nullable=True),
            sa.Column("version", sa.Integer(), server_default="1", nullable=False),
            sa.Column("history_json", JSONType, nullable=True),
            sa.Column("evidence_summary_json", JSONType, nullable=True),
            sa.Column("evidence_checked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("info_requested_prompt", sa.Text(), nullable=True),
            sa.Column("allocation_run_id", sa.String(36), nullable=True),
            sa.Column("allocated_extra_mcm", sa.Float(), nullable=True),
            sa.Column("outcome_reason", sa.Text(), nullable=True),
            sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        ],
    )

    _add_if_missing(
        "soil_reports",
        [
            sa.Column("storage_key", sa.String(255), nullable=True),
            sa.Column("content_type", sa.String(120), nullable=True),
            sa.Column("file_size_bytes", sa.Integer(), nullable=True),
            sa.Column("image_sha256", sa.String(64), nullable=True),
            sa.Column("sample_id_extracted", sa.String(80), nullable=True),
            sa.Column("ocr_provider", sa.String(64), nullable=True),
            sa.Column("ocr_raw_text", sa.Text(), nullable=True),
            sa.Column("ocr_boxes_json", JSONType, nullable=True),
            sa.Column("ocr_field_confidences_json", JSONType, nullable=True),
            sa.Column("farmer_corrected_fields_json", JSONType, nullable=True),
            sa.Column("quality_gate_json", JSONType, nullable=True),
            sa.Column("validation_warnings_json", JSONType, nullable=True),
            sa.Column("duplicate_warning", sa.String(240), nullable=True),
        ],
    )

    _add_if_missing(
        "notifications",
        [
            sa.Column("locale", sa.String(8), server_default="en", nullable=False),
            sa.Column("delivery_status", sa.String(24), server_default="delivered", nullable=False),
            sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("provider_name", sa.String(64), nullable=True),
            sa.Column("external_message_id", sa.String(128), nullable=True),
            sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        ],
    )

    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                ALTER TABLE water_requests DROP CONSTRAINT IF EXISTS ck_water_requests_valid_request_type;
                ALTER TABLE water_requests ADD CONSTRAINT ck_water_requests_valid_request_type CHECK (
                    request_type IN (
                        'irrigation_release', 'canal_repair', 'tail_end_deficit', 'verification',
                        'low_rainfall', 'pump_failure', 'crop_stage_critical', 'delayed_canal_supply', 'other'
                    )
                );
                ALTER TABLE water_requests DROP CONSTRAINT IF EXISTS ck_water_requests_valid_request_status;
                ALTER TABLE water_requests ADD CONSTRAINT ck_water_requests_valid_request_status CHECK (
                    status IN (
                        'draft', 'submitted', 'needs_more_info', 'under_review',
                        'approved', 'partially_approved', 'rejected', 'withdrawn',
                        'included_in_run', 'fulfilled', 'expired'
                    )
                );
                ALTER TABLE notifications DROP CONSTRAINT IF EXISTS ck_notifications_valid_notif_channel;
                ALTER TABLE notifications ADD CONSTRAINT ck_notifications_valid_notif_channel CHECK (
                    channel IN ('in_app', 'sms', 'whatsapp', 'push')
                );
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )


def downgrade() -> None:
    pass
