"""Agronomy, FAO-56 crop coefficients, calendars, and soil profile models."""

from __future__ import annotations

from datetime import datetime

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
from app.models.regions import _utcnow, _uuid_str


class Crop(Base):
    """Crop master catalog with irrigation efficiency and FAO-56 canopy/paddy defaults."""

    __tablename__ = "crops"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    crop_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name_hi: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name_ta: Mapped[str | None] = mapped_column(String(120), nullable=True)
    default_season: Mapped[str] = mapped_column(String(24), default="kharif", nullable=False)
    root_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_height_m: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    default_efficiency: Mapped[float] = mapped_column(Float, default=0.60, nullable=False)
    is_paddy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    puddling_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    percolation_mm_day: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_reference: Mapped[str] = mapped_column(
        String(200),
        default="FAO-56 Table 12 / APWRD Agronomy Manual",
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class CropCoefficient(Base):
    """FAO-56 stage crop coefficient (Kc) and yield-response factor (Ky)."""

    __tablename__ = "crop_coefficients"
    __table_args__ = (
        CheckConstraint("stage IN ('initial', 'development', 'mid', 'late')", name="kc_stage"),
        UniqueConstraint("crop_id", "stage", name="uq_crop_stage"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    crop_id: Mapped[str] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False)
    kc_value: Mapped[float] = mapped_column(Float, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    ky_stress_factor: Mapped[float | None] = mapped_column(Float, nullable=True)


class CropCalendar(Base):
    """Regional crop sowing/harvest window by district and season."""

    __tablename__ = "crop_calendars"
    __table_args__ = (
        CheckConstraint("season IN ('kharif', 'rabi', 'zaid')", name="calendar_season"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    crop_id: Mapped[str] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False, index=True)
    district_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    season: Mapped[str] = mapped_column(String(24), nullable=False)
    sowing_start_doy: Mapped[int] = mapped_column(Integer, nullable=False)
    sowing_end_doy: Mapped[int] = mapped_column(Integer, nullable=False)
    harvest_doy: Mapped[int] = mapped_column(Integer, nullable=False)
    is_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class VillageCropArea(Base):
    """Sown/irrigated acreage per village, crop, and season."""

    __tablename__ = "village_crop_areas"
    __table_args__ = (
        UniqueConstraint("village_lgd_code", "crop_id", "season", "year", name="uq_village_crop_season_year"),
        Index("ix_vca_village", "village_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    crop_id: Mapped[str] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False)
    season: Mapped[str] = mapped_column(String(24), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    irrigated_area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SoilProfile(Base):
    """Soil water retention and infiltration characteristics."""

    __tablename__ = "soil_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    district_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    mandal_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("mandals.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    village_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    soil_type: Mapped[str] = mapped_column(String(64), nullable=False)
    field_capacity_pct: Mapped[float] = mapped_column(Float, nullable=False)
    wilting_point_pct: Mapped[float] = mapped_column(Float, nullable=False)
    infiltration_rate_mm_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
