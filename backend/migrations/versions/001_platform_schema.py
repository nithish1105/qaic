"""Create normalized PostGIS water allocation schema."""
from pathlib import Path
from alembic import op

revision = "001_platform_schema"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    sql = Path(__file__).resolve().parents[1].joinpath("001_initial.sql").read_text()
    for statement in sql.split(";"):
        if statement.strip():
            op.execute(statement)

def downgrade():
    op.execute("""
    DROP TABLE IF EXISTS notifications, audit_logs, administrative_decisions, ocr_extractions,
    uploaded_documents, reallocation_requests, classical_benchmark_results, qaoa_results,
    qubo_models, optimization_runs, water_allocations, water_demands, water_availability,
    sensor_observations, sensor_devices, groundwater_observations, soil_observations,
    weather_observations, cultivated_areas, crop_calendars, crop_types, network_edges,
    canals, rivers, reservoirs, water_sources, villages, mandals, districts, roles CASCADE;
    DROP INDEX IF EXISTS ix_villages_geom;
    """)
