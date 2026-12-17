#!/usr/bin/env python3
"""Python async load benchmark (HTTPX against FastAPI ASGI/uvicorn) measuring p50/p95/p99 and throughput."""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import httpx  # noqa: E402
from tests.conftest import create_test_farmer, create_test_official, login_farmer, login_official  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.db.base import get_engine, get_session_factory  # noqa: E402
from app.db.triggers import ensure_sqlite_schema_and_triggers  # noqa: E402
from app.main import DEFAULT_ROLES, create_app  # noqa: E402
from app.models.auth import Role  # noqa: E402
from app.models.regions import District, Mandal, Village  # noqa: E402
from app.services.redis_client import close_redis, set_redis_for_tests  # noqa: E402
import fakeredis.aioredis  # noqa: E402
from sqlalchemy import select  # noqa: E402


def pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((p / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


async def run_load_suite(use_cache: bool = True) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "load_test.db"
        settings = Settings(
            app_env="test",
            secret_key="qwater-load-test-secret-key-32-chars-minimum",
            encryption_key="qwater-load-test-enc-key-32-chars-minimum",
            mobile_hmac_key="qwater-load-test-hmac-key-32-chars-min",
            database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
            upload_dir=(Path(tmp) / "uploads").as_posix(),
            allow_fake_redis=True,
        )
        engine = get_engine(settings)
        await ensure_sqlite_schema_and_triggers(engine)
        fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        set_redis_for_tests(fake_redis)

        factory = get_session_factory(settings)
        async with factory() as db:
            for r_id, r_name, r_desc in DEFAULT_ROLES:
                if (await db.execute(select(Role).where(Role.id == r_id))).scalar_one_or_none() is None:
                    db.add(Role(id=r_id, name=r_name, description=r_desc))
            db.add(District(lgd_code=510, name_en="Krishna", name_te="కృష్ణా", centroid_lon=81.1, centroid_lat=16.2))
            db.add(Mandal(lgd_code=5034, district_lgd_code=510, name_en="Machilipatnam", name_te="మచిలీపట్నం"))
            for idx in range(50):
                db.add(
                    Village(
                        lgd_code=589700 + idx,
                        mandal_lgd_code=5034,
                        district_lgd_code=510,
                        name_en=f"Demo Village {idx}",
                        name_te=f"గ్రామం {idx}",
                        centroid_lon=81.1 + idx * 0.002,
                        centroid_lat=16.18 + idx * 0.002,
                    )
                )
            await db.commit()
            _, sa_totp = await create_test_official(db, settings, email="load_sa@qwater.ap", role_id="super_admin")
            for f_idx in range(5):
                await create_test_farmer(db, settings, mobile=f"930000000{f_idx}", village_lgd_code=589700 + f_idx, verification_status="verified")

        app = create_app(settings)
        from app.api.deps import get_db_session
        from app.core.config import get_settings

        async def _override_db():
            async with factory() as s:
                yield s

        app.dependency_overrides[get_db_session] = _override_db
        app.dependency_overrides[get_settings] = lambda: settings

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://loadtest") as client:
            sa_h = await login_official(client, email="load_sa@qwater.ap", totp_secret=sa_totp)
            reg = await client.post(
                "/api/v1/iot/devices",
                json={
                    "device_code": "SIM-LOAD-01",
                    "device_type_code": "piezometer_dwlr",
                    "name": "Load Test Piezometer",
                    "district_lgd_code": 510,
                    "village_lgd_code": 589700,
                    "latitude": 16.2,
                    "longitude": 81.1,
                    "is_demo": True,
                },
                headers=sa_h,
            )
            claim = await client.post(
                "/api/v1/iot/devices/SIM-LOAD-01/claim",
                json={"claim_code": reg.json()["claim_code"]},
            )
            dev_token = claim.json()["device_token"]

            # 1) 500 concurrent read requests
            read_latencies: list[float] = []
            read_errors = 0
            sem = asyncio.Semaphore(100)

            async def _read_one(i: int) -> None:
                nonlocal read_errors
                url = [
                    "/api/v1/regions/public/villages?limit=50",
                    "/api/v1/version",
                    "/api/v1/health",
                ][i % 3]
                async with sem:
                    t0 = time.perf_counter()
                    r = await client.get(url)
                    read_latencies.append((time.perf_counter() - t0) * 1000.0)
                    if r.status_code != 200:
                        read_errors += 1

            t_reads_0 = time.perf_counter()
            await asyncio.gather(*[_read_one(i) for i in range(500)])
            read_elapsed = time.perf_counter() - t_reads_0

            # 2) IoT Ingestion throughput burst (25 concurrent batches x 25 readings = 625 readings)
            async with httpx.AsyncClient(transport=transport, base_url="http://loadtest") as iot_client:
                iot_latencies: list[float] = []
                iot_accepted = 0
                iot_errors = 0

                async def _iot_batch(b: int) -> None:
                    nonlocal iot_accepted, iot_errors
                    now = datetime.now(timezone.utc).isoformat()
                    frames = [
                        {
                            "device_code": "SIM-LOAD-01",
                            "device_type": "piezometer_dwlr",
                            "observed_at": now,
                            "idempotency_key": f"load-{b}-{j}",
                            "measurements": [{"metric_type": "depth_to_water_m", "value": 8.0 + j * 0.05, "unit": "m"}],
                        }
                        for j in range(25)
                    ]
                    t0 = time.perf_counter()
                    res = await iot_client.post(
                        "/api/v1/iot/ingest",
                        json={"frames": frames},
                        headers={"X-Device-Token": dev_token},
                    )
                    iot_latencies.append((time.perf_counter() - t0) * 1000.0)
                    if res.status_code == 200:
                        iot_accepted += res.json()["accepted"]
                    else:
                        iot_errors += 1

                t_iot_0 = time.perf_counter()
                # SQLite serializes concurrent writes on one file, so gather in small 5-batch waves or sequential waves
                for wave in range(5):
                    await asyncio.gather(*[_iot_batch(wave * 5 + k) for k in range(5)])
                iot_elapsed = time.perf_counter() - t_iot_0

            # 3) Realistic Farmer dashboard reads & water request submission burst (20 requests across 5 farmers)
            req_latencies: list[float] = []
            dash_latencies: list[float] = []
            req_errors = 0
            t_req_0 = time.perf_counter()
            for f_idx in range(5):
                async with httpx.AsyncClient(transport=transport, base_url="http://loadtest") as f_cli:
                    f_h = await login_farmer(f_cli, mobile=f"930000000{f_idx}")
                    d0 = time.perf_counter()
                    dr = await f_cli.get("/api/v1/farmer/dashboard")
                    dash_latencies.append((time.perf_counter() - d0) * 1000.0)
                    if dr.status_code != 200:
                        req_errors += 1
                    for idx in range(4):
                        t0 = time.perf_counter()
                        rr = await f_cli.post(
                            "/api/v1/requests",
                            json={
                                "village_lgd_code": 589700 + f_idx,
                                "request_type": "canal_repair",
                                "description": f"Load test field report {f_idx}-{idx}",
                                "is_draft": False,
                            },
                            headers=f_h,
                        )
                        req_latencies.append((time.perf_counter() - t0) * 1000.0)
                        if rr.status_code not in {200, 201}:
                            req_errors += 1
            req_elapsed = time.perf_counter() - t_req_0

        await fake_redis.aclose()
        await close_redis()
        await engine.dispose()

        read_s = sorted(read_latencies)
        iot_s = sorted(iot_latencies)
        req_s = sorted(req_latencies)
        dash_s = sorted(dash_latencies)
        return {
            "read_500_concurrent": {
                "requests": 500,
                "errors": read_errors,
                "elapsed_s": round(read_elapsed, 3),
                "rps": round(500 / max(0.001, read_elapsed), 1),
                "p50_ms": round(pct(read_s, 50), 2),
                "p95_ms": round(pct(read_s, 95), 2),
                "p99_ms": round(pct(read_s, 99), 2),
                "mean_ms": round(statistics.mean(read_s), 2),
            },
            "farmer_dashboard_p50_ms": round(pct(dash_s, 50), 2),
            "farmer_requests_20": {
                "requests": 20,
                "errors": req_errors,
                "elapsed_s": round(req_elapsed, 3),
                "rps": round(20 / max(0.001, req_elapsed), 1),
                "p50_ms": round(pct(req_s, 50), 2),
                "p95_ms": round(pct(req_s, 95), 2),
                "p99_ms": round(pct(req_s, 99), 2),
            },
            "iot_burst_625_readings": {
                "batches": 25,
                "readings_sent": 625,
                "readings_accepted": iot_accepted,
                "errors": iot_errors,
                "elapsed_s": round(iot_elapsed, 3),
                "readings_per_sec": round(iot_accepted / max(0.001, iot_elapsed), 1),
                "p50_batch_ms": round(pct(iot_s, 50), 2),
                "p95_batch_ms": round(pct(iot_s, 95), 2),
                "p99_batch_ms": round(pct(iot_s, 99), 2),
            },
        }


if __name__ == "__main__":
    out = asyncio.run(run_load_suite())
    print(json.dumps(out, indent=2))
