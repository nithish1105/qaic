"""Administrative, hydrological basin, and data provenance models (LGD natural keys)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, GeoColumn

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class DataSource(Base):
    """Provenance record for external or uploaded datasets."""

    __tablename__ = "data_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(160), nullable=False)
    license: Mapped[str] = mapped_column(String(160), nullable=False)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Basin(Base):
    """Major river basin (e.g., Krishna, Godavari, Pennar)."""

    __tablename__ = "basins"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    basin_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)

    sub_basins: Mapped[list[SubBasin]] = relationship(back_populates="basin", cascade="all, delete-orphan")


class SubBasin(Base):
    """Sub-basin hydrological unit within a Basin."""

    __tablename__ = "sub_basins"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    basin_id: Mapped[str] = mapped_column(ForeignKey("basins.id", ondelete="CASCADE"), nullable=False, index=True)
    sub_basin_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)

    basin: Mapped[Basin] = relationship(back_populates="sub_basins")


class District(Base):
    """Andhra Pradesh district keyed by official LGD code."""

    __tablename__ = "districts"
    __table_args__ = (
        CheckConstraint("geometry_quality IN ('polygon', 'approximate_point')", name="district_geom_quality"),
        Index("ix_districts_name_en", "name_en"),
    )

    lgd_code: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_hi: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_ta: Mapped[str | None] = mapped_column(String(160), nullable=True)
    centroid_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    bbox_json: Mapped[list[float] | None] = mapped_column(JSONType, nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    geometry_quality: Mapped[str] = mapped_column(String(32), default="polygon", nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)

    mandals: Mapped[list[Mandal]] = relationship(back_populates="district")


class Mandal(Base):
    """Andhra Pradesh mandal (sub-district) keyed by official LGD code."""

    __tablename__ = "mandals"
    __table_args__ = (
        CheckConstraint("geometry_quality IN ('polygon', 'approximate_point')", name="mandal_geom_quality"),
        Index("ix_mandals_district_lgd", "district_lgd_code"),
        Index("ix_mandals_name_en", "name_en"),
    )

    lgd_code: Mapped[int] = mapped_column(Integer, primary_key=True)
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="RESTRICT"),
        nullable=False,
    )
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_hi: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_ta: Mapped[str | None] = mapped_column(String(160), nullable=True)
    centroid_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    bbox_json: Mapped[list[float] | None] = mapped_column(JSONType, nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    geometry_quality: Mapped[str] = mapped_column(String(32), default="polygon", nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)

    district: Mapped[District] = relationship(back_populates="mandals")
    villages: Mapped[list[Village]] = relationship(back_populates="mandal")


class Village(Base):
    """Andhra Pradesh revenue village keyed by official LGD code."""

    __tablename__ = "villages"
    __table_args__ = (
        CheckConstraint("geometry_quality IN ('polygon', 'approximate_point')", name="village_geom_quality"),
        Index("ix_villages_mandal_lgd", "mandal_lgd_code"),
        Index("ix_villages_district_lgd", "district_lgd_code"),
        Index("ix_villages_name_en", "name_en"),
    )

    lgd_code: Mapped[int] = mapped_column(Integer, primary_key=True)
    mandal_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("mandals.lgd_code", ondelete="RESTRICT"),
        nullable=False,
    )
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="RESTRICT"),
        nullable=False,
    )
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_hi: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_ta: Mapped[str | None] = mapped_column(String(160), nullable=True)
    centroid_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    bbox_json: Mapped[list[float] | None] = mapped_column(JSONType, nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    geometry_quality: Mapped[str] = mapped_column(String(32), default="approximate_point", nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)

    mandal: Mapped[Mandal] = relationship(back_populates="villages")
