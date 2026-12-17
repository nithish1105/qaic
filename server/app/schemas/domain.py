"""Domain API schemas for regions, water network, requests, allocations, notifications, and audit."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RegionSummary(BaseModel):
    lgd_code: int
    name_en: str
    name_te: str | None = None
    name_hi: str | None = None
    name_ta: str | None = None
    centroid_lat: float | None = None
    centroid_lon: float | None = None
    bbox: list[float] | None = None
    area_sq_km: float | None = None
    geometry_quality: str
    parent_lgd_code: int | None = None
    district_lgd_code: int | None = None


class RegionListResponse(BaseModel):
    items: list[RegionSummary]
    total: int
    scoped: bool


class PointLocateResponse(BaseModel):
    matched: bool
    district: dict[str, Any] | None = None
    mandal: dict[str, Any] | None = None
    village: dict[str, Any] | None = None


class BasinItem(BaseModel):
    id: str
    basin_code: str
    name_en: str
    name_te: str | None = None
    area_sq_km: float | None = None


class ReservoirItem(BaseModel):
    id: str
    code: str
    name_en: str
    name_te: str | None = None
    district_lgd_code: int | None = None
    full_reservoir_level_m: float | None = None
    dead_storage_mcm: float | None = None
    live_capacity_mcm: float | None = None
    is_demo: bool


class ReservoirCreateRequest(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    name_en: str = Field(min_length=2, max_length=160)
    name_te: str | None = Field(default=None, max_length=160)
    basin_id: str | None = None
    district_lgd_code: int | None = None
    full_reservoir_level_m: float | None = None
    dead_storage_mcm: float | None = None
    live_capacity_mcm: float | None = None
    longitude: float | None = Field(default=None, ge=76.0, le=86.0)
    latitude: float | None = Field(default=None, ge=12.0, le=20.0)
    is_demo: bool = False


class CanalItem(BaseModel):
    id: str
    code: str
    name_en: str
    name_te: str | None = None
    hierarchy_type: str
    reservoir_id: str | None = None
    design_capacity_cumecs: float | None = None
    length_km: float | None = None
    lining_status: str
    is_demo: bool


class AttachmentItem(BaseModel):
    id: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256_hex: str
    scan_status: str
    created_at: datetime


class WaterRequestCreate(BaseModel):
    village_lgd_code: int
    request_type: Literal[
        "irrigation_release",
        "canal_repair",
        "tail_end_deficit",
        "verification",
        "low_rainfall",
        "pump_failure",
        "crop_stage_critical",
        "delayed_canal_supply",
        "other",
    ]
    requested_volume_mcm: float | None = Field(default=None, gt=0, le=500)
    crop_stage_note: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=5, max_length=2000)
    is_draft: bool = False
    client_draft_id: str | None = Field(default=None, max_length=80)
    reason_code: str | None = Field(default=None, max_length=48)
    crop_name: str | None = Field(default=None, max_length=120)
    affected_area_acres: float | None = Field(default=None, gt=0, le=5000)
    urgency_level: Literal["normal", "high", "critical"] = "normal"
    soil_report_id: str | None = Field(default=None, max_length=36)
    evidence_gps: dict[str, Any] | None = None
    season: Literal["kharif", "rabi", "zaid"] | None = None
    year: int | None = None


class WaterRequestFarmerUpdate(BaseModel):
    request_type: (
        Literal[
            "irrigation_release",
            "canal_repair",
            "tail_end_deficit",
            "verification",
            "low_rainfall",
            "pump_failure",
            "crop_stage_critical",
            "delayed_canal_supply",
            "other",
        ]
        | None
    ) = None
    requested_volume_mcm: float | None = Field(default=None, gt=0, le=500)
    crop_stage_note: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, min_length=5, max_length=2000)
    reason_code: str | None = Field(default=None, max_length=48)
    crop_name: str | None = Field(default=None, max_length=120)
    affected_area_acres: float | None = Field(default=None, gt=0, le=5000)
    urgency_level: Literal["normal", "high", "critical"] | None = None
    soil_report_id: str | None = Field(default=None, max_length=36)
    evidence_gps: dict[str, Any] | None = None
    submit_now: bool = False


class WaterRequestWithdrawRequest(BaseModel):
    reason: str = Field(default="Withdrawn by farmer", min_length=2, max_length=300)


class WaterRequestReview(BaseModel):
    decision: Literal[
        "under_review",
        "needs_more_info",
        "approved",
        "partially_approved",
        "rejected",
        "fulfilled",
    ]
    review_notes: str = Field(min_length=3, max_length=1000)
    approved_volume_mcm: float | None = Field(default=None, gt=0, le=500)


class WaterRequestItem(BaseModel):
    id: str
    reference_code: str
    client_draft_id: str | None = None
    farmer_user_id: str
    village_lgd_code: int
    village_name_en: str | None = None
    district_lgd_code: int | None = None
    request_type: str
    reason_code: str | None = None
    crop_name: str | None = None
    affected_area_acres: float | None = None
    urgency_level: str = "normal"
    requested_volume_mcm: float | None = None
    approved_volume_mcm: float | None = None
    crop_stage_note: str | None = None
    description: str
    status: str
    season: str | None = None
    year: int | None = None
    soil_report_id: str | None = None
    evidence_gps: dict[str, Any] | None = None
    version: int = 1
    history: list[dict[str, Any]] = Field(default_factory=list)
    evidence_summary: dict[str, Any] | None = None
    evidence_checked_at: datetime | None = None
    info_requested_prompt: str | None = None
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    allocation_run_id: str | None = None
    allocated_extra_mcm: float | None = None
    outcome_reason: str | None = None
    withdrawn_at: datetime | None = None
    sla_hours_elapsed: float = 0.0
    sla_breached: bool = False
    current_village_demand_mcm: float | None = None
    current_village_allocated_mcm: float | None = None
    is_demo: bool
    created_at: datetime
    attachments: list[AttachmentItem] = Field(default_factory=list)


class WaterRequestListResponse(BaseModel):
    items: list[WaterRequestItem]
    total: int


class AllocationRunCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    scope_district_lgd: int | None = None
    project_code: str | None = Field(default=None, max_length=64)
    season: Literal["kharif", "rabi", "zaid"] = "kharif"
    solver_mode: Literal["qaoa_sim", "classical_baseline", "hybrid"] = "qaoa_sim"


class AllocationApprovalRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    justification: str = Field(min_length=5, max_length=2000)


class AllocationApprovalItem(BaseModel):
    id: str
    run_id: str
    approved_by: str
    approver_role: str
    decision: str
    justification: str
    signature_hash: str
    decided_at: datetime


class AllocationResultItem(BaseModel):
    id: str
    village_lgd_code: int
    demand_mcm: float
    allocated_mcm: float
    deficit_mcm: float
    satisfaction_pct: float
    head_tail_position: str | None = None
    rationale: str | None = None


class AllocationRunItem(BaseModel):
    id: str
    run_code: str
    title: str
    scope_district_lgd: int | None = None
    project_code: str | None = None
    season: str
    solver_mode: str
    status: str
    objective_value: float | None = None
    fairness_gini: float | None = None
    metrics_json: dict[str, Any] | None = None
    is_demo: bool
    created_by: str
    created_at: datetime
    completed_at: datetime | None = None
    approvals: list[AllocationApprovalItem] = Field(default_factory=list)
    results: list[AllocationResultItem] = Field(default_factory=list)


class AllocationRunListResponse(BaseModel):
    items: list[AllocationRunItem]
    total: int


class NotificationItem(BaseModel):
    id: str
    channel: str
    locale: str = "en"
    title: str
    body: str
    category: str
    reference_type: str | None = None
    reference_id: str | None = None
    delivery_status: str = "delivered"
    retry_count: int = 0
    provider_name: str | None = None
    scheduled_for: datetime | None = None
    sent_at: datetime | None = None
    read_at: datetime | None = None
    created_at: datetime


class NotificationPreferencesPayload(BaseModel):
    channels: dict[str, bool] = Field(
        default_factory=lambda: {"in_app": True, "sms": True, "whatsapp": False, "push": False}
    )
    quiet_hours: dict[str, Any] = Field(
        default_factory=lambda: {"enabled": True, "start_hour": 22, "end_hour": 6}
    )
    opted_out_categories: list[str] = Field(default_factory=list)


class NotificationListResponse(BaseModel):
    items: list[NotificationItem]
    unread_count: int


class AuditLogItem(BaseModel):
    id: int
    event_time: datetime
    actor_user_id: str | None = None
    actor_role: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    district_lgd_code: int | None = None
    ip_address: str | None = None
    request_id: str | None = None
    outcome: str
    details_json: dict[str, Any] | None = None
    prev_hash: str | None = None
    entry_hash: str


class AuditLogListResponse(BaseModel):
    items: list[AuditLogItem]
    total: int


class DataSourceItem(BaseModel):
    id: str
    name: str
    provider: str
    license: str
    url: str | None = None
    checksum_sha256: str | None = None
    notes: str | None = None
    ingested_at: datetime


class HealthResponse(BaseModel):
    status: str
    version: str
    env: str
    database: str
    redis: str
