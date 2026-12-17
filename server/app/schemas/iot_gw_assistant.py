"""Pydantic v2 request and response schemas for IoT telemetry, groundwater analytics, and voice assistant."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MeasurementInput(BaseModel):
    metric_type: str = Field(min_length=2, max_length=64)
    value: float
    unit: str = Field(default="unit", min_length=1, max_length=32)


class TelemetryFrameInput(BaseModel):
    schema_version: str = Field(default="1.0", max_length=16)
    firmware_version: str = Field(default="1.0.0", max_length=32)
    device_code: str = Field(min_length=2, max_length=64)
    device_type: str | None = None
    observed_at: datetime
    sequence_no: int | None = Field(default=None, ge=0)
    idempotency_key: str | None = Field(default=None, max_length=160)
    is_backfill: bool = False
    is_demo: bool = False
    topic: str | None = None
    device_token: str | None = None
    cert_fingerprint: str | None = None
    measurements: list[MeasurementInput] = Field(min_length=1)
    health: dict[str, float] | None = None


class IoTIngestRequest(BaseModel):
    schema_version: str = Field(default="1.0", max_length=16)
    gateway_code: str | None = None
    device_token: str | None = None
    cert_fingerprint: str | None = None
    topic: str | None = None
    is_demo: bool = False
    # Supports either batch (`frames`) or single frame (`device_code` + `measurements`)
    frames: list[dict[str, Any]] | None = None
    device_code: str | None = None
    device_type: str | None = None
    observed_at: datetime | None = None
    sequence_no: int | None = None
    idempotency_key: str | None = None
    measurements: list[MeasurementInput] | None = None
    health: dict[str, float] | None = None


class IoTIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    dead_lettered: int
    quality_counts: dict[str, int]
    errors: list[dict[str, str]] = Field(default_factory=list)


class DeviceRegisterRequest(BaseModel):
    device_code: str = Field(min_length=3, max_length=64)
    device_type_code: Literal[
        "piezometer_dwlr",
        "canal_flow_meter",
        "soil_moisture_sensor",
        "rain_gauge",
        "surface_water_level_sensor",
        "iot_gateway",
    ]
    name: str = Field(min_length=3, max_length=160)
    hardware_class_note: str = Field(default="Generic Standards-Compliant RTU", max_length=160)
    firmware_version: str = Field(default="1.0.0", max_length=32)
    district_lgd_code: int = 510
    mandal_lgd_code: int | None = None
    village_lgd_code: int | None = None
    canal_id: str | None = None
    reservoir_id: str | None = None
    station_code: str | None = None
    site_name: str | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    elevation_masl: float = 20.0
    measuring_point_height_m: float = 0.5
    sensor_depth_m: float | None = None
    aquifer_type: str | None = None
    claim_ttl_hours: int = Field(default=72, ge=1, le=720)
    is_demo: bool = False


class DeviceRegisterResponse(BaseModel):
    device_id: str
    device_code: str
    status: str
    claim_code: str
    claim_expires_at: datetime
    allowed_topics: list[str]
    notice: str = "Store claim_code securely; it is shown once and expires after provisioning."


class DeviceClaimRequest(BaseModel):
    claim_code: str = Field(min_length=6, max_length=128)
    cert_fingerprint_sha256: str | None = Field(default=None, max_length=128)


class DeviceClaimResponse(BaseModel):
    device_code: str
    status: str
    device_token: str
    allowed_topics: list[str]
    notice: str = "Store device_token securely on the hardware gateway; it cannot be displayed again."


class DeviceSummaryItem(BaseModel):
    id: str
    device_code: str
    device_type_code: str
    name: str
    status: str
    firmware_version: str
    district_lgd_code: int | None = None
    village_lgd_code: int | None = None
    station_code: str | None = None
    site_name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    elevation_masl: float | None = None
    battery_pct: float | None = None
    signal_dbm: float | None = None
    uptime_pct: float
    last_seen_at: datetime | None = None
    latest_value: float | None = None
    latest_unit: str | None = None
    latest_quality: str | None = None
    is_demo: bool


class DeviceCalibrationCreateRequest(BaseModel):
    metric_type: str = Field(min_length=2, max_length=64)
    slope: float = Field(default=1.0, gt=0.0, le=10.0)
    offset: float = Field(default=0.0, ge=-100.0, le=100.0)
    curve_points: list[dict[str, float]] | None = None
    source_reference: str = Field(min_length=3, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)


class DeviceStatusUpdateRequest(BaseModel):
    status: Literal["active", "maintenance", "faulty", "revoked", "silent"]
    summary: str = Field(min_length=4, max_length=240)
    notes: str | None = Field(default=None, max_length=1000)


class ReadingQCReviewRequest(BaseModel):
    action: Literal["accept", "reject", "annotate"]
    notes: str = Field(min_length=3, max_length=1000)


class AquiferParameterUpdateRequest(BaseModel):
    district_lgd_code: int = 510
    mandal_lgd_code: int | None = None
    aquifer_unit: str = Field(default="Krishna Delta Alluvial Aquifer", max_length=120)
    specific_yield: float | None = Field(default=None, gt=0.0, le=0.50)
    specific_yield_uncertainty: float = Field(default=0.03, ge=0.0, le=0.20)
    specific_yield_confidence: Literal["high", "medium", "low"] = "medium"
    aquifer_area_ha: float | None = Field(default=None, gt=0.0, le=5_000_000.0)
    area_uncertainty_pct: float = Field(default=10.0, ge=0.0, le=75.0)
    area_confidence: Literal["high", "medium", "low"] = "medium"
    recession_rate_m_day: float = Field(default=0.008, ge=0.0, le=0.5)
    canal_seepage_recharge_fraction: float = Field(default=0.35, ge=0.0, le=1.0)
    source_reference: str = Field(min_length=5, max_length=240)
    quality: Literal["measured", "estimated", "digitized_unverified", "demo_synthetic"] = "estimated"
    is_demo: bool = False


class GroundwaterThresholdUpdateRequest(BaseModel):
    min_depth_m: float = Field(ge=0.0, le=200.0)
    max_depth_m: float | None = Field(default=None, ge=0.0, le=200.0)
    min_decline_m_year: float = Field(default=0.0, ge=-5.0, le=20.0)
    source_note: str = Field(min_length=3, max_length=240)


class AssistantChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=800)
    session_id: str = Field(default="default", min_length=1, max_length=64)
    preferred_locale: Literal["en", "te", "hi", "ta"] | None = None
    low_bandwidth: bool = False
    speech_speed: float = Field(default=1.0, ge=0.6, le=1.6)
    stream: bool = False


class AssistantChatResponse(BaseModel):
    reply_text: str
    transcript: str | None = None
    detected_locale: str
    effective_locale: str
    intent: str
    tools_called: list[str]
    source_citation: str
    is_demo: bool
    is_estimated: bool
    grounding_passed: bool
    was_fallback: bool
    was_refusal: bool
    latency_ms: float
    bcp47_lang: str
    audio_base64_wav: str | None = None
    low_bandwidth: bool
    guided_prefill: dict[str, Any] | None = None
    disclaimer: str
    status_badge: str = "demo_validated_only"


class AssistantFeedbackRequest(BaseModel):
    session_id: str = Field(default="default", max_length=64)
    locale: Literal["en", "te", "hi", "ta"] = "en"
    intent: str = Field(min_length=2, max_length=64)
    rating: Literal["helpful", "not_helpful", "wrong"]
    comment: str | None = Field(default=None, max_length=500)
