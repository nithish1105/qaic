"""008 IoT sensor registry, quality layer, groundwater parameters, rollups & assistant telemetry.

Revision ID: 008_iot_groundwater_assistant
Revises: 007_transfer_scenarios
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.db.base import GeoColumn
from app.models.regions import JSONType

revision = "008_iot_groundwater_assistant"
down_revision = "007_transfer_scenarios"
branch_labels = None
depends_on = None


def _table_names() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _col_names(table_name: str) -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    tables = _table_names()

    if "device_types" not in tables:
        op.create_table(
            "device_types",
            sa.Column("code", sa.String(48), primary_key=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("category", sa.String(48), nullable=False),
            sa.Column("supported_metrics_json", JSONType, nullable=False),
            sa.Column("physical_bounds_json", JSONType, nullable=False),
            sa.Column("expected_cadence_seconds", sa.Integer(), server_default="3600", nullable=False),
            sa.Column("firmware_min_version", sa.String(32), server_default="1.0.0", nullable=False),
            sa.Column("description", sa.Text(), server_default="", nullable=False),
        )

    if "devices" not in tables:
        op.create_table(
            "devices",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("device_code", sa.String(64), unique=True, nullable=False),
            sa.Column("device_type_code", sa.String(48), sa.ForeignKey("device_types.code", ondelete="RESTRICT"), nullable=False),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("hardware_class_note", sa.String(160), server_default="Generic Standards-Compliant RTU", nullable=False),
            sa.Column("firmware_version", sa.String(32), server_default="1.0.0", nullable=False),
            sa.Column("schema_version", sa.String(16), server_default="1.0", nullable=False),
            sa.Column("status", sa.String(24), server_default="provisioned", nullable=False),
            sa.Column("claim_code_hash", sa.String(128), nullable=True),
            sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("auth_token_hash", sa.String(128), nullable=True),
            sa.Column("cert_fingerprint_sha256", sa.String(128), nullable=True),
            sa.Column("allowed_topics_json", JSONType, nullable=False),
            sa.Column("last_sequence_no", sa.Integer(), server_default="0", nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("battery_pct", sa.Float(), nullable=True),
            sa.Column("signal_dbm", sa.Float(), nullable=True),
            sa.Column("uptime_pct", sa.Float(), server_default="100.0", nullable=False),
            sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_iot_devices_status", "devices", ["status"])
        op.create_index("ix_iot_devices_type", "devices", ["device_type_code"])

    if "device_installations" not in tables:
        op.create_table(
            "device_installations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("device_id", sa.String(36), sa.ForeignKey("devices.id", ondelete="CASCADE"), unique=True, nullable=False),
            sa.Column("station_code", sa.String(64), nullable=False),
            sa.Column("site_name", sa.String(160), nullable=False),
            sa.Column("district_lgd_code", sa.Integer(), sa.ForeignKey("districts.lgd_code", ondelete="RESTRICT"), nullable=False),
            sa.Column("mandal_lgd_code", sa.Integer(), sa.ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True),
            sa.Column("village_lgd_code", sa.Integer(), sa.ForeignKey("villages.lgd_code", ondelete="SET NULL"), nullable=True),
            sa.Column("canal_id", sa.String(36), sa.ForeignKey("canals.id", ondelete="SET NULL"), nullable=True),
            sa.Column("reservoir_id", sa.String(36), sa.ForeignKey("reservoirs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("command_area_id", sa.String(36), sa.ForeignKey("command_areas.id", ondelete="SET NULL"), nullable=True),
            sa.Column("latitude", sa.Float(), nullable=False),
            sa.Column("longitude", sa.Float(), nullable=False),
            sa.Column("location", GeoColumn("POINT", 4326), nullable=True),
            sa.Column("elevation_masl", sa.Float(), server_default="20.0", nullable=False),
            sa.Column("measuring_point_height_m", sa.Float(), server_default="0.5", nullable=False),
            sa.Column("sensor_depth_m", sa.Float(), nullable=True),
            sa.Column("aquifer_type", sa.String(64), nullable=True),
            sa.Column("installed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        )
        op.create_index("ix_dev_inst_district", "device_installations", ["district_lgd_code"])
        op.create_index("ix_dev_inst_village", "device_installations", ["village_lgd_code"])
        op.create_index("ix_dev_inst_station", "device_installations", ["station_code"])
        if dialect == "postgresql":
            op.execute("CREATE INDEX IF NOT EXISTS ix_dev_inst_loc_gist ON device_installations USING GIST (location)")

    if "device_calibrations" not in tables:
        op.create_table(
            "device_calibrations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("device_id", sa.String(36), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("metric_type", sa.String(64), nullable=False),
            sa.Column("slope", sa.Float(), server_default="1.0", nullable=False),
            sa.Column("offset", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("curve_json", JSONType, nullable=True),
            sa.Column("source_reference", sa.String(200), server_default="Field Dipper / Bench Check", nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("calibrated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("calibrated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        )
        op.create_index("ix_dev_cal_dev_time", "device_calibrations", ["device_id", "calibrated_at"])

    if "device_maintenance_logs" not in tables:
        op.create_table(
            "device_maintenance_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("device_id", sa.String(36), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("action_type", sa.String(48), nullable=False),
            sa.Column("summary", sa.String(240), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("performed_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_dev_maint_dev_time", "device_maintenance_logs", ["device_id", "logged_at"])

    if "sensor_dead_letters" not in tables:
        op.create_table(
            "sensor_dead_letters",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("device_code", sa.String(64), nullable=True),
            sa.Column("topic", sa.String(200), nullable=True),
            sa.Column("error_code", sa.String(64), nullable=False),
            sa.Column("error_detail", sa.Text(), nullable=False),
            sa.Column("raw_payload_json", JSONType, nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_sensor_dlq_time", "sensor_dead_letters", ["received_at"])

    if "sensor_rollups_hourly" not in tables:
        op.create_table(
            "sensor_rollups_hourly",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("sensor_id", sa.String(80), nullable=False),
            sa.Column("metric_type", sa.String(64), nullable=False),
            sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("sample_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("good_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("suspect_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("mean_value", sa.Float(), nullable=False),
            sa.Column("min_value", sa.Float(), nullable=False),
            sa.Column("max_value", sa.Float(), nullable=False),
            sa.UniqueConstraint("sensor_id", "metric_type", "bucket_start", name="uq_sensor_rollup_hr"),
        )
        op.create_index("ix_sensor_rollup_hr_lookup", "sensor_rollups_hourly", ["sensor_id", "metric_type", "bucket_start"])

    if "sensor_rollups_daily" not in tables:
        op.create_table(
            "sensor_rollups_daily",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("sensor_id", sa.String(80), nullable=False),
            sa.Column("metric_type", sa.String(64), nullable=False),
            sa.Column("bucket_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("sample_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("good_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("suspect_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("mean_value", sa.Float(), nullable=False),
            sa.Column("min_value", sa.Float(), nullable=False),
            sa.Column("max_value", sa.Float(), nullable=False),
            sa.UniqueConstraint("sensor_id", "metric_type", "bucket_date", name="uq_sensor_rollup_day"),
        )
        op.create_index("ix_sensor_rollup_day_lookup", "sensor_rollups_daily", ["sensor_id", "metric_type", "bucket_date"])

    if "aquifer_parameters" not in tables:
        op.create_table(
            "aquifer_parameters",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("district_lgd_code", sa.Integer(), sa.ForeignKey("districts.lgd_code", ondelete="CASCADE"), nullable=False),
            sa.Column("mandal_lgd_code", sa.Integer(), sa.ForeignKey("mandals.lgd_code", ondelete="SET NULL"), nullable=True),
            sa.Column("command_area_id", sa.String(36), sa.ForeignKey("command_areas.id", ondelete="SET NULL"), nullable=True),
            sa.Column("aquifer_unit", sa.String(120), server_default="Alluvial & Semi-Confined Delta", nullable=False),
            sa.Column("specific_yield", sa.Float(), nullable=True),
            sa.Column("specific_yield_uncertainty", sa.Float(), server_default="0.03", nullable=False),
            sa.Column("specific_yield_confidence", sa.String(24), server_default="medium", nullable=False),
            sa.Column("aquifer_area_ha", sa.Float(), nullable=True),
            sa.Column("area_uncertainty_pct", sa.Float(), server_default="10.0", nullable=False),
            sa.Column("area_confidence", sa.String(24), server_default="medium", nullable=False),
            sa.Column("recession_rate_m_day", sa.Float(), server_default="0.008", nullable=False),
            sa.Column("canal_seepage_recharge_fraction", sa.Float(), server_default="0.35", nullable=False),
            sa.Column("source_reference", sa.String(240), nullable=False),
            sa.Column("quality", sa.String(32), server_default="estimated", nullable=False),
            sa.Column("is_demo", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("district_lgd_code", "mandal_lgd_code", "aquifer_unit", name="uq_aq_param_scope"),
        )
        op.create_index("ix_aq_param_dist", "aquifer_parameters", ["district_lgd_code"])

    if "groundwater_stress_thresholds" not in tables:
        op.create_table(
            "groundwater_stress_thresholds",
            sa.Column("category", sa.String(32), primary_key=True),
            sa.Column("min_depth_m", sa.Float(), nullable=False),
            sa.Column("max_depth_m", sa.Float(), nullable=True),
            sa.Column("min_decline_m_year", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("source_note", sa.String(240), nullable=False),
            sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "assistant_feedback" not in tables:
        op.create_table(
            "assistant_feedback",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("session_hash", sa.String(64), nullable=False),
            sa.Column("role_mode", sa.String(24), nullable=False),
            sa.Column("locale", sa.String(8), nullable=False),
            sa.Column("intent", sa.String(64), nullable=False),
            sa.Column("rating", sa.String(24), nullable=False),
            sa.Column("comment_redacted", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_asst_fb_time", "assistant_feedback", ["created_at"])

    if "assistant_analytics_events" not in tables:
        op.create_table(
            "assistant_analytics_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("role_mode", sa.String(24), nullable=False),
            sa.Column("locale", sa.String(8), nullable=False),
            sa.Column("detected_locale", sa.String(8), nullable=False),
            sa.Column("intent", sa.String(64), nullable=False),
            sa.Column("tool_used", sa.String(64), nullable=False),
            sa.Column("topic_label", sa.String(120), nullable=False),
            sa.Column("grounding_passed", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("was_fallback", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("was_refusal", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("latency_ms", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("input_mode", sa.String(16), server_default="text", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_asst_evt_time", "assistant_analytics_events", ["created_at"])

    # Extend sensor_readings & groundwater_observations idempotently
    if "sensor_readings" in tables:
        sr_cols = _col_names("sensor_readings")
        with op.batch_alter_table("sensor_readings") as batch_op:
            if "device_id" not in sr_cols:
                batch_op.add_column(sa.Column("device_id", sa.String(36), nullable=True))
            if "raw_value" not in sr_cols:
                batch_op.add_column(sa.Column("raw_value", sa.Float(), nullable=True))
            if "corrected_value" not in sr_cols:
                batch_op.add_column(sa.Column("corrected_value", sa.Float(), nullable=True))
            if "quality_reason" not in sr_cols:
                batch_op.add_column(sa.Column("quality_reason", sa.String(240), nullable=True))
            if "idempotency_key" not in sr_cols:
                batch_op.add_column(sa.Column("idempotency_key", sa.String(160), nullable=True))
                batch_op.create_index("ix_sensor_readings_idem", ["idempotency_key"], unique=True)
            if "sequence_no" not in sr_cols:
                batch_op.add_column(sa.Column("sequence_no", sa.Integer(), nullable=True))
            if "is_backfill" not in sr_cols:
                batch_op.add_column(sa.Column("is_backfill", sa.Boolean(), server_default=sa.false(), nullable=False))
            if "review_status" not in sr_cols:
                batch_op.add_column(sa.Column("review_status", sa.String(24), server_default="auto", nullable=False))
            if "reviewed_by" not in sr_cols:
                batch_op.add_column(sa.Column("reviewed_by", sa.String(36), nullable=True))
            if "reviewed_at" not in sr_cols:
                batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
            if "review_notes" not in sr_cols:
                batch_op.add_column(sa.Column("review_notes", sa.Text(), nullable=True))

    if "groundwater_observations" in tables:
        gw_cols = _col_names("groundwater_observations")
        with op.batch_alter_table("groundwater_observations") as batch_op:
            if "device_id" not in gw_cols:
                batch_op.add_column(sa.Column("device_id", sa.String(36), nullable=True))
            if "raw_depth_m" not in gw_cols:
                batch_op.add_column(sa.Column("raw_depth_m", sa.Float(), nullable=True))
            if "water_level_masl" not in gw_cols:
                batch_op.add_column(sa.Column("water_level_masl", sa.Float(), nullable=True))
            if "quality_reason" not in gw_cols:
                batch_op.add_column(sa.Column("quality_reason", sa.String(240), nullable=True))
            if "idempotency_key" not in gw_cols:
                batch_op.add_column(sa.Column("idempotency_key", sa.String(160), nullable=True))
            if "is_backfill" not in gw_cols:
                batch_op.add_column(sa.Column("is_backfill", sa.Boolean(), server_default=sa.false(), nullable=False))

    # Update alert_rules CHECK constraint to allow Prompt 10 IoT rule types
    if "alert_rules" in tables and dialect == "postgresql":
        op.execute("ALTER TABLE alert_rules DROP CONSTRAINT IF EXISTS valid_alert_rule_type")
        op.execute(
            """
            ALTER TABLE alert_rules ADD CONSTRAINT valid_alert_rule_type
            CHECK (rule_type IN (
                'reservoir_below_pct', 'feed_stale_days', 'network_validation_error', 'request_sla_hours',
                'gw_rapid_fall', 'canal_low_flow', 'soil_moisture_critical', 'rain_gauge_disagreement', 'device_silent'
            ))
            """
        )

    # Create TimescaleDB Continuous Aggregates (or standard PostgreSQL Materialized Views) for hourly & daily rollups
    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
                    CREATE MATERIALIZED VIEW IF NOT EXISTS sensor_readings_hourly_mv
                    WITH (timescaledb.continuous) AS
                    SELECT
                        time_bucket('1 hour', observed_at) AS bucket,
                        sensor_id,
                        metric_type,
                        COUNT(*) AS sample_count,
                        AVG(metric_value) AS mean_value,
                        MIN(metric_value) AS min_value,
                        MAX(metric_value) AS max_value
                    FROM sensor_readings
                    GROUP BY bucket, sensor_id, metric_type
                    WITH NO DATA;

                    CREATE MATERIALIZED VIEW IF NOT EXISTS sensor_readings_daily_mv
                    WITH (timescaledb.continuous) AS
                    SELECT
                        time_bucket('1 day', observed_at) AS bucket,
                        sensor_id,
                        metric_type,
                        COUNT(*) AS sample_count,
                        AVG(metric_value) AS mean_value,
                        MIN(metric_value) AS min_value,
                        MAX(metric_value) AS max_value
                    FROM sensor_readings
                    GROUP BY bucket, sensor_id, metric_type
                    WITH NO DATA;
                END IF;
            EXCEPTION
                WHEN others THEN
                    RAISE NOTICE 'Skipping TimescaleDB continuous aggregate creation: %', SQLERRM;
            END $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP MATERIALIZED VIEW IF EXISTS sensor_readings_daily_mv")
        op.execute("DROP MATERIALIZED VIEW IF EXISTS sensor_readings_hourly_mv")
    for tbl in (
        "assistant_analytics_events",
        "assistant_feedback",
        "groundwater_stress_thresholds",
        "aquifer_parameters",
        "sensor_rollups_daily",
        "sensor_rollups_hourly",
        "sensor_dead_letters",
        "device_maintenance_logs",
        "device_calibrations",
        "device_installations",
        "devices",
        "device_types",
    ):
        op.drop_table(tbl)
