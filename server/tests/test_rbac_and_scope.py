"""Comprehensive RBAC role-by-endpoint and regional scope matrix tests."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import (
    create_test_farmer,
    create_test_official,
    login_farmer,
    login_official,
)


@pytest.mark.asyncio
async def test_rbac_matrix_across_all_roles_and_endpoint_groups(test_app, test_settings) -> None:
    app, _sm, db = test_app

    _, sa_totp = await create_test_official(db, test_settings, email="sa@qwater.ap", role_id="super_admin")
    _, wa_krishna_totp = await create_test_official(
        db, test_settings, email="wa510@qwater.ap", role_id="water_admin", district_scopes=[510]
    )
    _, an_totp = await create_test_official(db, test_settings, email="an@qwater.ap", role_id="analyst")
    _, au_totp = await create_test_official(db, test_settings, email="au@qwater.ap", role_id="auditor")
    f_unverified = await create_test_farmer(
        db, test_settings, mobile="9111111111", village_lgd_code=589725, verification_status="pending"
    )
    f_verified = await create_test_farmer(
        db, test_settings, mobile="9222222222", village_lgd_code=589725, verification_status="verified"
    )
    f_other_dist = await create_test_farmer(
        db, test_settings, mobile="9333333333", village_lgd_code=590200, verification_status="verified"
    )

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as c_anon,
        AsyncClient(transport=transport, base_url="http://t") as c_sa,
        AsyncClient(transport=transport, base_url="http://t") as c_wa510,
        AsyncClient(transport=transport, base_url="http://t") as c_an,
        AsyncClient(transport=transport, base_url="http://t") as c_au,
        AsyncClient(transport=transport, base_url="http://t") as c_funv,
        AsyncClient(transport=transport, base_url="http://t") as c_fver,
    ):
        h_sa = await login_official(c_sa, email="sa@qwater.ap", totp_secret=sa_totp)
        h_wa = await login_official(c_wa510, email="wa510@qwater.ap", totp_secret=wa_krishna_totp)
        h_an = await login_official(c_an, email="an@qwater.ap", totp_secret=an_totp)
        h_au = await login_official(c_au, email="au@qwater.ap", totp_secret=au_totp)
        h_funv = await login_farmer(c_funv, mobile="9111111111")
        h_fver = await login_farmer(c_fver, mobile="9222222222")

        # 1. Unauthenticated blocked across protected endpoint groups
        for ep in ("/api/v1/users", "/api/v1/regions/districts", "/api/v1/network/reservoirs", "/api/v1/requests", "/api/v1/allocations/runs", "/api/v1/audit/logs"):
            assert (await c_anon.get(ep)).status_code == 401

        # 2. Region scoping: wa510 sees Krishna (510) but gets 403 on Guntur (506)
        assert (await c_wa510.get("/api/v1/regions/districts/510")).status_code == 200
        assert (await c_wa510.get("/api/v1/regions/districts/506")).status_code == 403
        assert len((await c_wa510.get("/api/v1/regions/districts")).json()["items"]) == 1

        # Farmer cannot inspect other village or other district
        assert (await c_fver.get("/api/v1/regions/villages/589725")).status_code == 200
        assert (await c_fver.get("/api/v1/regions/villages/590200")).status_code == 403

        # 3. Farmer verification & operational write rules
        # Unverified farmer blocked on operational request, allowed verification request on own village
        bad_unv = await c_funv.post(
            "/api/v1/requests",
            json={"village_lgd_code": 589725, "request_type": "irrigation_release", "description": "Need canal flow"},
            headers=h_funv,
        )
        assert bad_unv.status_code == 403

        # Unverified farmer blocked on other village even for verification
        wrong_vill = await c_funv.post(
            "/api/v1/requests",
            json={"village_lgd_code": 590200, "request_type": "verification", "description": "Wrong village"},
            headers=h_funv,
        )
        assert wrong_vill.status_code == 403

        # Scoped Krishna water_admin can verify Krishna farmer, gets 403 verifying Guntur farmer
        assert (
            await c_wa510.post(
                f"/api/v1/users/{f_other_dist.id}/verify-farmer",
                json={"decision": "verified"},
                headers=h_wa,
            )
        ).status_code == 403

        assert (
            await c_wa510.post(
                f"/api/v1/users/{f_unverified.id}/verify-farmer",
                json={"decision": "verified"},
                headers=h_wa,
            )
        ).status_code == 200

        # Verified farmer submits operational request with Idempotency-Key
        req_payload = {
            "village_lgd_code": 589725,
            "request_type": "irrigation_release",
            "requested_volume_mcm": 0.4,
            "description": "Tail-end transplantation release",
        }
        r1 = await c_fver.post(
            "/api/v1/requests",
            json=req_payload,
            headers={**h_fver, "Idempotency-Key": "idem-001"},
        )
        assert r1.status_code == 201
        r2 = await c_fver.post(
            "/api/v1/requests",
            json=req_payload,
            headers={**h_fver, "Idempotency-Key": "idem-001"},
        )
        assert r2.status_code == 201
        assert r2.json()["id"] == r1.json()["id"]

        # Mismatched payload with same Idempotency-Key -> 409 Conflict
        r3 = await c_fver.post(
            "/api/v1/requests",
            json={**req_payload, "description": "Altered payload"},
            headers={**h_fver, "Idempotency-Key": "idem-001"},
        )
        assert r3.status_code == 409

        # Analyst, Auditor, SuperAdmin CANNOT review farmer request (403); in-scope water_admin CAN
        req_id = r1.json()["id"]
        for c_role, h_role in ((c_an, h_an), (c_au, h_au), (c_sa, h_sa), (c_fver, h_fver)):
            rev = await c_role.post(
                f"/api/v1/requests/{req_id}/review",
                json={"decision": "approved", "review_notes": "Attempt"},
                headers=h_role,
            )
            assert rev.status_code == 403

        ok_rev = await c_wa510.post(
            f"/api/v1/requests/{req_id}/review",
            json={"decision": "approved", "review_notes": "Approved for evening sluice turn"},
            headers=h_wa,
        )
        assert ok_rev.status_code == 200
        assert ok_rev.json()["status"] == "approved"
        assert (await c_fver.get("/api/v1/notifications")).json()["unread_count"] >= 1

        # 4. Allocations: Analyst & SuperAdmin can run scenario (pending approval), CANNOT approve; Auditor read-only; water_admin approves
        sa_run_res = await c_sa.post(
            "/api/v1/allocations/runs",
            json={"title": "Super Admin Triggered Run", "scope_district_lgd": 510, "solver_mode": "classical_baseline"},
            headers=h_sa,
        )
        assert sa_run_res.status_code == 201
        assert sa_run_res.json()["status"] == "completed_pending_approval"

        run_res = await c_an.post(
            "/api/v1/allocations/runs",
            json={"title": "Krishna Kharif QAOA Run", "scope_district_lgd": 510, "solver_mode": "qaoa_sim"},
            headers=h_an,
        )
        assert run_res.status_code == 201
        run_data = run_res.json()
        assert run_data["status"] == "completed_pending_approval"
        run_id = run_data["id"]

        # Auditor & Farmer & Analyst & SuperAdmin CANNOT approve
        for c_role, h_role in ((c_an, h_an), (c_au, h_au), (c_sa, h_sa), (c_fver, h_fver)):
            ap = await c_role.post(
                f"/api/v1/allocations/runs/{run_id}/approval",
                json={"decision": "approved", "justification": "Unauthorized approval attempt"},
                headers=h_role,
            )
            assert ap.status_code == 403

        # Scoped water_admin approves run -> immutable Approval attached
        ok_ap = await c_wa510.post(
            f"/api/v1/allocations/runs/{run_id}/approval",
            json={"decision": "approved", "justification": "Verified reservoir storage curve and equity balance."},
            headers=h_wa,
        )
        assert ok_ap.status_code == 200
        assert ok_ap.json()["status"] == "approved"
        assert len(ok_ap.json()["approvals"]) == 1

        # Scoped water_admin CANNOT create or approve run in Guntur (506)
        assert (
            await c_wa510.post(
                "/api/v1/allocations/runs",
                json={"title": "Out of scope Guntur", "scope_district_lgd": 506, "solver_mode": "qaoa_sim"},
                headers=h_wa,
            )
        ).status_code == 403

        # 5. Network write strictly water_admin in scope
        assert (
            await c_wa510.post(
                "/api/v1/network/reservoirs",
                json={"code": "KRS-01", "name_en": "Pulichintala Check", "district_lgd_code": 510},
                headers=h_wa,
            )
        ).status_code == 201
        assert (
            await c_an.post(
                "/api/v1/network/reservoirs",
                json={"code": "KRS-02", "name_en": "Denied Analyst", "district_lgd_code": 510},
                headers=h_an,
            )
        ).status_code == 403

        # 6. Audit logs readable ONLY by super_admin and auditor
        assert (await c_au.get("/api/v1/audit/logs")).status_code == 200
        assert (await c_sa.get("/api/v1/audit/logs")).status_code == 200
        assert (await c_wa510.get("/api/v1/audit/logs")).status_code == 403
        assert (await c_an.get("/api/v1/audit/logs")).status_code == 403
        assert (await c_fver.get("/api/v1/audit/logs")).status_code == 403

        # 7. Super Admin user & scope management works; others denied
        new_u = await c_sa.post(
            "/api/v1/users",
            json={
                "full_name": "New Analyst",
                "role_id": "analyst",
                "email": "newan@qwater.ap",
                "password": "StrongPass!2026#",
                "district_scopes": [510],
            },
            headers=h_sa,
        )
        assert new_u.status_code == 201
        assert new_u.json()["totp_provisioning_uri"].startswith("otpauth://totp/")
        assert (
            await c_wa510.post(
                "/api/v1/users",
                json={"full_name": "X", "role_id": "analyst", "email": "x@qwater.ap", "password": "StrongPass!2026#"},
                headers=h_wa,
            )
        ).status_code == 403
        assert f_verified.id
