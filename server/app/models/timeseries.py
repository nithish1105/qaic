"""Time-series observation and connector ingestion tracking models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.regions import _utcnow, _uuid_str


class ReservoirObservation(Base):
    """Time-series reservoir storage, inflow, and outflow telemetry."""

    __tablename__ = "reservoir_observations"
    __table_args__ = (Index("ix_res_obs_time", "reservoir_id", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    reservoir_id: Mapped[str] = mapped_column(ForeignKey("reservoirs.id", ondelete="CASCADE"), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    water_level_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    storage_mcm: Mapped[float] = mapped_column(Float, nullable=False)
    inflow_cusecs: Mapped[float | None] = mapped_column(Float, nullable=True)
    outflow_cusecs: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="measured", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class CanalObservation(Base):
    """Time-series canal gauge flow and gate opening telemetry."""

    __tablename__ = "canal_observations"
    __table_args__ = (Index("ix_canal_obs_time", "canal_id", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    canal_id: Mapped[str] = mapped_column(ForeignKey("canals.id", ondelete="CASCADE"), nullable=False)
    node_id: Mapped[str | None] = mapped_column(ForeignKey("canal_nodes.id", ondelete="SET NULL"), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    flow_cusecs: Mapped[float] = mapped_column(Float, nullable=False)
    gauge_height_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    gate_opening_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="measured", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RainfallObservation(Base):
    """Time-series rainfall telemetry by district/mandal/village."""

    __tablename__ = "rainfall_observations"
    __table_args__ = (Index("ix_rain_obs_time", "district_lgd_code", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    mandal_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True)
    village_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rainfall_mm: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="measured", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class WeatherObservation(Base):
    """Time-series meteorology driving Penman-Monteith ET0 calculations."""

    __tablename__ = "weather_observations"
    __table_args__ = (Index("ix_weather_obs_time", "district_lgd_code", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    mandal_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    temp_min_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_max_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_speed_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    solar_radiation_mj_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    et0_mm_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="measured", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class GroundwaterObservation(Base):
    """Time-series piezometer depth-to-water telemetry."""

    __tablename__ = "groundwater_observations"
    __table_args__ = (Index("ix_gw_obs_time", "village_lgd_code", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    village_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True)
    mandal_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True)
    station_code: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    depth_to_water_m: Mapped[float] = mapped_column(Float, nullable=False)
    raw_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    water_level_masl: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="measured", nullable=False)
    quality_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SensorReading(Base):
    """Generic IoT / SCADA sensor reading with raw + calibrated values and QC audit flags."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        Index("ix_sensor_readings_time", "sensor_id", "observed_at"),
        Index("ix_sensor_readings_idem", "idempotency_key", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    sensor_id: Mapped[str] = mapped_column(String(80), nullable=False)
    village_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    metric_type: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    raw_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="good", nullable=False)
    quality_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sequence_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)  # auto | accepted | rejected | annotated
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SatelliteObservation(Base):
    """Sentinel-2 NDVI & surface soil moisture index aggregated per village or command area."""

    __tablename__ = "satellite_observations"
    __table_args__ = (Index("ix_sat_obs_time", "village_lgd_code", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=True,
    )
    command_area_id: Mapped[str | None] = mapped_column(
        ForeignKey("command_areas.id", ondelete="SET NULL"),
        nullable=True,
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ndvi_mean: Mapped[float] = mapped_column(Float, nullable=False)
    ndvi_anomaly: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    soil_moisture_index: Mapped[float] = mapped_column(Float, nullable=False)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality: Mapped[str] = mapped_column(String(32), default="estimated", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class IngestionRun(Base):
    """Data-source connector execution ledger for freshness and quality monitoring."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (Index("ix_ingestion_connector_time", "connector_key", "finished_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    connector_key: Mapped[str] = mapped_column(String(48), nullable=False)
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), default="success", nullable=False)
    records_ingested: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_fields_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quality_badge: Mapped[str] = mapped_column(String(32), default="demo_synthetic", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
