"""Pydantic v2 request and response schemas for Crop-Water Demand, Stress Index, Ingestion, and ML Registry."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class CropStageItem(BaseModel):
    stage: Literal["initial", "development", "mid", "late"]
    kc_value: float = Field(ge=0.05, le=2.5)
    duration_days: int = Field(ge=1, le=300)
    ky_stress_factor: float | None = Field(default=None, ge=0.0, le=3.0)


class CropCalendarItem(BaseModel):
    id: str
    district_lgd_code: int | None
    season: Literal["kharif", "rabi", "zaid"]
    sowing_start_doy: int = Field(ge=1, le=366)
    sowing_end_doy: int = Field(ge=1, le=366)
    harvest_doy: int = Field(ge=1, le=366)
    is_override: bool
    notes: str | None = None


class CropReferenceItem(BaseModel):
    id: str
    crop_code: str
    name_en: str
    name_te: str | None = None
    name_hi: str | None = None
    name_ta: str | None = None
    default_season: str
    root_depth_m: float | None = None
    max_height_m: float
    default_efficiency: float
    is_paddy: bool
    puddling_mm: float
    percolation_mm_day: float
    source_reference: str
    is_demo: bool
    stages: list[CropStageItem]
    calendars: list[CropCalendarItem]


class CropReferenceUpdateRequest(BaseModel):
    default_efficiency: float | None = Field(default=None, ge=0.25, le=0.98)
    puddling_mm: float | None = Field(default=None, ge=0.0, le=400.0)
    percolation_mm_day: float | None = Field(default=None, ge=0.0, le=15.0)
    source_reference: str | None = Field(default=None, max_length=200)
    stages: list[CropStageItem] | None = None
    calendar_override: CropCalendarItem | None = None


class CropCsvImportRequest(BaseModel):
    csv_text: str = Field(min_length=10)
    is_demo: bool = False


class CropCsvImportResponse(BaseModel):
    inserted: int
    updated: int
    errors: list[str]
    checksum_sha256: str


class DemandPeriodItem(BaseModel):
    id: str
    period_type: str
    period_index: int
    period_label: str
    period_start_at: datetime
    period_end_at: datetime
    et0_mm_day: float
    et0_method: str
    et0_confidence: str
    rainfall_mm: float
    effective_rainfall_mm: float
    effective_rain_method: str
    etc_mm: float
    paddy_special_mm: float
    net_irrigation_mm: float
    gross_field_mm: float
    total_area_ha: float
    field_demand_m3: float
    delivery_loss_factor: float
    at_source_demand_m3: float
    non_ag_drinking_m3: float
    non_ag_livestock_m3: float
    non_ag_industrial_m3: float
    total_demand_m3: float
    uncertainty_low_m3: float
    uncertainty_high_m3: float
    ml_refined_m3: float | None = None
    ml_model_version: str | None = None
    ml_explanation: dict[str, Any] | None = None
    demand_method: Literal["FAO-56", "ML", "blended"] = "FAO-56"
    model_version_used: str = "fao56-physics-v1"
    inference_fallback_reason: str | None = None
    crop_breakdown: list[dict[str, Any]]
    calculation_steps: dict[str, Any]


class SimplifiedFarmerDemand(BaseModel):
    village_lgd_code: int
    village_name_en: str
    season: str
    current_week_label: str
    weekly_need_m3: float
    uncertainty_low_m3: float
    uncertainty_high_m3: float
    crops_grown: list[str]
    plain_message: str
    how_calculated: list[str]
    calculation_method: Literal["FAO-56", "ML", "blended"] = "FAO-56"
    model_version: str = "fao56-physics-v1"
    is_demo: bool
    quality_flag: str


class VillageDemandResponse(BaseModel):
    village_lgd_code: int
    village_name_en: str
    village_name_te: str | None = None
    district_lgd_code: int
    mandal_lgd_code: int
    season: str
    year: int
    scenario: str
    period_type: str
    is_farmer_simplified: bool = False
    simplified_farmer: SimplifiedFarmerDemand | None = None
    calculation_method: Literal["FAO-56", "ML", "blended"] = "FAO-56"
    model_version: str = "fao56-physics-v1"
    uncertainty_low_m3: float = 0.0
    uncertainty_high_m3: float = 0.0
    total_field_demand_m3: float = 0.0
    total_at_source_demand_m3: float = 0.0
    total_non_ag_reserve_m3: float = 0.0
    total_demand_m3: float = 0.0
    scenario_totals_m3: dict[str, float] = Field(default_factory=dict)
    periods: list[DemandPeriodItem] = Field(default_factory=list)
    provenance: str = ""
    quality_flag: str = "estimated"
    is_demo: bool = True


class VillageDemandRankItem(BaseModel):
    village_lgd_code: int
    village_name_en: str
    mandal_lgd_code: int
    mandal_name_en: str | None = None
    reach_position: str | None = None
    total_area_ha: float
    field_demand_m3: float
    at_source_demand_m3: float
    non_ag_reserve_m3: float
    total_demand_m3: float
    demand_per_ha_m3: float
    uncertainty_low_m3: float
    uncertainty_high_m3: float
    stress_score: float | None = None
    stress_category: str | None = None
    lon: float | None = None
    lat: float | None = None
    calculation_method: Literal["FAO-56", "ML", "blended"] = "FAO-56"
    model_version: str = "fao56-physics-v1"
    is_demo: bool


class RegionGroupDemandItem(BaseModel):
    group_key: str
    group_label: str
    village_count: int
    total_area_ha: float
    field_demand_m3: float
    at_source_demand_m3: float
    non_ag_reserve_m3: float
    total_demand_m3: float


class RegionDemandSummaryResponse(BaseModel):
    region_lgd_code: int
    season: str
    year: int
    scenario: str
    group_by: str
    total_area_ha: float
    total_field_demand_m3: float
    total_at_source_demand_m3: float
    total_non_ag_reserve_m3: float
    total_demand_m3: float
    villages: list[VillageDemandRankItem]
    groups: list[RegionGroupDemandItem]
    choropleth_geojson: dict[str, Any]
    has_demo_data: bool


class DemandRecomputeRequest(BaseModel):
    season: Literal["kharif", "rabi", "zaid"] = "kharif"
    year: int = Field(default=2025, ge=2000, le=2050)
    district_lgd_code: int | None = None
    effective_rain_method: Literal["usda_scs", "fixed_percentage"] = "usda_scs"


class DemandJobStatusResponse(BaseModel):
    id: str
    job_type: str
    season: str
    district_lgd_code: int | None = None
    status: str
    progress_pct: int
    result_summary: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class IngestionRunItem(BaseModel):
    id: str
    connector_key: str
    status: str
    records_ingested: int
    missing_fields_count: int
    quality_badge: str
    is_demo: bool
    checksum_sha256: str | None = None
    notes: str | None = None
    finished_at: datetime


class DataHealthResponse(BaseModel):
    connectors: list[IngestionRunItem]
    stale_warnings: list[str]
    missing_data_warnings: list[str]
    has_demo_data: bool


class VillageStressResponse(BaseModel):
    village_lgd_code: int
    village_name_en: str
    district_lgd_code: int
    season: str
    year: int
    stress_score: float
    stress_category: str
    rainfall_deficit_component: float
    soil_moisture_component: float
    ndvi_anomaly_component: float
    groundwater_trend_component: float
    formula_text: str
    calculation_mode: str
    freshness_status: str
    source_summary: str
    is_demo: bool
    computed_at: datetime


class RegionStressSummaryResponse(BaseModel):
    region_lgd_code: int
    season: str
    year: int
    formula_text: str
    items: list[VillageStressResponse]
    choropleth_geojson: dict[str, Any]
    stale_count: int
    has_demo_data: bool


class MLModelItem(BaseModel):
    id: str
    model_key: str
    title: str
    version: str
    algorithm: str
    training_mode: str
    is_demo_trained: bool
    is_active: bool
    data_window_start: datetime
    data_window_end: datetime
    feature_names: list[str]
    metrics: dict[str, Any]
    feature_importance: dict[str, float]
    notes: str | None = None
    activated_by: str | None = None
    activated_at: datetime | None = None
    created_at: datetime


class MLModelRegistryResponse(BaseModel):
    items: list[MLModelItem]
    drift_report: dict[str, Any]
    active_demand_model: str | None = None
    active_baseline_note: str = "FAO-56 physics baseline active (no ML override activated)."
    validation_summary: list[dict[str, Any]] = Field(default_factory=list)
