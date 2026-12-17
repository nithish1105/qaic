"""Comprehensive backend tests for Prompt 7 Administrator Portal operations, RBAC, approvals, exports, imports & audit chain."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.demand.demo_seed import seed_demo_demand
from app.models.admin import SoilReport
from app.models.network import CanalNode, Reservoir
from app.models.operations import AllocationApproval, AllocationRun, WaterRequest
from app.models.timeseries import GroundwaterObservation, ReservoirObservation
from app.network.demo_generator import seed_demo_network
from app.services.boundaries import load_boundaries_from_dir
from app.services.email import ConsoleEmailProvider
from tests.conftest import (
    create_test_farmer,
    create_test_official,
    login_farmer,
    login_official,
)


async def _seed_district_operational_env(db: AsyncSession, settings: Settings) -> tuple[int, int]:
    """Load real district/mandal/village boundaries + fast 12-village demo network & demand."""
    await load_boundaries_from_dir(db, data_dir=Path(settings.boundary_data_dir), load_polygons=False)
    await seed_demo_network(db, region_lgd=510, seed=42, village_count=12)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=settings)
    v_k = (
        await db.execute(select(CanalNode.village_lgd_code).where(CanalNode.village_lgd_code.isnot(None)).limit(1))
    ).scalar_one()
    return int(v_k), 590200


@pytest.mark.asyncio
async def test_admin_portal_rbac_and_district_scope_isolation(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Verify server-side RBAC matrix and district scope enforcement across all Prompt 7 endpoints."""
    app, _, db = test_app
    v_k, v_g = await _seed_district_operational_env(db, test_settings)

    await create_test_official(db, test_settings, email="sa@ap.gov.in", role_id="super_admin")
    _, wa_k_totp = await create_test_official(
        db, test_settings, email="wa_krishna@ap.gov.in", role_id="water_admin", district_scopes=[510]
    )
    _, an_totp = await create_test_official(db, test_settings, email="an@ap.gov.in", role_id="analyst")
    _, au_totp = await create_test_official(db, test_settings, email="au@ap.gov.in", role_id="auditor")
    farmer = await create_test_farmer(db, test_settings, mobile="9876543201", village_lgd_code=v_k)

    # Seed one Guntur SoilReport to verify Krishna-scoped water_admin cannot review Guntur records
    soil_guntur = SoilReport(
        reference_code="SOIL-GNT-001",
        farmer_user_id=farmer.id,
        village_lgd_code=v_g,
        sample_date=datetime.now(timezone.utc) - timedelta(days=1),
        attachment_filename="guntur_soil.png",
        extracted_fields_json={"ph": 7.6},
        ocr_status="placeholder_no_ocr",
        status="pending_verification",
        is_demo=True,
    )
    db.add(soil_guntur)
    await db.commit()

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as farmer_c,
        AsyncClient(transport=transport, base_url="http://testserver") as an_c,
        AsyncClient(transport=transport, base_url="http://testserver") as au_c,
        AsyncClient(transport=transport, base_url="http://testserver") as wa_c,
    ):
        await login_farmer(farmer_c, mobile="9876543201")
        an_hdr = await login_official(an_c, email="an@ap.gov.in", totp_secret=an_totp)
        await login_official(au_c, email="au@ap.gov.in", totp_secret=au_totp)
        wa_hdr = await login_official(wa_c, email="wa_krishna@ap.gov.in", totp_secret=wa_k_totp)

        # 1. Farmer blocked from every admin portal endpoint
        for ep in [
            "/api/v1/admin/overview",
            "/api/v1/water/reservoirs",
            "/api/v1/soil-reports",
            "/api/v1/reports/templates",
            "/api/v1/imports/sources",
            "/api/v1/admin/events/stream?once=true",
        ]:
            r = await farmer_c.get(ep)
            assert r.status_code == 403, f"Expected 403 for farmer on {ep}, got {r.status_code}"

        # 2. Analyst allowed overview, reports, imports preview; blocked on users/settings/approvals/audit/bulk-review
        assert (await an_c.get("/api/v1/admin/overview")).status_code == 200
        assert (await an_c.get("/api/v1/reports/templates")).status_code == 200
        assert (await an_c.get("/api/v1/users")).status_code == 403
        assert (await an_c.get("/api/v1/admin/settings")).status_code == 403
        assert (await an_c.get("/api/v1/audit/logs")).status_code == 403
        assert (
            await an_c.post(
                "/api/v1/requests/bulk-review",
                headers=an_hdr,
                json={"request_ids": ["nonexistent"], "decision": "under_review", "review_notes": "Analyst attempt"},
            )
        ).status_code == 403

        # 3. Auditor allowed audit/reports/verify-chain; blocked on settings/users/imports/manual observation
        assert (await au_c.get("/api/v1/audit/logs")).status_code == 200
        assert (await au_c.get("/api/v1/audit/verify-chain")).status_code == 200
        assert (await au_c.get("/api/v1/audit/export?format=json")).status_code == 200
        assert (await au_c.get("/api/v1/reports/templates")).status_code == 200
        assert (await au_c.get("/api/v1/admin/settings")).status_code == 403
        assert (await au_c.get("/api/v1/users")).status_code == 403

        # 4. Scoped Krishna water_admin blocked when targeting Guntur (506)
        assert (await wa_c.get("/api/v1/admin/overview?district_lgd=506")).status_code == 403
        assert (await wa_c.get("/api/v1/water/reservoirs?district_lgd=506")).status_code == 403
        r_soil_gnt = await wa_c.post(
            f"/api/v1/soil-reports/{soil_guntur.id}/verify",
            headers=wa_hdr,
            json={"decision": "verified", "review_notes": "Cross-district attempt"},
        )
        assert r_soil_gnt.status_code == 403


