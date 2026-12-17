"""Admin Portal operational models: system settings, alert rules, soil report verification queue, scheduled reports, and guided import jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.regions import JSONType, _utcnow, _uuid_str


class SystemSetting(Base):
    """Audited global operational settings managed by super_admin."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    value_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    category: Mapped[str] = mapped_column(String(48), default="operations", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class AlertRule(Base):
    """Configurable threshold & SLA alert definitions evaluated across portal feeds."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('reservoir_below_pct', 'feed_stale_days', 'network_validation_error', 'request_sla_hours', "
            "'gw_rapid_fall', 'canal_low_flow', 'soil_moisture_critical', 'rain_gauge_disagreement', 'device_silent')",
            name="valid_alert_rule_type",
        ),
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="valid_alert_severity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(48), nullable=False)
    threshold_value: Mapped[float] = mapped_column(Float, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(24), default="warning", nullable=False)
    notify_roles_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class SoilReport(Base):
    """Soil laboratory & field report verification queue with OCR extraction & quality checks."""

    __tablename__ = "soil_reports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_verification', 'needs_resampling', 'verified', 'rejected')",
            name="valid_soil_report_status",
        ),
        Index("ix_soil_rep_village", "village_lgd_code"),
        Index("ix_soil_rep_sha256", "image_sha256"),
        Index("ix_soil_rep_sample_id", "sample_id_extracted"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    reference_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    farmer_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    village_lgd_code: Mapped[int] = mapped_column(ForeignKey("villages.lgd_code", ondelete="RESTRICT"), nullable=False)
    sample_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    attachment_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sample_id_extracted: Mapped[str | None] = mapped_column(String(80), nullable=True)
    preview_svg_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_fields_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    ocr_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ocr_raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_boxes_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, nullable=True)
    ocr_field_confidences_json: Mapped[dict[str, float] | None] = mapped_column(JSONType, nullable=True)
    farmer_corrected_fields_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    quality_gate_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    validation_warnings_json: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    duplicate_warning: Mapped[str | None] = mapped_column(String(240), nullable=True)
    ocr_status: Mapped[str] = mapped_column(String(32), default="placeholder_no_ocr", nullable=False)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    assist_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending_verification", nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ScheduledReport(Base):
    """Configured scheduled report dispatches using pluggable email provider."""

    __tablename__ = "scheduled_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    format: Mapped[str] = mapped_column(String(16), default="pdf", nullable=False)
    scope_district_lgd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    season: Mapped[str] = mapped_column(String(24), default="kharif", nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    cron_expr: Mapped[str] = mapped_column(String(64), default="0 7 * * 1", nullable=False)
    recipients_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ImportWizardJob(Base):
    """Tracks guided CSV/network import previews, commits, checksums, and exact rollbacks."""

    __tablename__ = "import_wizard_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('previewed', 'committed', 'rolled_back', 'failed')", name="valid_import_job_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    dataset_type: Mapped[str] = mapped_column(String(48), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="previewed", nullable=False)
    rows_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_valid: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_inserted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_updated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    diff_preview_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    inserted_ids_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
