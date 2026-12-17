"""Water infrastructure, directed physical graph, command areas, and legal constraint models."""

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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, GeoColumn
from app.models.regions import JSONType, _utcnow, _uuid_str


class Reservoir(Base):
    """Dam or barrage storage source with level-area-capacity storage curve and release limits."""

    __tablename__ = "reservoirs"
    __table_args__ = (
        CheckConstraint(
            "source_quality IN ('verified', 'digitized_unverified', 'demo_synthetic')",
            name="reservoir_source_quality",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    basin_id: Mapped[str | None] = mapped_column(ForeignKey("basins.id", ondelete="SET NULL"), nullable=True)
    sub_basin_id: Mapped[str | None] = mapped_column(ForeignKey("sub_basins.id", ondelete="SET NULL"), nullable=True)
    district_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    elevation_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    full_reservoir_level_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    dead_storage_mcm: Mapped[float | None] = mapped_column(Float, nullable=True)
    live_capacity_mcm: Mapped[float | None] = mapped_column(Float, nullable=True)
    dead_storage_m3: Mapped[float | None] = mapped_column(Float, nullable=True)
    live_storage_m3: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_release_rate_m3s: Mapped[float | None] = mapped_column(Float, nullable=True)
    capacity_curve_ref: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    storage_curve: Mapped[list[dict[str, float]] | None] = mapped_column(JSONType, nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Canal(Base):
    """River reach, canal hierarchy, link canal, or pipeline grouping."""

    __tablename__ = "canals"
    __table_args__ = (
        CheckConstraint(
            "hierarchy_type IN ('river_reach', 'main', 'main_canal', 'branch', 'branch_canal', "
            "'distributary', 'minor', 'link_canal', 'pipeline')",
            name="canal_hierarchy",
        ),
        CheckConstraint(
            "lining_status IN ('lined', 'unlined', 'partial', 'partially_lined', 'unknown')",
            name="canal_lining",
        ),
        CheckConstraint(
            "source_quality IN ('verified', 'digitized_unverified', 'demo_synthetic')",
            name="canal_source_quality",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    hierarchy_type: Mapped[str] = mapped_column(String(24), nullable=False)
    parent_canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    reservoir_id: Mapped[str | None] = mapped_column(ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True)
    design_capacity_cumecs: Mapped[float | None] = mapped_column(Float, nullable=True)
    minimum_flow_m3s: Mapped[float | None] = mapped_column(Float, nullable=True)
    length_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    lining_status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("LINESTRING", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CanalNode(Base):
    """Unified directed graph vertex: reservoir, barrage, junction, regulator, outlet, village demand, gauge, or pump."""

    __tablename__ = "canal_nodes"
    __table_args__ = (
        CheckConstraint(
            "node_type IN ('reservoir', 'barrage', 'canal_junction', 'regulator', 'outlet', "
            "'village_demand_point', 'river_gauge', 'transfer_pump_station', "
            "'headworks', 'bifurcation', 'escape', 'tail')",
            name="node_type",
        ),
        CheckConstraint(
            "reach_position IS NULL OR reach_position IN ('head', 'middle', 'tail')",
            name="node_reach_pos",
        ),
        CheckConstraint(
            "source_quality IN ('verified', 'digitized_unverified', 'demo_synthetic')",
            name="node_source_quality",
        ),
        Index("ix_canal_nodes_village", "village_lgd_code"),
        Index("ix_canal_nodes_district", "district_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="CASCADE"), nullable=True, index=True)
    node_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name_te: Mapped[str | None] = mapped_column(String(160), nullable=True)
    node_type: Mapped[str] = mapped_column(String(32), nullable=False)
    elevation_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    chainage_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_release_m3s: Mapped[float | None] = mapped_column(Float, nullable=True)
    reach_position: Mapped[str | None] = mapped_column(String(16), nullable=True)
    documented_cycle_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reservoir_id: Mapped[str | None] = mapped_column(ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True)
    outlet_id: Mapped[str | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True)
    village_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True)
    basin_id: Mapped[str | None] = mapped_column(ForeignKey("basins.id", ondelete="SET NULL"), nullable=True)
    district_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("districts.lgd_code", ondelete="SET NULL"), nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CanalEdge(Base):
    """Directed flow edge connecting any two hydraulic network vertices (canal, river, link, pipeline)."""

    __tablename__ = "canal_edges"
    __table_args__ = (
        CheckConstraint("from_node_id <> to_node_id", name="canal_edge_no_self_loop"),
        CheckConstraint(
            "loss_coefficient IS NULL OR (loss_coefficient >= 0.0 AND loss_coefficient <= 1.0)",
            name="canal_edge_loss_range",
        ),
        CheckConstraint(
            "edge_type IN ('river_reach', 'main_canal', 'branch_canal', 'distributary', "
            "'minor', 'link_canal', 'pipeline', 'outlet_supply')",
            name="edge_type",
        ),
        CheckConstraint(
            "lining_status IN ('lined', 'unlined', 'partially_lined', 'partial', 'unknown')",
            name="edge_lining",
        ),
        CheckConstraint(
            "source_quality IN ('verified', 'digitized_unverified', 'demo_synthetic')",
            name="edge_source_quality",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    edge_code: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    name_en: Mapped[str | None] = mapped_column(String(160), nullable=True)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="CASCADE"), nullable=True, index=True)
    from_node_id: Mapped[str] = mapped_column(ForeignKey("canal_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    to_node_id: Mapped[str] = mapped_column(ForeignKey("canal_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    edge_type: Mapped[str] = mapped_column(String(24), default="distributary", nullable=False)
    capacity_cumecs: Mapped[float | None] = mapped_column(Float, nullable=True)
    minimum_flow_m3s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    length_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    lining_status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    loss_coefficient: Mapped[float | None] = mapped_column(Float, nullable=True)
    loss_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    loss_confidence: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    travel_time_hours: Mapped[float | None] = mapped_column(Float, default=1.0, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    seasonal_availability: Mapped[str] = mapped_column(String(32), default="perennial", nullable=False)
    documented_cycle: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("LINESTRING", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Outlet(Base):
    """Sluice or offtake outlet supplying command areas and villages."""

    __tablename__ = "outlets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    outlet_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(160), nullable=True)
    canal_id: Mapped[str] = mapped_column(ForeignKey("canals.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id: Mapped[str | None] = mapped_column(ForeignKey("canal_nodes.id", ondelete="SET NULL"), nullable=True)
    design_discharge_cumecs: Mapped[float | None] = mapped_column(Float, nullable=True)
    command_area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("POINT", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CommandArea(Base):
    """Irrigated command polygon with ayacut (hectares) linked to canal and outlet."""

    __tablename__ = "command_areas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    outlet_id: Mapped[str | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    district_lgd_code: Mapped[int | None] = mapped_column(ForeignKey("districts.lgd_code", ondelete="SET NULL"), nullable=True)
    ayacut_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_command_area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    culturable_command_area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict[str, Any] | None] = mapped_column(GeoColumn("MULTIPOLYGON", 4326), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class VillageSourceLink(Base):
    """Many-to-many attribution of villages to canal outlets / reservoirs with reach classification."""

    __tablename__ = "village_source_links"
    __table_args__ = (
        CheckConstraint("share_fraction >= 0.0 AND share_fraction <= 1.0", name="source_share_fraction"),
        CheckConstraint("reach_position IS NULL OR reach_position IN ('head', 'middle', 'tail')", name="vsl_reach_pos"),
        Index("ix_vsl_village", "village_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    village_lgd_code: Mapped[int] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="CASCADE"),
        nullable=False,
    )
    outlet_id: Mapped[str | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True)
    canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    reservoir_id: Mapped[str | None] = mapped_column(ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True)
    priority_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    share_fraction: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    reach_position: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class TransferLink(Base):
    """Inter-basin or inter-reservoir link canal / lift transfer (e.g., Godavari-Krishna link)."""

    __tablename__ = "transfer_links"
    __table_args__ = (
        CheckConstraint("loss_fraction >= 0.0 AND loss_fraction <= 1.0", name="transfer_loss_range"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    from_reservoir_id: Mapped[str] = mapped_column(
        ForeignKey("reservoirs.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_reservoir_id: Mapped[str | None] = mapped_column(ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True)
    to_canal_id: Mapped[str | None] = mapped_column(ForeignKey("canals.id", ondelete="SET NULL"), nullable=True)
    from_node_id: Mapped[str | None] = mapped_column(ForeignKey("canal_nodes.id", ondelete="SET NULL"), nullable=True)
    to_node_id: Mapped[str | None] = mapped_column(ForeignKey("canal_nodes.id", ondelete="SET NULL"), nullable=True)
    max_transfer_mcm_day: Mapped[float] = mapped_column(Float, nullable=False)
    max_transfer_m3s: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_cost_kwh_mcm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    loss_fraction: Mapped[float] = mapped_column(Float, default=0.05, nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class LegalConstraint(Base):
    """Tribunal awards, interstate agreements, environmental flow, and drinking-water reserve constraints."""

    __tablename__ = "legal_constraints"
    __table_args__ = (
        CheckConstraint(
            "constraint_type IN ('tribunal_award', 'agreement', 'environmental_flow', 'drinking_water_reserve')",
            name="valid_legal_constraint_type",
        ),
        CheckConstraint(
            "applies_to_type IN ('node', 'edge', 'basin', 'transfer_link', 'reservoir')",
            name="valid_constraint_target_type",
        ),
        CheckConstraint(
            "source_quality IN ('verified', 'digitized_unverified', 'demo_synthetic')",
            name="constraint_source_quality",
        ),
        Index("ix_legal_constraints_target", "applies_to_type", "applies_to_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    constraint_type: Mapped[str] = mapped_column(String(32), nullable=False)
    applies_to_type: Mapped[str] = mapped_column(String(24), nullable=False)
    applies_to_id: Mapped[str] = mapped_column(String(64), nullable=False)
    limit_value_si: Mapped[float] = mapped_column(Float, nullable=False)
    original_limit_value: Mapped[float] = mapped_column(Float, nullable=False)
    original_unit: Mapped[str] = mapped_column(String(24), default="m3/s", nullable=False)
    period: Mapped[str] = mapped_column(String(32), default="annual", nullable=False)
    source_document: Mapped[str] = mapped_column(String(255), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    source_quality: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
