"""Operations, allocations, immutable approvals, requests, attachments, notifications, audit, idempotency."""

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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.regions import JSONType, _utcnow, _uuid_str


class AllocationRun(Base):
    """Optimization run record (human approval is tracked separately & immutably)."""

    __tablename__ = "allocation_runs"
    __table_args__ = (
        CheckConstraint(
            "solver_mode IN ('milp_highs', 'lp_highs', 'qaoa_sim', 'classical_baseline', 'hybrid')",
            name="valid_solver_mode",
        ),
        CheckConstraint(
            "status IN ('draft', 'queued', 'running', 'completed', 'completed_pending_approval', "
            "'awaiting_second_approval', 'failed', 'cancelled', 'approved', 'rejected', 'superseded', 'withdrawn')",
            name="valid_allocation_status",
        ),
        CheckConstraint(
            "run_type IN ('basin_allocation', 'transfer_scenario')",
            name="valid_alloc_run_type",
        ),
        Index("ix_alloc_runs_scope_district", "scope_district_lgd"),
        Index("ix_alloc_runs_type", "run_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    run_type: Mapped[str] = mapped_column(String(32), default="basin_allocation", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scope_district_lgd: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    season: Mapped[str] = mapped_column(String(24), default="kharif", nullable=False)
    solver_mode: Mapped[str] = mapped_column(String(32), default="milp_highs", nullable=False)
    uncertainty_mode: Mapped[str] = mapped_column(String(24), default="single", nullable=False)
    scenario: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    fairness_metric: Mapped[str] = mapped_column(String(32), default="max_min", nullable=False)
    objective_mode: Mapped[str] = mapped_column(String(24), default="weighted", nullable=False)
    horizon_weeks: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    fairness_gini: Mapped[float | None] = mapped_column(Float, nullable=True)
    weights_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    config_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    safety_checks_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    input_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    solver_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    random_seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    execution_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_visible_to_farmers: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AllocationResult(Base):
    """Village-level allocation recommendation produced by an AllocationRun."""

    __tablename__ = "allocation_results"
    __table_args__ = (
        UniqueConstraint("run_id", "village_lgd_code", name="uq_alloc_run_village"),
        Index("ix_alloc_res_village", "village_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), nullable=False)
    village_lgd_code: Mapped[int] = mapped_column(ForeignKey("villages.lgd_code", ondelete="CASCADE"), nullable=False)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    demand_mcm: Mapped[float] = mapped_column(Float, nullable=False)
    allocated_mcm: Mapped[float] = mapped_column(Float, nullable=False)
    deficit_mcm: Mapped[float] = mapped_column(Float, nullable=False)
    satisfaction_pct: Mapped[float] = mapped_column(Float, nullable=False)
    head_tail_position: Mapped[str | None] = mapped_column(String(24), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class AllocationApproval(Base):
    """Immutable human-in-the-loop sign-off record. DB trigger forbids UPDATE/DELETE."""

    __tablename__ = "allocation_approvals"
    __table_args__ = (
        CheckConstraint("decision IN ('approved', 'rejected', 'withdrawn')", name="valid_approval_decision"),
        Index("ix_alloc_approvals_run", "run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(ForeignKey("allocation_runs.id", ondelete="RESTRICT"), nullable=False)
    approved_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approver_role: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    justification: Mapped[str] = mapped_column(Text, nullable=False)
    signature_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class WaterRequest(Base):
    """Farmer water allocation / deficit / repair request with lifecycle versions and evidence checks."""

    __tablename__ = "water_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('irrigation_release', 'canal_repair', 'tail_end_deficit', 'verification', "
            "'low_rainfall', 'pump_failure', 'crop_stage_critical', 'delayed_canal_supply', 'other')",
            name="valid_request_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'needs_more_info', 'under_review', 'approved', "
            "'partially_approved', 'rejected', 'withdrawn', 'included_in_run', 'fulfilled', 'expired')",
            name="valid_request_status",
        ),
        Index("ix_water_req_farmer", "farmer_user_id"),
        Index("ix_water_req_village", "village_lgd_code"),
        Index("ix_water_req_client_draft", "farmer_user_id", "client_draft_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    reference_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    client_draft_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    farmer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    village_lgd_code: Mapped[int] = mapped_column(ForeignKey("villages.lgd_code", ondelete="RESTRICT"), nullable=False)
    request_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    crop_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    affected_area_acres: Mapped[float | None] = mapped_column(Float, nullable=True)
    urgency_level: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    requested_volume_mcm: Mapped[float | None] = mapped_column(Float, nullable=True)
    approved_volume_mcm: Mapped[float | None] = mapped_column(Float, nullable=True)
    crop_stage_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False)
    season: Mapped[str | None] = mapped_column(String(24), nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    soil_report_id: Mapped[str | None] = mapped_column(ForeignKey("soil_reports.id", ondelete="SET NULL"), nullable=True)
    evidence_gps_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    evidence_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    evidence_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    info_requested_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    allocation_run_id: Mapped[str | None] = mapped_column(ForeignKey("allocation_runs.id", ondelete="SET NULL"), nullable=True)
    allocated_extra_mcm: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class RequestAttachment(Base):
    """Uploaded document metadata (stored outside web root with pluggable virus scan status)."""

    __tablename__ = "request_attachments"
    __table_args__ = (
        CheckConstraint("scan_status IN ('pending', 'clean', 'quarantined')", name="valid_scan_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    request_id: Mapped[str] = mapped_column(ForeignKey("water_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    scan_status: Mapped[str] = mapped_column(String(24), default="clean", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class OCRExtraction(Base):
    """OCR extraction record for request attachments (populated cleanly by OCR worker later)."""

    __tablename__ = "ocr_extractions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    attachment_id: Mapped[str] = mapped_column(
        ForeignKey("request_attachments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Notification(Base):
    """User notifications (in-app, SMS, WhatsApp, Web Push dispatch & retry tracking)."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("channel IN ('in_app', 'sms', 'whatsapp', 'push')", name="valid_notif_channel"),
        Index("ix_notif_recipient_unread", "recipient_user_id", "read_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    recipient_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), default="in_app", nullable=False)
    locale: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="system", nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(24), default="delivered", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    """Append-only tamper-evident security & decision audit trail. DB trigger forbids UPDATE/DELETE."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('allowed', 'denied', 'error')", name="valid_audit_outcome"),
        Index("ix_audit_event_time", "event_time"),
        Index("ix_audit_actor", "actor_user_id"),
        Index("ix_audit_action", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(96), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district_lgd_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(16), default="allowed", nullable=False)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class IdempotencyKey(Base):
    """Stores idempotent POST responses keyed by (key, user_id, endpoint)."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (UniqueConstraint("key", "user_id", "endpoint", name="uq_idempotency_key_scope"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(160), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
