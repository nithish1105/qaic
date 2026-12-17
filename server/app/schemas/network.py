"""Pydantic v2 schemas for the physical water network, paths, validation, and constraints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class StorageCurvePoint(BaseModel):
    level_m: float
    area_ha: float
    volume_mcm: float


class ReservoirDetailItem(BaseModel):
    id: str
    code: str
    name_en: str
    name_te: str | None = None
    basin_id: str | None = None
    district_lgd_code: int | None = None
    elevation_m: float | None = None
    full_reservoir_level_m: float | None = None
    dead_storage_mcm: float | None = None
    live_capacity_mcm: float | None = None
    dead_storage_m3: float | None = None
    live_storage_m3: float | None = None
    max_release_rate_m3s: float | None = None
    storage_curve: list[StorageCurvePoint] | None = None
    location: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class CanalDetailItem(BaseModel):
    id: str
    code: str
    name_en: str
    name_te: str | None = None
    hierarchy_type: str
    parent_canal_id: str | None = None
    reservoir_id: str | None = None
    design_capacity_cumecs: float | None = None
    minimum_flow_m3s: float | None = None
    length_km: float | None = None
    lining_status: str
    geometry: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class NetworkNodeItem(BaseModel):
    id: str
    node_code: str
    name_en: str | None = None
    name_te: str | None = None
    node_type: str
    canal_id: str | None = None
    elevation_m: float | None = None
    chainage_km: float = 0.0
    max_release_m3s: float | None = None
    reach_position: str | None = None
    reservoir_id: str | None = None
    outlet_id: str | None = None
    village_lgd_code: int | None = None
    basin_id: str | None = None
    district_lgd_code: int | None = None
    location: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class NetworkNodeCreate(BaseModel):
    node_code: str = Field(min_length=2, max_length=64)
    name_en: str | None = Field(default=None, max_length=160)
    name_te: str | None = Field(default=None, max_length=160)
    node_type: Literal[
        "reservoir",
        "barrage",
        "canal_junction",
        "regulator",
        "outlet",
        "village_demand_point",
        "river_gauge",
        "transfer_pump_station",
        "headworks",
        "bifurcation",
        "escape",
        "tail",
    ]
    canal_id: str | None = None
    elevation_m: float | None = None
    max_release_m3s: float | None = Field(default=None, ge=0.0)
    reach_position: Literal["head", "middle", "tail"] | None = None
    village_lgd_code: int | None = None
    district_lgd_code: int | None = None
    longitude: float | None = Field(default=None, ge=76.0, le=86.0)
    latitude: float | None = Field(default=None, ge=12.0, le=20.0)
    source_quality: Literal["verified", "digitized_unverified", "demo_synthetic"] = "verified"
    is_demo: bool = False


class NetworkNodeUpdate(BaseModel):
    name_en: str | None = Field(default=None, max_length=160)
    elevation_m: float | None = None
    max_release_m3s: float | None = Field(default=None, ge=0.0)
    reach_position: Literal["head", "middle", "tail"] | None = None
    documented_cycle_allowed: bool | None = None
    source_quality: Literal["verified", "digitized_unverified", "demo_synthetic"] | None = None


class NetworkEdgeItem(BaseModel):
    id: str
    edge_code: str | None = None
    name_en: str | None = None
    canal_id: str | None = None
    from_node_id: str
    to_node_id: str
    edge_type: str
    capacity_cumecs: float | None = None
    capacity_cusecs: float | None = None
    minimum_flow_m3s: float = 0.0
    length_km: float | None = None
    lining_status: str = "unknown"
    loss_coefficient: float | None = None
    loss_source: str | None = None
    loss_confidence: str = "unknown"
    travel_time_hours: float | None = None
    is_active: bool = True
    seasonal_availability: str = "perennial"
    documented_cycle: bool = False
    geometry: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class NetworkEdgeCreate(BaseModel):
    edge_code: str = Field(min_length=2, max_length=64)
    name_en: str | None = Field(default=None, max_length=160)
    canal_id: str | None = None
    from_node_id: str
    to_node_id: str
    edge_type: Literal[
        "river_reach",
        "main_canal",
        "branch_canal",
        "distributary",
        "minor",
        "link_canal",
        "pipeline",
        "outlet_supply",
    ] = "distributary"
    capacity_cumecs: float | None = Field(default=None, gt=0.0)
    minimum_flow_m3s: float = Field(default=0.0, ge=0.0)
    length_km: float | None = Field(default=None, ge=0.0)
    lining_status: Literal["lined", "unlined", "partially_lined", "partial", "unknown"] = "unknown"
    loss_coefficient: float | None = Field(default=0.05, ge=0.0, le=1.0)
    loss_source: str | None = Field(default=None, max_length=160)
    loss_confidence: str = "assumed"
    travel_time_hours: float | None = Field(default=1.0, ge=0.0)
    is_active: bool = True
    documented_cycle: bool = False
    source_quality: Literal["verified", "digitized_unverified", "demo_synthetic"] = "verified"
    is_demo: bool = False


class NetworkEdgeUpdate(BaseModel):
    capacity_cumecs: float | None = Field(default=None, gt=0.0)
    minimum_flow_m3s: float | None = Field(default=None, ge=0.0)
    loss_coefficient: float | None = Field(default=None, ge=0.0, le=1.0)
    loss_source: str | None = Field(default=None, max_length=160)
    lining_status: Literal["lined", "unlined", "partially_lined", "partial", "unknown"] | None = None
    travel_time_hours: float | None = Field(default=None, ge=0.0)
    is_active: bool | None = None
    documented_cycle: bool | None = None


class OutletDetailItem(BaseModel):
    id: str
    outlet_code: str
    name_en: str | None = None
    canal_id: str
    node_id: str | None = None
    design_discharge_cumecs: float | None = None
    command_area_ha: float | None = None
    location: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class CommandAreaItem(BaseModel):
    id: str
    code: str
    name_en: str
    outlet_id: str | None = None
    canal_id: str | None = None
    district_lgd_code: int | None = None
    ayacut_ha: float | None = None
    gross_command_area_ha: float | None = None
    culturable_command_area_ha: float | None = None
    geometry: dict[str, Any] | None = None
    source_quality: str = "verified"
    is_demo: bool = False


class TransferLinkItem(BaseModel):
    id: str
    code: str
    name_en: str
    from_reservoir_id: str
    to_reservoir_id: str | None = None
    to_canal_id: str | None = None
    from_node_id: str | None = None
    to_node_id: str | None = None
    max_transfer_mcm_day: float
    max_transfer_m3s: float | None = None
    energy_cost_kwh_mcm: float
    loss_fraction: float
    source_quality: str = "verified"
    is_demo: bool = False


class LegalConstraintItem(BaseModel):
    id: str
    code: str
    title: str
    constraint_type: str
    applies_to_type: str
    applies_to_id: str
    limit_value_si: float
    original_limit_value: float
    original_unit: str
    period: str
    source_document: str
    notes: str | None = None
    source_quality: str = "verified"
    is_demo: bool = False
    updated_at: datetime


class LegalConstraintCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=3, max_length=200)
    constraint_type: Literal["tribunal_award", "agreement", "environmental_flow", "drinking_water_reserve"]
    applies_to_type: Literal["node", "edge", "basin", "transfer_link", "reservoir"]
    applies_to_id: str
    limit_value: float = Field(gt=0.0)
    unit: Literal["m3", "mcm", "tmc", "acre_feet", "m3/s", "cusecs", "hectares", "pct"] = "m3/s"
    period: str = "annual"
    source_document: str = Field(min_length=3, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)
    source_quality: Literal["verified", "digitized_unverified", "demo_synthetic"] = "verified"
    is_demo: bool = False


class LegalConstraintUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    limit_value: float | None = Field(default=None, gt=0.0)
    unit: Literal["m3", "mcm", "tmc", "acre_feet", "m3/s", "cusecs", "hectares", "pct"] | None = None
    period: str | None = None
    source_document: str | None = Field(default=None, min_length=3, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


class NetworkGraphResponse(BaseModel):
    nodes: list[NetworkNodeItem]
    edges: list[NetworkEdgeItem]
    reservoirs: list[ReservoirDetailItem]
    canals: list[CanalDetailItem]
    outlets: list[OutletDetailItem]
    command_areas: list[CommandAreaItem]
    transfer_links: list[TransferLinkItem]
    constraints: list[LegalConstraintItem]
    geojson: dict[str, Any]
    has_demo_data: bool
    has_unverified_data: bool


class PathStepResponse(BaseModel):
    edge_id: str
    edge_code: str | None = None
    from_node_id: str
    from_node_code: str
    to_node_id: str
    to_node_code: str
    edge_type: str
    capacity_m3s: float
    loss_coefficient: float
    travel_time_hours: float
    length_km: float


class PathOptionResponse(BaseModel):
    from_node_id: str
    to_node_id: str
    node_ids: list[str]
    node_codes: list[str]
    edge_ids: list[str]
    steps: list[PathStepResponse]
    cumulative_loss: float
    delivery_fraction: float
    bottleneck_capacity_m3s: float
    bottleneck_capacity_cusecs: float
    total_travel_time_hours: float
    total_length_km: float


class NetworkPathsResponse(BaseModel):
    from_node: str
    to_node: str
    paths: list[PathOptionResponse]


class ValidationIssueResponse(BaseModel):
    severity: str
    code: str
    message: str
    entity_type: str
    entity_id: str
    entity_code: str | None = None
    lon: float | None = None
    lat: float | None = None


class ValidationReportResponse(BaseModel):
    is_valid: bool
    summary: dict[str, int]
    errors: list[ValidationIssueResponse]
    warnings: list[ValidationIssueResponse]
    unserved_villages: list[int]
    demo_entity_count: int
    unverified_entity_count: int


class ReachClassificationItem(BaseModel):
    village_lgd_code: int
    village_name_en: str
    node_id: str
    canal_id: str | None = None
    canal_code: str | None = None
    canal_name: str | None = None
    source_code: str | None = None
    reach_position: str
    distance_from_source_km: float
    cumulative_loss: float


class HeadTailResponse(BaseModel):
    items: list[ReachClassificationItem]
    counts_by_reach: dict[str, int]


class VillageSourceSummaryItem(BaseModel):
    source_name: str
    source_code: str
    canal_name: str
    canal_code: str
    outlet_code: str | None = None
    reach_position: str
    cumulative_loss: float
    bottleneck_capacity_m3s: float
    node_ids_along_path: list[str]
    edge_ids_along_path: list[str]
    is_demo: bool
    source_quality: str


class VillageSourceSummaryResponse(BaseModel):
    village_lgd_code: int
    village_name_en: str
    village_node_id: str | None = None
    summary_text: str
    sources: list[VillageSourceSummaryItem]
    has_demo_data: bool
