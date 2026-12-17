"""Observability (/metrics, /health/live, /health/ready), failed jobs DLQ & Alembic upgrade/downgrade tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import SERVER_ROOT
from tests.conftest import create_test_farmer, create_test_official, login_farmer, login_official


@pytest.mark.asyncio
async def test_health_probes_prometheus_metrics_and_failed_jobs(test_app, test_settings, client: AsyncClient) -> None:
    _app, _sm, db = test_app

    live = await client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"
    assert ready.json()["checks"]["redis"] == "ok"

    # Farmer cannot inspect admin failed-jobs queue
    await create_test_farmer(db, test_settings, mobile="9400000001", village_lgd_code=589725, verification_status="verified")
    f_h = await login_farmer(client, mobile="9400000001")
    assert (await client.get("/api/v1/admin/jobs/failed", headers=f_h)).status_code == 403

    # Super admin can inspect failed-jobs & DLQ telemetry
    _, sa_totp = await create_test_official(db, test_settings, email="obs_sa@qwater.ap", role_id="super_admin")
    sa_h = await login_official(client, email="obs_sa@qwater.ap", totp_secret=sa_totp)
    fj = await client.get("/api/v1/admin/jobs/failed", headers=sa_h)
    assert fj.status_code == 200
    assert set(fj.json().keys()) == {"failed_optimizer_runs", "failed_demand_jobs", "iot_dead_letters"}

    # Prometheus metrics exposition contains expected counters and gauges
    met = await client.get("/metrics")
    assert met.status_code == 200
    txt = met.text
    assert "qwater_http_requests_total" in txt
    assert "qwater_http_request_duration_seconds_bucket" in txt
    assert "qwater_optimizer_queue_depth" in txt
    assert "qwater_iot_device_online_ratio" in txt
    assert "qwater_failed_jobs_total" in txt


def test_alembic_migrations_upgrade_and_downgrade_cleanly(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic_migration_test.db"
    env = dict(os.environ)
    env["APP_ENV"] = "test"
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    env["ALLOW_FAKE_REDIS"] = "true"
    env["SECRET_KEY"] = "test-mig-secret-32-chars-minimum-0123456"
    env["ENCRYPTION_KEY"] = "test-mig-enc-key-32-chars-minimum-01234"
    env["MOBILE_HMAC_KEY"] = "test-mig-hmac-key-32-chars-minimum-012"

    alembic_bin = Path(sys.executable).parent / "alembic"
    up = subprocess.run(
        [str(alembic_bin), "upgrade", "head"],
        cwd=str(SERVER_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr + up.stdout

    down = subprocess.run(
        [str(alembic_bin), "downgrade", "008_iot_groundwater_assistant"],
        cwd=str(SERVER_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr + down.stdout

    re_up = subprocess.run(
        [str(alembic_bin), "upgrade", "head"],
        cwd=str(SERVER_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert re_up.returncode == 0, re_up.stderr + re_up.stdout
