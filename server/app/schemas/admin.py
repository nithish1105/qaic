"""Pydantic v2 contracts for Prompt 7 Administrator Portal endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AttentionItem(BaseModel):
    key: str
    category: Literal["approval", "request", "soil", "data_feed", "network", "alert"]
    title: str
    detail: str
    count: int
    severity: Literal["info", "warning", "critical"]
    href: str


class ReservoirGaugeSummary(BaseModel):
    id: str
    code: str
    name_en: str
    name_te: str | None = None
    district_lgd_code: int | None = None
    dead_storage_mcm: float
    live_capacity_mcm: float
    current_storage_mcm: float
    live_storage_mcm: float
    live_fill_pct: float
    water_level_m: float | None = None
    inflow_cusecs: float
    outflow_cusecs: float
    estimated_days_remaining: float | None = None
    source: str
    quality: str
    observed_at: datetime | None = None
    freshness_status: Literal["fresh", "stale", "missing"]
    is_demo: bool


class AdminOverviewResponse(BaseModel):
    scope_label: str
    district_lgd_code: int | None = None
    pending_attention_count: int
    attention_items: list[AttentionItem]
    reservoirs: list[ReservoirGaugeSummary]
    approved_plan: dict[str, Any] | None = None
    fairness_snapshot: dict[str, Any] = Field(default_factory=dict)
    recent_runs: list[dict[str, Any]]
    recent_audit: list[dict[str, Any]]
    is_demo: bool = True
    recommendation_notice: str = "Recommendations only. Dam and canal operations remain under authorized human control."


class ReservoirDetailResponse(BaseModel):
    reservoir: ReservoirGaugeSummary
    full_reservoir_level_m: float | None = None
    max_release_rate_m3s: float | None = None
    storage_curve: list[dict[str, float]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    historical_comparison: list[dict[str, Any]] = Field(default_factory=list)
    scenario_forecast: dict[str, Any] = Field(default_factory=dict)


class ManualReservoirObservationRequest(BaseModel):
    storage_mcm: float = Field(ge=0.0, le=50000.0)
    water_level_m: float | None = Field(default=None, ge=-100.0, le=5000.0)
    inflow_cusecs: float = Field(default=0.0, ge=0.0, le=5_000_000.0)
    outflow_cusecs: float = Field(default=0.0, ge=0.0, le=5_000_000.0)
    reason: str = Field(min_length=5, max_length=500)


class CanalFlowSummaryItem(BaseModel):
    canal_id: str
    code: str
    name_en: str
    hierarchy_type: str
    design_capacity_cumecs: float
    observed_flow_cumecs: float | None = None
    utilization_pct: float | None = None
    anomaly_flag: str | None = None
    observed_at: datetime | None = None
    source: str
    quality: str
    is_demo: bool


class SoilReportItem(BaseModel):
    id: str
    reference_code: str
    farmer_user_id: str | None = None
    village_lgd_code: int
    village_name_en: str | None = None
    district_lgd_code: int | None = None
    sample_date: datetime
    attachment_filename: str | None = None
    content_type: str | None = None
    file_size_bytes: int | None = None
    image_sha256: str | None = None
    sample_id_extracted: str | None = None
    has_stored_file: bool = False
    preview_svg_note: str | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    farmer_corrected_fields: dict[str, Any] | None = None
    ocr_provider: str | None = None
    ocr_raw_text: str | None = None
    ocr_boxes: list[dict[str, Any]] = Field(default_factory=list)
    ocr_field_confidences: dict[str, float] = Field(default_factory=dict)
    quality_gate: dict[str, Any] | None = None
    validation_warnings: list[str] = Field(default_factory=list)
    duplicate_warning: str | None = None
    ocr_status: str
    ocr_confidence: float | None = None
    assist_note: str | None = None
    status: str
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    is_demo: bool
    created_at: datetime


class SoilReportCorrectionRequest(BaseModel):
    corrected_fields: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=400)


class SoilReportVerifyRequest(BaseModel):
    decision: Literal["verified", "rejected", "needs_resampling"]
    review_notes: str = Field(min_length=5, max_length=1000)


class BulkRequestReviewPayload(BaseModel):
    request_ids: list[str] = Field(min_length=1, max_length=50)
    decision: Literal["under_review", "rejected", "approved"]
    review_notes: str = Field(min_length=5, max_length=1000)


class SystemSettingItem(BaseModel):
    key: str
    value: dict[str, Any]
    category: str
    description: str
    updated_by: str | None = None
    updated_at: datetime


class SystemSettingUpdateRequest(BaseModel):
    value: dict[str, Any]


class AlertRuleItem(BaseModel):
    id: str
    code: str
    name: str
    rule_type: str
    threshold_value: float
    is_enabled: bool
    severity: str
    notify_roles: list[str]
    email_enabled: bool
    sms_enabled: bool
    updated_at: datetime


class AlertRuleUpdateRequest(BaseModel):
    threshold_value: float = Field(ge=0.0, le=10000.0)
    is_enabled: bool
    severity: Literal["info", "warning", "critical"] = "warning"
    email_enabled: bool = True
    sms_enabled: bool = False


class AlertEvaluateResponse(BaseModel):
    evaluated_rules: int
    alerts_triggered: list[dict[str, Any]]


class ReportTemplateItem(BaseModel):
    id: str
    name: str
    description: str
    formats: list[str]


class ScheduledReportItem(BaseModel):
    id: str
    name: str
    template_id: str
    format: str
    scope_district_lgd: int | None = None
    season: str
    scenario: str
    cron_expr: str
    recipients: list[str]
    is_enabled: bool
    last_run_at: datetime | None = None
    created_at: datetime


class ScheduledReportCreateRequest(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    template_id: Literal[
        "season_summary",
        "village_allocation",
        "head_tail_fairness",
        "request_statistics",
        "reservoir_status",
        "optimizer_benchmark",
        "data_quality",
    ]
    format: Literal["pdf", "xlsx", "csv"] = "pdf"
    scope_district_lgd: int | None = None
    season: Literal["kharif", "rabi", "zaid"] = "kharif"
    scenario: Literal["dry", "normal", "wet"] = "normal"
    cron_expr: str = "0 7 * * 1"
    recipients: list[str] = Field(min_length=1, max_length=10)


class ImportWizardPreviewRequest(BaseModel):
    dataset_type: Literal["crops_csv", "reservoir_observations_csv", "groundwater_csv", "network_csv"]
    filename: str = Field(min_length=3, max_length=255)
    csv_text: str = Field(min_length=5, max_length=2_000_000)
    column_mapping: dict[str, str] = Field(default_factory=dict)
    is_demo: bool = False


class ImportWizardJobItem(BaseModel):
    id: str
    dataset_type: str
    filename: str
    checksum_sha256: str
    status: str
    rows_total: int
    rows_valid: int
    rows_inserted: int
    rows_updated: int
    errors: list[dict[str, Any]]
    diff_preview: dict[str, Any]
    is_demo: bool
    created_at: datetime
    committed_at: datetime | None = None
    rolled_back_at: datetime | None = None


class AuditChainVerifyResponse(BaseModel):
    intact: bool
    checked_entries: int
    broken_entry_id: int | None = None
    latest_hash: str | None = None


class UserStatusUpdateRequest(BaseModel):
    is_active: bool
    reason: str = Field(min_length=3, max_length=300)


class TwoFactorResetResponse(BaseModel):
    user_id: str
    email: str | None = None
    totp_secret: str
    totp_provisioning_uri: str
    sessions_revoked: int
