"""Crop-water demand periods, non-agricultural reserve norms, stress index, ML registry & jobs."""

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


class NonAgDemandNorm(Base):
    """Configurable per-village or regional norms for high-priority non-agricultural water reserves."""

    __tablename__ = "non_ag_demand_norms"
    __table_args__ = (Index("ix_nonag_village", "village_lgd_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=True,
        unique=True,
    )
    district_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    estimated_population: Mapped[int] = mapped_column(Integer, default=2400, nullable=False)
    drinking_lpcd: Mapped[float] = mapped_column(Float, default=55.0, nullable=False)
    livestock_m3_day: Mapped[float] = mapped_column(Float, default=18.0, nullable=False)
    industrial_m3_day: Mapped[float] = mapped_column(Float, default=12.0, nullable=False)
    priority_class: Mapped[str] = mapped_column(String(32), default="protected_reserve", nullable=False)
    source_reference: Mapped[str] = mapped_column(
        String(200),
        default="JJM Rural 55 LPCD + Livestock Estimate",
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class VillageDemandPeriod(Base):
    """Computed village crop + non-agricultural water demand per period and rainfall scenario."""

    __tablename__ = "village_demand_periods"
    __table_args__ = (
        CheckConstraint("period_type IN ('weekly', 'monthly')", name="demand_period_type"),
        CheckConstraint("scenario IN ('dry', 'normal', 'wet')", name="demand_scenario"),
        CheckConstraint("season IN ('kharif', 'rabi', 'zaid')", name="demand_season"),
        UniqueConstraint(
            "village_lgd_code",
            "season",
            "year",
            "period_type",
            "period_index",
            "scenario",
            name="uq_vdp_village_season_period_scenario",
        ),
        Index("ix_vdp_lookup", "district_lgd_code", "season", "scenario", "period_type", "period_start_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    season: Mapped[str] = mapped_column(String(24), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_type: Mapped[str] = mapped_column(String(16), nullable=False)
    period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    period_label: Mapped[str] = mapped_column(String(48), nullable=False)
    period_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scenario: Mapped[str] = mapped_column(String(16), nullable=False)

    # Physics FAO-56 metrics (source of truth)
    et0_mm_day: Mapped[float] = mapped_column(Float, nullable=False)
    et0_method: Mapped[str] = mapped_column(String(32), default="penman_monteith", nullable=False)
    et0_confidence: Mapped[str] = mapped_column(String(32), default="high", nullable=False)
    rainfall_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    effective_rainfall_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    effective_rain_method: Mapped[str] = mapped_column(String(32), default="usda_scs", nullable=False)
    etc_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    paddy_special_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_irrigation_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gross_field_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Optimizer demand volumes (at-field vs grossed-up at-source + non-ag reserves)
    field_demand_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    delivery_loss_factor: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    at_source_demand_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    non_ag_drinking_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    non_ag_livestock_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    non_ag_industrial_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_demand_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Scenario uncertainty band around Normal expectation
    uncertainty_low_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    uncertainty_high_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # ML comparison & explainability (kept strictly separate from FAO-56 physics baseline)
    ml_refined_m3: Mapped[float | None] = mapped_column(Float, nullable=True)
    ml_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ml_explanation_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)

    # Full transparency & provenance
    crop_breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    calculation_steps_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    source_summary: Mapped[str] = mapped_column(String(240), nullable=False)
    quality_flag: Mapped[str] = mapped_column(String(32), default="estimated", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class VillageStressIndex(Base):
    """Transparent composite water-stress index per village."""

    __tablename__ = "village_stress_indices"
    __table_args__ = (
        CheckConstraint("stress_category IN ('low', 'moderate', 'high', 'critical')", name="valid_stress_cat"),
        UniqueConstraint("village_lgd_code", "season", "year", name="uq_vsi_village_season_year"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    district_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    season: Mapped[str] = mapped_column(String(24), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    stress_score: Mapped[float] = mapped_column(Float, nullable=False)
    stress_category: Mapped[str] = mapped_column(String(24), nullable=False)
    rainfall_deficit_component: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    soil_moisture_component: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ndvi_anomaly_component: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    groundwater_trend_component: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    formula_text: Mapped[str] = mapped_column(Text, nullable=False)
    calculation_mode: Mapped[str] = mapped_column(String(32), default="rule_based", nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(32), default="fresh", nullable=False)
    source_summary: Mapped[str] = mapped_column(String(240), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MLModelRegistry(Base):
    """Versioned ML model registry with validation metrics, drift baseline & human activation."""

    __tablename__ = "ml_model_registry"
    __table_args__ = (UniqueConstraint("model_key", "version", name="uq_ml_model_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    model_key: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    training_mode: Mapped[str] = mapped_column(String(48), default="demo_trained_synthetic", nullable=False)
    is_demo_trained: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data_window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    feature_names_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    training_baseline_stats_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    feature_importance_json: Mapped[dict[str, float]] = mapped_column(JSONType, default=dict, nullable=False)
    artifact_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    trained_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DemandJob(Base):
    """Queued / asynchronous job ledger for ingestion and FAO-56/ML recomputation."""

    __tablename__ = "demand_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    job_type: Mapped[str] = mapped_column(String(48), default="demand_recompute", nullable=False)
    season: Mapped[str] = mapped_column(String(24), default="kharif", nullable=False)
    district_lgd_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    result_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