@pytest.mark.asyncio
async def test_two_person_approval_withdraw_immutability_and_plan_pdf(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Verify configurable two-person approval, distinct co-approver enforcement, withdraw & official PDF."""
    app, session_maker, db = test_app
    v_k, _ = await _seed_district_operational_env(db, test_settings)

    _, sa_totp = await create_test_official(db, test_settings, email="sa@ap.gov.in", role_id="super_admin")
    _, wa1_totp = await create_test_official(
        db, test_settings, email="wa1@ap.gov.in", role_id="water_admin", district_scopes=[510]
    )
    _, wa2_totp = await create_test_official(
        db, test_settings, email="wa2@ap.gov.in", role_id="water_admin", district_scopes=[510]
    )
    _, an_totp = await create_test_official(
        db, test_settings, email="an@ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    await create_test_farmer(db, test_settings, mobile="9876543202", village_lgd_code=v_k)

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as sa_c,
        AsyncClient(transport=transport, base_url="http://testserver") as an_c,
        AsyncClient(transport=transport, base_url="http://testserver") as wa1_c,
        AsyncClient(transport=transport, base_url="http://testserver") as wa2_c,
        AsyncClient(transport=transport, base_url="http://testserver") as f_c,
    ):
        sa_hdr = await login_official(sa_c, email="sa@ap.gov.in", totp_secret=sa_totp)
        an_hdr = await login_official(an_c, email="an@ap.gov.in", totp_secret=an_totp)
        wa1_hdr = await login_official(wa1_c, email="wa1@ap.gov.in", totp_secret=wa1_totp)
        wa2_hdr = await login_official(wa2_c, email="wa2@ap.gov.in", totp_secret=wa2_totp)
        await login_farmer(f_c, mobile="9876543202")

        # Lower two-person threshold to 1.0 MCM so this 12-village run requires two distinct water_admins
        r_set = await sa_c.put(
            "/api/v1/admin/settings/two_person_approval_threshold_mcm",
            headers=sa_hdr,
            json={"value": {"threshold_mcm": 1.0}},
        )
        assert r_set.status_code == 200, r_set.text
        assert r_set.json()["value"]["threshold_mcm"] == 1.0

        # Launch MILP run
        r_run = await an_c.post(
            "/api/v1/optimizer/runs",
            headers=an_hdr,
            json={
                "title": "Two-Person Approval Verification Run",
                "scope_district_lgd": 510,
                "season": "kharif",
                "year": 2025,
                "horizon_weeks": 4,
                "solver_mode": "milp_highs",
                "uncertainty_mode": "single",
                "scenario": "normal",
                "fairness_metric": "max_min",
                "objective_mode": "weighted",
                "random_seed": 42,
            },
        )
        assert r_run.status_code == 202, r_run.text
        run_id = r_run.json()["id"]

        r_hdr = await wa1_c.get(f"/api/v1/optimizer/runs/{run_id}")
        assert r_hdr.status_code == 200
        assert r_hdr.json()["requires_two_person_approval"] is True
        assert r_hdr.json()["total_allocated_mcm"] > 1.0

        # 1st approval -> awaiting_second_approval, still NOT visible to farmers
        r_app1 = await wa1_c.post(
            f"/api/v1/optimizer/runs/{run_id}/approve",
            headers=wa1_hdr,
            json={"comment": "First technical water_admin concurrence."},
        )
        assert r_app1.status_code == 200, r_app1.text
        assert r_app1.json()["status"] == "awaiting_second_approval"
        assert r_app1.json()["is_visible_to_farmers"] is False
        assert r_app1.json()["approval_count"] == 1

        # Same water_admin cannot provide 2nd approval
        r_dup = await wa1_c.post(
            f"/api/v1/optimizer/runs/{run_id}/approve",
            headers=wa1_hdr,
            json={"comment": "Attempting self-co-signature."},
        )
        assert r_dup.status_code == 400

        # Farmer cannot see unapproved plan yet
        r_f_pre = await f_c.get(f"/api/v1/optimizer/farmer/my-allocation?village_lgd_code={v_k}")
        assert r_f_pre.status_code == 200
        assert r_f_pre.json()["has_approved_plan"] is False
        assert r_f_pre.json()["has_pending_plan"] is True

        # 2nd distinct Krishna water_admin completes approval -> approved & visible to farmers
        r_app2 = await wa2_c.post(
            f"/api/v1/optimizer/runs/{run_id}/approve",
            headers=wa2_hdr,
            json={"comment": "Second distinct water_admin concurrence granted."},
        )
        assert r_app2.status_code == 200, r_app2.text
        assert r_app2.json()["status"] == "approved"
        assert r_app2.json()["is_visible_to_farmers"] is True
        assert r_app2.json()["approval_count"] == 2

        r_f_ok = await f_c.get(f"/api/v1/optimizer/farmer/my-allocation?village_lgd_code={v_k}")
        assert r_f_ok.status_code == 200
        assert r_f_ok.json()["has_approved_plan"] is True

        # Official Plan PDF download returns real PDF bytes
        r_pdf = await wa1_c.get(f"/api/v1/optimizer/runs/{run_id}/pdf")
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"].startswith("application/pdf")
        assert r_pdf.content.startswith(b"%PDF")

        # Withdraw published plan -> withdrawn & hidden from farmer
        r_wd = await wa1_c.post(
            f"/api/v1/optimizer/runs/{run_id}/withdraw",
            headers=wa1_hdr,
            json={"comment": "Sudden upstream inflow revision requires emergency recalibration."},
        )
        assert r_wd.status_code == 200, r_wd.text
        assert r_wd.json()["status"] == "withdrawn"
        assert r_wd.json()["is_visible_to_farmers"] is False

        r_f_after = await f_c.get(f"/api/v1/optimizer/farmer/my-allocation?village_lgd_code={v_k}")
        assert r_f_after.status_code == 200
        assert r_f_after.json()["has_approved_plan"] is False

        # Check approval chain contains 3 immutable entries (2 approved + 1 withdrawn)
        r_hist = await wa1_c.get(f"/api/v1/optimizer/runs/{run_id}/approvals")
        assert r_hist.status_code == 200
        assert len(r_hist.json()["items"]) == 3

    # Verify DB immutability trigger on AllocationApproval prevents UPDATE
    async with session_maker() as check_db:
        with pytest.raises(IntegrityError):
            await check_db.execute(text("UPDATE allocation_approvals SET decision = 'rejected'"))


@pytest.mark.asyncio
async def test_water_telemetry_sla_requests_soil_reports_imports_and_admin_ops(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Exercise manual reservoir telemetry, SLA breach + bulk review, soil verify, PDF/XLSX/CSV reports, SSE, wizard & super_admin controls."""
    app, session_maker, db = test_app
    ConsoleEmailProvider.recent_emails.clear()
    v_k, _ = await _seed_district_operational_env(db, test_settings)

    _, sa_totp = await create_test_official(db, test_settings, email="sa@ap.gov.in", role_id="super_admin")
    _, wa_totp = await create_test_official(
        db, test_settings, email="wa@ap.gov.in", role_id="water_admin", district_scopes=[510]
    )
    _, an_totp = await create_test_official(
        db, test_settings, email="an@ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    _, au_totp = await create_test_official(db, test_settings, email="au@ap.gov.in", role_id="auditor")
    farmer = await create_test_farmer(db, test_settings, mobile="9876543203", village_lgd_code=v_k)

    # Seed aged WaterRequest (>48h -> SLA breach) and pending SoilReport
    req_aged = WaterRequest(
        reference_code="WR-SLA-001",
        farmer_user_id=farmer.id,
        village_lgd_code=v_k,
        request_type="tail_end_deficit",
        requested_volume_mcm=0.4,
        description="Aged tail reach shortfall request for SLA testing.",
        status="submitted",
        is_demo=True,
        created_at=datetime.now(timezone.utc) - timedelta(hours=60),
    )
    soil = SoilReport(
        reference_code="SOIL-TEST-001",
        farmer_user_id=farmer.id,
        village_lgd_code=v_k,
        sample_date=datetime.now(timezone.utc) - timedelta(days=2),
        attachment_filename="lab_scan_001.png",
        extracted_fields_json={"soil_texture": "Clay Loam", "ph": 7.3, "ec_ds_m": 0.72},
        ocr_status="placeholder_no_ocr",
        status="pending_verification",
        is_demo=True,
    )
    db.add_all([req_aged, soil])
    await db.commit()

    res_row = (await db.execute(select(Reservoir).limit(1))).scalar_one()

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as sa_c,
        AsyncClient(transport=transport, base_url="http://testserver") as wa_c,
        AsyncClient(transport=transport, base_url="http://testserver") as an_c,
        AsyncClient(transport=transport, base_url="http://testserver") as au_c,
    ):
        sa_hdr = await login_official(sa_c, email="sa@ap.gov.in", totp_secret=sa_totp)
        wa_hdr = await login_official(wa_c, email="wa@ap.gov.in", totp_secret=wa_totp)
        an_hdr = await login_official(an_c, email="an@ap.gov.in", totp_secret=an_totp)
        await login_official(au_c, email="au@ap.gov.in", totp_secret=au_totp)

        # 1. Reservoir gauges + detail + canal flows + manual entry
        r_gauges = await wa_c.get("/api/v1/water/reservoirs?district_lgd=510")
        assert r_gauges.status_code == 200 and len(r_gauges.json()) >= 1
        r_det = await wa_c.get(f"/api/v1/water/reservoirs/{res_row.id}")
        assert r_det.status_code == 200
        assert "scenario_forecast" in r_det.json()
        assert (await wa_c.get("/api/v1/water/canals/flow-summary")).status_code == 200

        # Physical validation guard (>110% rejected)
        r_bad_obs = await wa_c.post(
            f"/api/v1/water/reservoirs/{res_row.id}/manual-observation",
            headers=wa_hdr,
            json={"storage_mcm": 49999.0, "inflow_cusecs": 100.0, "outflow_cusecs": 100.0, "reason": "Overflow check"},
        )
        assert r_bad_obs.status_code == 400

        r_ok_obs = await wa_c.post(
            f"/api/v1/water/reservoirs/{res_row.id}/manual-observation",
            headers=wa_hdr,
            json={
                "storage_mcm": 75.5,
                "water_level_m": 22.1,
                "inflow_cusecs": 3200.0,
                "outflow_cusecs": 2800.0,
                "reason": "SCADA telemetry lagged by 6h; verified field staff gauge reading.",
            },
        )
        assert r_ok_obs.status_code == 201
        assert r_ok_obs.json()["quality"] == "manually_entered"

        # 2. Request SLA check + bulk review + soil verify
        r_reqs = await wa_c.get("/api/v1/requests?status=submitted")
        assert r_reqs.status_code == 200
        aged_item = next(i for i in r_reqs.json()["items"] if i["reference_code"] == "WR-SLA-001")
        assert aged_item["sla_breached"] is True
        assert aged_item["current_village_demand_mcm"] is not None

        r_bulk = await wa_c.post(
            "/api/v1/requests/bulk-review",
            headers=wa_hdr,
            json={
                "request_ids": [req_aged.id],
                "decision": "under_review",
                "review_notes": "Assigned to division executive engineer for tail canal gate check.",
            },
        )
        assert r_bulk.status_code == 200 and r_bulk.json()["items"][0]["status"] == "under_review"

        r_soil = await wa_c.post(
            f"/api/v1/soil-reports/{soil.id}/verify",
            headers=wa_hdr,
            json={"decision": "verified", "review_notes": "Verified pH and EC values against Krishna laboratory stamp."},
        )
        assert r_soil.status_code == 200 and r_soil.json()["status"] == "verified"

        # 3. Reports PDF / XLSX / CSV + Email schedule dispatch
        r_pdf = await au_c.get("/api/v1/reports/generate?template_id=reservoir_status&format=pdf")
        assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF")
        r_xlsx = await au_c.get("/api/v1/reports/generate?template_id=reservoir_status&format=xlsx")
        assert r_xlsx.status_code == 200 and r_xlsx.content.startswith(b"PK")
        r_csv = await au_c.get("/api/v1/reports/generate?template_id=reservoir_status&format=csv")
        assert r_csv.status_code == 200 and "text/csv" in r_csv.headers["content-type"]

        r_sched = await wa_c.post(
            "/api/v1/reports/schedules",
            headers=wa_hdr,
            json={
                "name": "Daily Reservoir Dispatch",
                "template_id": "reservoir_status",
                "format": "pdf",
                "scope_district_lgd": 510,
                "season": "kharif",
                "scenario": "normal",
                "cron_expr": "0 7 * * *",
                "recipients": ["collector.krishna@ap.gov.in"],
            },
        )
        assert r_sched.status_code == 201, r_sched.text
        sched_id = r_sched.json()["id"]
        r_trig = await wa_c.post(f"/api/v1/reports/schedules/{sched_id}/trigger", headers=wa_hdr)
        assert r_trig.status_code == 200
        assert len(ConsoleEmailProvider.recent_emails) >= 1
        assert ConsoleEmailProvider.recent_emails[-1].attachment_name is not None

        # 4. Alert rules evaluation + SSE single-tick stream
        r_eval = await sa_c.post("/api/v1/admin/alert-rules/evaluate", headers=sa_hdr)
        assert r_eval.status_code == 200 and r_eval.json()["evaluated_rules"] >= 4
        r_sse = await wa_c.get("/api/v1/admin/events/stream?once=true")
        assert r_sse.status_code == 200 and "event: portal_tick" in r_sse.text

        # 5. Guided Import Wizard (analyst blocked 403 on write; water_admin executes mapping + error detection + commit + rollback)
        gw_csv = f"v_code,stn,gw_depth\n{v_k},PZ-NEW-01,8.35\n99999999,PZ-BAD,5.0\n"
        wizard_payload = {
            "dataset_type": "groundwater_csv",
            "filename": "krishna_gw_march.csv",
            "csv_text": gw_csv,
            "column_mapping": {"v_code": "village_lgd_code", "stn": "station_code", "gw_depth": "depth_to_water_m"},
            "is_demo": True,
        }
        assert (await an_c.post("/api/v1/imports/wizard/preview", headers=an_hdr, json=wizard_payload)).status_code == 403
        r_prev = await wa_c.post("/api/v1/imports/wizard/preview", headers=wa_hdr, json=wizard_payload)
        assert r_prev.status_code == 200, r_prev.text
        job = r_prev.json()
        assert job["rows_total"] == 2
        assert job["rows_valid"] == 1
        assert len(job["errors"]) == 1

        r_comm = await wa_c.post(f"/api/v1/imports/wizard/{job['id']}/commit", headers=wa_hdr)
        assert r_comm.status_code == 200
        assert r_comm.json()["status"] == "committed"
        assert r_comm.json()["rows_inserted"] == 1

        async with session_maker() as v_db:
            assert (
                await v_db.execute(select(GroundwaterObservation).where(GroundwaterObservation.station_code == "PZ-NEW-01"))
            ).scalar_one_or_none() is not None

        r_rb = await wa_c.post(f"/api/v1/imports/wizard/{job['id']}/rollback", headers=wa_hdr)
        assert r_rb.status_code == 200 and r_rb.json()["status"] == "rolled_back"

        async with session_maker() as v_db:
            assert (
                await v_db.execute(select(GroundwaterObservation).where(GroundwaterObservation.station_code == "PZ-NEW-01"))
            ).scalar_one_or_none() is None

        # 6. Super Admin user lifecycle (create -> reset 2FA -> disable -> verify login blocked) & Audit hash-chain
        r_new_u = await sa_c.post(
            "/api/v1/users",
            headers=sa_hdr,
            json={
                "full_name": "Test Junior Analyst",
                "email": "jr.analyst@ap.gov.in",
                "password": "StrongPassword!2026#",
                "role_id": "analyst",
                "scopes": [{"scope_type": "district", "district_lgd_code": 510}],
                "is_demo": True,
            },
        )
        assert r_new_u.status_code == 201, r_new_u.text
        new_uid = r_new_u.json()["user"]["id"]

        r_2fa = await sa_c.post(f"/api/v1/users/{new_uid}/reset-2fa", headers=sa_hdr)
        assert r_2fa.status_code == 200
        new_totp = r_2fa.json()["totp_secret"]
        assert "otpauth://totp/" in r_2fa.json()["totp_provisioning_uri"]

        r_dis = await sa_c.patch(
            f"/api/v1/users/{new_uid}/status",
            headers=sa_hdr,
            json={"is_active": False, "reason": "Transferred out of Krishna division"},
        )
        assert r_dis.status_code == 200 and r_dis.json()["is_active"] is False

        async with AsyncClient(transport=transport, base_url="http://testserver") as dis_c:
            r_login_blocked = await dis_c.post(
                "/api/v1/auth/admin/login",
                json={
                    "email": "jr.analyst@ap.gov.in",
                    "password": "StrongPassword!2026#",
                    "totp_code": pyotp.TOTP(new_totp).now(),
                },
            )
            assert r_login_blocked.status_code == 403

        r_chain = await au_c.get("/api/v1/audit/verify-chain")
        assert r_chain.status_code == 200 and r_chain.json()["intact"] is True
        assert r_chain.json()["checked_entries"] >= 5
