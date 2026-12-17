#!/usr/bin/env python3
"""Run EXPLAIN QUERY PLAN analysis on top hot SQL queries before and after index migration."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "server" / "qwater_dev.db"

TOP_QUERIES: list[tuple[str, str]] = [
    (
        "Q1: Village weekly demand period lookup",
        "SELECT * FROM village_demand_periods WHERE village_lgd_code=589725 AND season='kharif' AND year=2025 AND period_type='weekly' AND scenario='normal' ORDER BY period_index",
    ),
    (
        "Q2: District seasonal stress index summary",
        "SELECT * FROM village_stress_indices WHERE district_lgd_code=510 AND season='kharif' AND year=2025",
    ),
    (
        "Q3: Admin triage queue (requests by status sorted by recency)",
        "SELECT id, reference_code, status FROM water_requests WHERE status='submitted' ORDER BY created_at DESC LIMIT 50",
    ),
    (
        "Q4: IoT device readings series by device + metric + timestamp",
        "SELECT observed_at, metric_value FROM sensor_readings WHERE device_id='dev-1' AND metric_type='depth_to_water_m' ORDER BY observed_at DESC LIMIT 100",
    ),
    (
        "Q5: IoT QC queue (suspect/bad unreviewed readings)",
        "SELECT id, sensor_id, quality FROM sensor_readings WHERE quality='suspect' AND review_status='auto'",
    ),
    (
        "Q6: Groundwater station hydrograph",
        "SELECT observed_at, depth_to_water_m FROM groundwater_observations WHERE station_code='PZ-510-01' ORDER BY observed_at DESC LIMIT 120",
    ),
    (
        "Q7: Audit log filter by action sorted by event_time",
        "SELECT id, action, event_time FROM audit_logs WHERE action='allocation.approved' ORDER BY event_time DESC LIMIT 50",
    ),
    (
        "Q8: Unread/recent notifications per user",
        "SELECT id, title, created_at FROM notifications WHERE recipient_user_id='u-1' ORDER BY created_at DESC LIMIT 30",
    ),
    (
        "Q9: Allocation runs by status",
        "SELECT id, run_code, status FROM allocation_runs WHERE status='approved' ORDER BY created_at DESC",
    ),
    (
        "Q10: Public village search ordered by name",
        "SELECT lgd_code, name_en FROM villages WHERE district_lgd_code=510 ORDER BY name_en ASC LIMIT 80",
    ),
]


def main() -> None:
    if not DB_PATH.is_file():
        print(f"Database file not found: {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()
    print(f"Analyzing {len(TOP_QUERIES)} hot queries on {DB_PATH}:\n")
    for label, sql in TOP_QUERIES:
        print(f"=== {label} ===")
        try:
            plan_rows = cur.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()
            for r in plan_rows:
                print(f"  detail={r[3]}")
        except sqlite3.OperationalError as exc:
            print(f"  [SKIPPED] {exc}")
    conn.close()


if __name__ == "__main__":
    main()
