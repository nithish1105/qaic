"""009 Performance composite indexes & operational reliability support.

Revision ID: 009_performance_and_ops
Revises: 008_iot_groundwater_assistant
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import inspect

revision = "009_performance_and_ops"
down_revision = "008_iot_groundwater_assistant"
branch_labels = None
depends_on = None

INDEX_SPECS: list[tuple[str, str, list[str]]] = [
    ("ix_vdp_village_season_scen_type_idx", "village_demand_periods", ["village_lgd_code", "season", "year", "period_type", "scenario", "period_index"]),
    ("ix_vsi_season_year_dist", "village_stress_indices", ["district_lgd_code", "season", "year"]),
    ("ix_water_req_status_created", "water_requests", ["status", "created_at"]),
    ("ix_sensor_readings_dev_metric_time", "sensor_readings", ["device_id", "metric_type", "observed_at"]),
    ("ix_sensor_readings_quality_review", "sensor_readings", ["quality", "review_status"]),
    ("ix_gw_obs_station_time", "groundwater_observations", ["station_code", "observed_at"]),
    ("ix_audit_logs_action_time", "audit_logs", ["action", "event_time"]),
    ("ix_notif_user_created", "notifications", ["recipient_user_id", "created_at"]),
    ("ix_alloc_runs_status_created", "allocation_runs", ["status", "created_at"]),
    ("ix_villages_dist_name", "villages", ["district_lgd_code", "name_en"]),
]


def _existing_indexes(table_name: str) -> set[str]:
    bind = op.get_bind()
    insp = inspect(bind)
    if table_name not in set(insp.get_table_names()):
        return set()
    return {idx["name"] for idx in insp.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for idx_name, table_name, cols in INDEX_SPECS:
        if table_name not in tables:
            continue
        if idx_name not in _existing_indexes(table_name):
            op.create_index(idx_name, table_name, cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for idx_name, table_name, _cols in reversed(INDEX_SPECS):
        if table_name not in tables:
            continue
        if idx_name in _existing_indexes(table_name):
            op.drop_index(idx_name, table_name=table_name)
