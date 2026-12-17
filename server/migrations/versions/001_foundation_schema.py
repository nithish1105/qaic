"""001 foundation schema: PostGIS spatial types, TimescaleDB hypertables, RBAC, and immutable audit triggers.

Revision ID: 001_foundation
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from app.db.base import Base
import app.models  # noqa: F401

revision = "001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # Create all SQLAlchemy tables cleanly (PostGIS Geometry on Postgres, Text on SQLite)
    Base.metadata.create_all(bind=bind)

    # Seed RBAC role catalog
    op.execute(
        sa.text(
            """
            INSERT INTO roles (id, name, description) VALUES
            ('super_admin', 'Super Administrator', 'Manages users, RBAC roles, region scopes, system settings, and full platform administration.'),
            ('water_admin', 'Water Resources Administrator', 'Manages irrigation infrastructure, reviews farmer requests, runs allocations, and performs mandatory human approval.'),
            ('analyst', 'Hydrology & Quantum Analyst', 'Read-only access to operational data, analytics, and optimizer results; can execute scenario runs without approval authority.'),
            ('auditor', 'Compliance & Transparency Auditor', 'Read-only access to immutable audit logs, allocation approvals, data provenance, and system accountability reports.'),
            ('farmer', 'Farmer Stakeholder', 'Accesses own linked village water data, submits water requests, and views personal notifications.')
            ON CONFLICT (id) DO NOTHING
            """
        )
    )

    if dialect == "postgresql":
        # Spatial GiST indexes on PostGIS Geometry(SRID 4326) columns
        spatial_indexes = [
            ("ix_basins_geom_gist", "basins", "geometry"),
            ("ix_sub_basins_geom_gist", "sub_basins", "geometry"),
            ("ix_districts_geom_gist", "districts", "geometry"),
            ("ix_districts_centroid_gist", "districts", "centroid"),
            ("ix_mandals_geom_gist", "mandals", "geometry"),
            ("ix_mandals_centroid_gist", "mandals", "centroid"),
            ("ix_villages_geom_gist", "villages", "geometry"),
            ("ix_villages_centroid_gist", "villages", "centroid"),
            ("ix_reservoirs_loc_gist", "reservoirs", "location"),
            ("ix_canals_geom_gist", "canals", "geometry"),
            ("ix_canal_nodes_loc_gist", "canal_nodes", "location"),
            ("ix_outlets_loc_gist", "outlets", "location"),
            ("ix_command_areas_geom_gist", "command_areas", "geometry"),
        ]
        for idx_name, table_name, col_name in spatial_indexes:
            op.execute(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} USING GIST ({col_name})")

        # Convert time-series tables to TimescaleDB hypertables if extension is available
        op.execute(
            """
            DO $$
            BEGIN
                CREATE EXTENSION IF NOT EXISTS timescaledb;
                PERFORM create_hypertable('reservoir_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('canal_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('rainfall_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('weather_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('groundwater_observations', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
                PERFORM create_hypertable('sensor_readings', 'observed_at', if_not_exists => TRUE, migrate_data => TRUE);
            EXCEPTION
                WHEN undefined_file OR feature_not_supported OR undefined_function THEN
                    RAISE NOTICE 'TimescaleDB extension unavailable; keeping standard indexed PostgreSQL time-series tables.';
            END $$;
            """
        )

        # Append-only immutability triggers for audit_logs and allocation_approvals
        op.execute(
            """
            CREATE OR REPLACE FUNCTION qwater_prevent_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'Q-WATER AP security policy: % on % is forbidden (append-only immutable ledger).', TG_OP, TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        op.execute(
            """
            CREATE TRIGGER trg_audit_logs_immutable
            BEFORE UPDATE OR DELETE ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION qwater_prevent_mutation();
            """
        )
        op.execute("DROP TRIGGER IF EXISTS trg_allocation_approvals_immutable ON allocation_approvals;")
        op.execute(
            """
            CREATE TRIGGER trg_allocation_approvals_immutable
            BEFORE UPDATE OR DELETE ON allocation_approvals
            FOR EACH ROW EXECUTE FUNCTION qwater_prevent_mutation();
            """
        )
    else:
        # SQLite fallback immutability triggers for local tests
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
            BEFORE UPDATE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'Q-WATER AP security policy: UPDATE on audit_logs is forbidden.');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'Q-WATER AP security policy: DELETE on audit_logs is forbidden.');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_allocation_approvals_no_update
            BEFORE UPDATE ON allocation_approvals
            BEGIN
                SELECT RAISE(ABORT, 'Q-WATER AP security policy: UPDATE on allocation_approvals is forbidden.');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_allocation_approvals_no_delete
            BEFORE DELETE ON allocation_approvals
            BEGIN
                SELECT RAISE(ABORT, 'Q-WATER AP security policy: DELETE on allocation_approvals is forbidden.');
            END;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        op.execute("DROP TRIGGER IF EXISTS trg_allocation_approvals_immutable ON allocation_approvals;")
        op.execute("DROP FUNCTION IF EXISTS qwater_prevent_mutation();")
    Base.metadata.drop_all(bind=bind)
