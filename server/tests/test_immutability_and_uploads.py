"""Append-only audit/approval immutability, uploads validation, spatial locate, and boundary loader tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.models.operations import AuditLog
from app.services.boundaries import load_boundaries_from_dir
from tests.conftest import create_test_farmer, create_test_official, login_farmer, login_official


@pytest.mark.asyncio
async def test_audit_logs_and_allocation_approvals_are_immutable(test_app, test_settings, client: AsyncClient) -> None:
    _app, session_maker, db = test_app
    _, wa_totp = await create_test_official(db, test_settings, email="immwa@qwater.ap", role_id="water_admin")
    headers = await login_official(client, email="immwa@qwater.ap", totp_secret=wa_totp)

    # Create and approve an allocation run to populate both audit_logs and allocation_approvals
    run_res = await client.post(
        "/api/v1/allocations/runs",
        json={"title": "Immutability Check", "scope_district_lgd": 510, "solver_mode": "qaoa_sim"},
        headers=headers,
    )
    run_id = run_res.json()["id"]
    ap_res = await client.post(
        f"/api/v1/allocations/runs/{run_id}/approval",
        json={"decision": "approved", "justification": "Signed off"},
        headers=headers,
    )
    assert ap_res.status_code == 200

    # Verify DB triggers reject UPDATE & DELETE on audit_logs and allocation_approvals
    async with session_maker() as raw_db:
        with pytest.raises((IntegrityError, OperationalError, Exception)):
            await raw_db.execute(text("UPDATE audit_logs SET action = 'tampered'"))
            await raw_db.commit()
        await raw_db.rollback()

        with pytest.raises((IntegrityError, OperationalError, Exception)):
            await raw_db.execute(text("DELETE FROM audit_logs"))
            await raw_db.commit()
        await raw_db.rollback()

        with pytest.raises((IntegrityError, OperationalError, Exception)):
            await raw_db.execute(text("UPDATE allocation_approvals SET decision = 'rejected'"))
            await raw_db.commit()
        await raw_db.rollback()

        with pytest.raises((IntegrityError, OperationalError, Exception)):
            await raw_db.execute(text("DELETE FROM allocation_approvals"))
            await raw_db.commit()
        await raw_db.rollback()

        # Verify monotonic hash chain links cleanly across entries
        logs = (await raw_db.execute(select(AuditLog).order_by(AuditLog.id.asc()))).scalars().all()
        assert len(logs) >= 2
        for prev, curr in zip(logs, logs[1:]):
            assert curr.prev_hash == prev.entry_hash


@pytest.mark.asyncio
async def test_attachment_upload_validation_and_spatial_locate(test_app, test_settings, client: AsyncClient) -> None:
    _app, _sm, db = test_app
    await create_test_farmer(db, test_settings, mobile="9444444444", village_lgd_code=589725, verification_status="verified")
    headers = await login_farmer(client, mobile="9444444444")

    # Point-in-polygon locate matches Manginapudi (Krishna)
    loc = await client.get("/api/v1/regions/locate", params={"lat": 16.23, "lon": 81.21})
    assert loc.status_code == 200
    assert loc.json()["matched"] is True
    assert loc.json()["district"]["lgd_code"] == 510
    assert loc.json()["village"]["lgd_code"] == 589725

    req = await client.post(
        "/api/v1/requests",
        json={"village_lgd_code": 589725, "request_type": "canal_repair", "description": "Sluice gate leak"},
        headers=headers,
    )
    req_id = req.json()["id"]

    # Reject disallowed content-type
    bad_type = await client.post(
        f"/api/v1/requests/{req_id}/attachments",
        files={"file": ("script.sh", b"#!/bin/sh\necho pwn", "application/x-sh")},
        headers=headers,
    )
    assert bad_type.status_code == 415

    # Reject mismatched magic bytes
    bad_magic = await client.post(
        f"/api/v1/requests/{req_id}/attachments",
        files={"file": ("fake.pdf", b"NOT_A_PDF", "application/pdf")},
        headers=headers,
    )
    assert bad_magic.status_code == 400

    # Accept valid PDF outside web root
    ok_pdf = await client.post(
        f"/api/v1/requests/{req_id}/attachments",
        files={"file": ("passbook.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n", "application/pdf")},
        headers=headers,
    )
    assert ok_pdf.status_code == 201
    assert ok_pdf.json()["scan_status"] == "clean"
    uploaded_files = list(Path(test_settings.upload_dir).rglob("*.pdf"))
    assert len(uploaded_files) == 1


@pytest.mark.asyncio
async def test_load_real_hierarchy_bundle(test_app) -> None:
    _app, session_maker, _db = test_app
    data_dir = Path(__file__).resolve().parents[2] / "frontend" / "public" / "data"
    if not (data_dir / "hierarchy.json").is_file():
        pytest.skip("Prompt 2 hierarchy.json bundle not present")

    async with session_maker() as db:
        stats = await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=False)
        await db.commit()
    assert stats.districts_upserted >= 26
    assert stats.mandals_upserted >= 600
    assert stats.villages_upserted >= 500
