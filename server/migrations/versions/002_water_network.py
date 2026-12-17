"""002 water network extension: rich physical graph nodes/edges, storage curves, legal constraints.

Revision ID: 002_water_network
Revises: 001_foundation
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.db.base import GeoColumn
from app.models.regions import JSONType

revision = "002_water_network"
down_revision = "001_foundation"
branch_labels = None
depends_on = None


def _col_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    return {c["name"] for c in inspect(bind).get_columns(table_name)}


def _add_column_if_missing(table_name: str, column: sa.Column[object]) -> None:
    if column.name not in _col_names(table_name):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    dialect = bind.dialect.name

    # Reservoirs extensions
    _add_column_if_missing("reservoirs", sa.Column("elevation_m", sa.Float(), nullable=True))
    _add_column_if_missing("reservoirs", sa.Column("dead_storage_m3", sa.Float(), nullable=True))
    _add_column_if_missing("reservoirs", sa.Column("live_storage_m3", sa.Float(), nullable=True))
    _add_column_if_missing("reservoirs", sa.Column("max_release_rate_m3s", sa.Float(), nullable=True))
    _add_column_if_missing("reservoirs", sa.Column("storage_curve", JSONType, nullable=True))
    _add_column_if_missing(
        "reservoirs",
        sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False),
    )

    # Canals extensions
    _add_column_if_missing("canals", sa.Column("minimum_flow_m3s", sa.Float(), nullable=True))
    _add_column_if_missing(
        "canals",
        sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False),
    )

    # CanalNode extensions (supports full directed graph vertices)
    _add_column_if_missing("canal_nodes", sa.Column("name_en", sa.String(160), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("name_te", sa.String(160), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("elevation_m", sa.Float(), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("max_release_m3s", sa.Float(), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("reach_position", sa.String(16), nullable=True))
    _add_column_if_missing(
        "canal_nodes",
        sa.Column("documented_cycle_allowed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    _add_column_if_missing("canal_nodes", sa.Column("reservoir_id", sa.String(36), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("outlet_id", sa.String(36), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("village_lgd_code", sa.Integer(), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("basin_id", sa.String(36), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("district_lgd_code", sa.Integer(), nullable=True))
    _add_column_if_missing("canal_nodes", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing(
        "canal_nodes",
        sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False),
    )
    _add_column_if_missing(
        "canal_nodes",
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    with op.batch_alter_table("canal_nodes") as batch_op:
        batch_op.alter_column("canal_id", existing_type=sa.String(36), nullable=True)

    # CanalEdge extensions
    _add_column_if_missing("canal_edges", sa.Column("edge_code", sa.String(64), nullable=True))
    _add_column_if_missing("canal_edges", sa.Column("name_en", sa.String(160), nullable=True))
    _add_column_if_missing(
        "canal_edges",
        sa.Column("edge_type", sa.String(24), server_default="distributary", nullable=False),
    )
    _add_column_if_missing(
        "canal_edges",
        sa.Column("minimum_flow_m3s", sa.Float(), server_default="0.0", nullable=False),
    )
    _add_column_if_missing("canal_edges", sa.Column("length_km", sa.Float(), nullable=True))
    _add_column_if_missing(
        "canal_edges",
        sa.Column("lining_status", sa.String(24), server_default="unknown", nullable=False),
    )
    _add_column_if_missing("canal_edges", sa.Column("loss_source", sa.String(160), nullable=True))
    _add_column_if_missing(
        "canal_edges",
        sa.Column("loss_confidence", sa.String(24), server_default="unknown", nullable=False),
    )
    _add_column_if_missing(
        "canal_edges",
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    _add_column_if_missing(
        "canal_edges",
        sa.Column("seasonal_availability", sa.String(32), server_default="perennial", nullable=False),
    )
    _add_column_if_missing(
        "canal_edges",
        sa.Column("documented_cycle", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    _add_column_if_missing("canal_edges", sa.Column("geometry", GeoColumn("LINESTRING", 4326), nullable=True))
    _add_column_if_missing("canal_edges", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing(
        "canal_edges",
        sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False),
    )
    _add_column_if_missing(
        "canal_edges",
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    with op.batch_alter_table("canal_edges") as batch_op:
        batch_op.alter_column("canal_id", existing_type=sa.String(36), nullable=True)
        batch_op.alter_column("capacity_cumecs", existing_type=sa.Float(), nullable=True)
        batch_op.alter_column("loss_coefficient", existing_type=sa.Float(), nullable=True)
        batch_op.alter_column("travel_time_hours", existing_type=sa.Float(), nullable=True)

    # Outlets, CommandAreas, VillageSourceLinks, TransferLinks extensions
    _add_column_if_missing("outlets", sa.Column("name_en", sa.String(160), nullable=True))
    _add_column_if_missing("outlets", sa.Column("command_area_ha", sa.Float(), nullable=True))
    _add_column_if_missing("outlets", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing("outlets", sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False))
    _add_column_if_missing("outlets", sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False))

    _add_column_if_missing("command_areas", sa.Column("district_lgd_code", sa.Integer(), nullable=True))
    _add_column_if_missing("command_areas", sa.Column("ayacut_ha", sa.Float(), nullable=True))
    _add_column_if_missing("command_areas", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing("command_areas", sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False))
    _add_column_if_missing("command_areas", sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False))

    _add_column_if_missing("village_source_links", sa.Column("reach_position", sa.String(16), nullable=True))
    _add_column_if_missing("village_source_links", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing("village_source_links", sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False))
    _add_column_if_missing("village_source_links", sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False))

    _add_column_if_missing("transfer_links", sa.Column("from_node_id", sa.String(36), nullable=True))
    _add_column_if_missing("transfer_links", sa.Column("to_node_id", sa.String(36), nullable=True))
    _add_column_if_missing("transfer_links", sa.Column("max_transfer_m3s", sa.Float(), nullable=True))
    _add_column_if_missing("transfer_links", sa.Column("source_id", sa.String(36), nullable=True))
    _add_column_if_missing("transfer_links", sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False))
    _add_column_if_missing("transfer_links", sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False))

    # LegalConstraint table (create if not created cleanly during fresh init)
    if not inspector.has_table("legal_constraints"):
        op.create_table(
            "legal_constraints",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("code", sa.String(64), nullable=False, unique=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("constraint_type", sa.String(32), nullable=False),
            sa.Column("applies_to_type", sa.String(24), nullable=False),
            sa.Column("applies_to_id", sa.String(64), nullable=False),
            sa.Column("limit_value_si", sa.Float(), nullable=False),
            sa.Column("original_limit_value", sa.Float(), nullable=False),
            sa.Column("original_unit", sa.String(24), server_default="m3/s", nullable=False),
            sa.Column("period", sa.String(32), server_default="annual", nullable=False),
            sa.Column("source_document", sa.String(255), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("source_id", sa.String(36), nullable=True),
            sa.Column("source_quality", sa.String(32), server_default="verified", nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if dialect == "postgresql":
        op.execute("CREATE INDEX IF NOT EXISTS ix_canal_edges_geom_gist ON canal_edges USING GIST (geometry)")
        op.execute(
            """
            DO $$
            BEGIN
                ALTER TABLE canals DROP CONSTRAINT IF EXISTS ck_canals_canal_hierarchy;
                ALTER TABLE canals ADD CONSTRAINT ck_canals_canal_hierarchy CHECK (
                    hierarchy_type IN ('river_reach', 'main', 'main_canal', 'branch', 'branch_canal', 'distributary', 'minor', 'link_canal', 'pipeline')
                );
                ALTER TABLE canals DROP CONSTRAINT IF EXISTS ck_canals_canal_lining;
                ALTER TABLE canals ADD CONSTRAINT ck_canals_canal_lining CHECK (
                    lining_status IN ('lined', 'unlined', 'partial', 'partially_lined', 'unknown')
                );
                ALTER TABLE canal_nodes DROP CONSTRAINT IF EXISTS ck_canal_nodes_node_type;
                ALTER TABLE canal_nodes ADD CONSTRAINT ck_canal_nodes_node_type CHECK (
                    node_type IN ('reservoir', 'barrage', 'canal_junction', 'regulator', 'outlet', 'village_demand_point', 'river_gauge', 'transfer_pump_station', 'headworks', 'bifurcation', 'escape', 'tail')
                );
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )


def downgrade() -> None:
    pass
