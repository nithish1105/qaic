"""IoT device registry, security credentials, quality review, groundwater parameters, rollups & assistant analytics models."""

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

from app.db.base import Base, GeoColumn
from app.models.regions import JSONType, _utcnow, _uuid_str


class DeviceType(Base):
    """Catalog of supported IoT sensor/gateway hardware classes and physical bounds."""

    __tablename__ = "device_types"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)  # groundwater | canal | soil | rainfall | surface | gateway
    supported_metrics_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    physical_bounds_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    expected_cadence_seconds: Mapped[int] = mapped_column(Integer, default=3600, nullable=False)
    firmware_min_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)


class IoTDevice(Base):
    """Provisioned IoT field sensor or gateway with per-device token/certificate security."""

    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(
            "status IN ('provisioned', 'active', 'silent', 'faulty', 'maintenance', 'revoked')",
            name="valid_iot_device_status",
        ),
        Index("ix_iot_devices_status", "status"),
        Index("ix_iot_devices_type", "device_type_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    device_type_code: Mapped[str] = mapped_column(
        ForeignKey("device_types.code", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    hardware_class_note: Mapped[str] = mapped_column(
        String(160),
        default="Generic Standards-Compliant RTU",
        nullable=False,
    )
    firmware_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="provisioned", nullable=False)
    claim_code_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auth_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cert_fingerprint_sha256: Mapped[str | None] = mapped_column(String(128), nullable=True)
    allowed_topics_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    last_sequence_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    battery_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    signal_dbm: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_pct: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeviceInstallation(Base):
    """Physical location, datum elevation, well/canal binding, and depth metadata for an installed device."""

    __tablename__ = "device_installations"
    __table_args__ = (
        Index("ix_dev_inst_district", "district_lgd_code"),
        Index("ix_dev_inst_village", "village_lgd_code"),
        Index("ix_dev_inst_station", "station_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), unique=True, nullable=False)
    station_code: Mapped[str] = mapped_column(String(64), nullable=False)
    site_name: Mapped[str] = mapped_column(String(160), nullable=False)
    district_lgd_code: Mapped[int] = mapped_column(ForeignKey("districts.lgd_code", ondelete="RESTRICT"), nullable=False)
    mandal_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True)
    village_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    reservoir_id: Mapped[str | None] = mapped_column(ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True)
    command_area_id: Mapped[str | None] = mapped_column(ForeignKey("command_areas.id", ondelete="SET NULL"), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    elevation_masl: Mapped[float] = mapped_column(Float, default=20.0, nullable=False)
    measuring_point_height_m: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    sensor_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    aquifer_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    installed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DeviceCalibration(Base):
    """Versioned calibration curve / offset applied to raw telemetry at ingestion."""

    __tablename__ = "device_calibrations"
    __table_args__ = (Index("ix_dev_cal_dev_time", "device_id", "calibrated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(64), nullable=False)
    slope: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    offset: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    curve_json: Mapped[list[dict[str, float]] | None] = mapped_column(JSONType, nullable=True)
    source_reference: Mapped[str] = mapped_column(String(200), default="Field Dipper / Bench Check", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    calibrated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    calibrated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DeviceMaintenanceLog(Base):
    """Audited maintenance, calibration schedule, fault repair & revocation history per device."""

    __tablename__ = "device_maintenance_logs"
    __table_args__ = (Index("ix_dev_maint_dev_time", "device_id", "logged_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    action_type: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(String(240), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    performed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SensorDeadLetter(Base):
    """Quarantined malformed, unauthorized, replayed, or out-of-range telemetry packets."""

    __tablename__ = "sensor_dead_letters"
    __table_args__ = (Index("ix_sensor_dlq_time", "received_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topic: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    error_detail: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SensorRollupHourly(Base):
    """Materialized hourly rollup summary (mirrors TimescaleDB continuous aggregate for fast cross-DB queries)."""

    __tablename__ = "sensor_rollups_hourly"
    __table_args__ = (
        UniqueConstraint("sensor_id", "metric_type", "bucket_start", name="uq_sensor_rollup_hr"),
        Index("ix_sensor_rollup_hr_lookup", "sensor_id", "metric_type", "bucket_start"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    sensor_id: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(64), nullable=False)
    bucket_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    good_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    suspect_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mean_value: Mapped[float] = mapped_column(Float, nullable=False)
    min_value: Mapped[float] = mapped_column(Float, nullable=False)
    max_value: Mapped[float] = mapped_column(Float, nullable=False)


class SensorRollupDaily(Base):
    """Materialized daily rollup summary for fast long-range dashboards."""

    __tablename__ = "sensor_rollups_daily"
    __table_args__ = (
        UniqueConstraint("sensor_id", "metric_type", "bucket_date", name="uq_sensor_rollup_day"),
        Index("ix_sensor_rollup_day_lookup", "sensor_id", "metric_type", "bucket_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    sensor_id: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(64), nullable=False)
    bucket_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    good_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    suspect_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mean_value: Mapped[float] = mapped_column(Float, nullable=False)
    min_value: Mapped[float] = mapped_column(Float, nullable=False)
    max_value: Mapped[float] = mapped_column(Float, nullable=False)


class AquiferParameter(Base):
    """Editable, source-cited aquifer parameters (specific yield, effective area, seepage coeff) with confidence."""

    __tablename__ = "aquifer_parameters"
    __table_args__ = (
        UniqueConstraint("district_lgd_code", "mandal_lgd_code", "aquifer_unit", name="uq_aq_param_scope"),
        Index("ix_aq_param_dist", "district_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    district_lgd_code: Mapped[int] = mapped_column(ForeignKey("districts.lgd_code", ondelete="CASCADE"), nullable=False)
    mandal_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True)
    command_area_id: Mapped[str | None] = mapped_column(ForeignKey("command_areas.id", ondelete="SET NULL"), nullable=True)
    aquifer_unit: Mapped[str] = mapped_column(String(120), default="Alluvial & Semi-Confined Delta", nullable=False)
    specific_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    specific_yield_uncertainty: Mapped[float] = mapped_column(Float, default=0.03, nullable=False)
    specific_yield_confidence: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    aquifer_area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    area_uncertainty_pct: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    area_confidence: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    recession_rate_m_day: Mapped[float] = mapped_column(Float, default=0.008, nullable=False)
    canal_seepage_recharge_fraction: Mapped[float] = mapped_column(Float, default=0.35, nullable=False)
    source_reference: Mapped[str] = mapped_column(
        String(240),
        default="CGWB GEC-2015 Indicative Aquifer Norms (Demo)",
        nullable=False,
    )
    quality: Mapped[str] = mapped_column(String(32), default="estimated", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class GroundwaterStressThreshold(Base):
    """Configurable threshold rules for groundwater stress categories (CGWB norm aligned)."""

    __tablename__ = "groundwater_stress_thresholds"

    category: Mapped[str] = mapped_column(String(32), primary_key=True)  # safe | semi_critical | critical | over_exploited
    min_depth_m: Mapped[float] = mapped_column(Float, nullable=False)
    max_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_decline_m_year: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_note: Mapped[str] = mapped_column(String(240), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class AssistantFeedback(Base):
    """Anonymous helpfulness & error feedback for assistant review (zero farmer PII)."""

    __tablename__ = "assistant_feedback"
    __table_args__ = (Index("ix_asst_fb_time", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    role_mode: Mapped[str] = mapped_column(String(24), nullable=False)  # farmer | official
    locale: Mapped[str] = mapped_column(String(8), nullable=False)
    intent: Mapped[str] = mapped_column(String(64), nullable=False)
    rating: Mapped[str] = mapped_column(String(24), nullable=False)  # helpful | not_helpful | wrong
    comment_redacted: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AssistantAnalyticsEvent(Base):
    """Privacy-preserving anonymous telemetry for common intents, languages & fallback rates."""

    __tablename__ = "assistant_analytics_events"
    __table_args__ = (Index("ix_asst_evt_time", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    role_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    locale: Mapped[str] = mapped_column(String(8), nullable=False)
    detected_locale: Mapped[str] = mapped_column(String(8), nullable=False)
    intent: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_used: Mapped[str] = mapped_column(String(64), nullable=False)
    topic_label: Mapped[str] = mapped_column(String(120), nullable=False)
    grounding_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    was_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    was_refusal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    input_mode: Mapped[str] = mapped_column(String(16), default="text", nullable=False)  # text | voice
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
