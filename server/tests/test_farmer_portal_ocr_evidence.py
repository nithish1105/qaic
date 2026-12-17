"""Prompt 8 tests: Farmer Portal, Guided Requests, Soil OCR & Quality Gate, Evidence Checker, Privacy, Reallocation & Notifications."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.demand.demo_seed import seed_demo_demand
from app.models.network import CanalNode
from app.network.demo_generator import seed_demo_network
from app.ocr.quality import evaluate_image_quality
from app.services.boundaries import load_boundaries_from_dir
from app.services.evidence import FORBIDDEN_ACCUSATORY_TERMS
from app.services.notifications import dispatch_farmer_notification
from ml.ocr_eval.benchmark import evaluate_ocr_suite
from ml.ocr_eval.synthetic_cards import generate_synthetic_soil_card_suite
from tests.conftest import (
    create_test_farmer,
    create_test_official,
    login_farmer,
    login_official,
)


def _collect_strings(obj: object) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for v in obj.values():
            out.extend(_collect_strings(v))
        return out
    if isinstance(obj, list):
        out = []
        for item in obj:
            out.extend(_collect_strings(item))
        return out
    return []


@pytest.mark.asyncio
async def test_ocr_quality_gate_and_synthetic_eval() -> None:
    """Quality gate distinguishes sharp cards from blur/glare/dark/low-res/cropped; eval is demo-validated."""
    suite = generate_synthetic_soil_card_suite()
    for case in suite:
        q = evaluate_image_quality(case.payload, case.content_type)
        assert q.passed is case.expected_quality_pass, f"{case.case_id}: {q.issues}"
        if case.expected_issue:
            assert case.expected_issue in q.issues
            assert len(q.tips_localized.get("te", [])) > 0

    summary = evaluate_ocr_suite()
    assert summary["quality_gate_accuracy"] == 1.0
    assert summary["field_extraction_accuracy"] >= 0.70
    assert "demo-validated only" in summary["evaluation_label"].lower()


@pytest.mark.asyncio
async def test_soil_report_upload_quality_gate_ocr_correction_and_rbac(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Farmer uploads clean/blurry soil card, corrects OCR values, admin verifies, RBAC blocks cross-farmer access."""
    app, _, db = test_app
    _, wa_secret = await create_test_official(
        db, test_settings, email="wa_ocr@qwater-ap.example", role_id="water_admin", district_scopes=[510]
    )
    f1 = await create_test_farmer(
        db, test_settings, mobile="+919876501111", village_lgd_code=589725, verification_status="verified"
    )
    suite = {c.case_id: c for c in generate_synthetic_soil_card_suite()}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_f, AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as c_wa:
        f_headers = await login_farmer(c_f, mobile="+919876501111")
        wa_headers = await login_official(c_wa, email="wa_ocr@qwater-ap.example", totp_secret=wa_secret)

        # 1. Blurry upload returns gentle quality gate retake advice without creating queue clutter
        blurry = suite["defect-blurry"]
        r_blur = await c_f.post(
            "/api/v1/soil-reports/upload",
            headers=f_headers,
            files={"file": ("blurry.png", blurry.payload, "image/png")},
        )
        assert r_blur.status_code == 200
        b_json = r_blur.json()
        assert b_json["saved"] is False
        assert "blurry" in b_json["quality_gate"]["issues"]
        assert len(b_json["retake_tips"]) >= 1

        # 2. Clean synthetic card upload runs OCR + stores report
        clean = suite["clean-png-1"]
        r_clean = await c_f.post(
            "/api/v1/soil-reports/upload",
            headers=f_headers,
            files={"file": ("clean_card.png", clean.payload, "image/png")},
        )
        assert r_clean.status_code == 201
        c_json = r_clean.json()
        assert c_json["saved"] is True
        rep = c_json["soil_report"]
        rep_id = rep["id"]
        assert rep["extracted_fields"]["organic_carbon_pct"] == 0.56
        assert rep["extracted_fields"]["ec_ds_m"] == 0.68
        assert len(rep["ocr_boxes"]) >= 3
        assert "demo-validated only" in rep["assist_note"]

        # 3. Duplicate upload triggers informational duplicate warning
        r_dup = await c_f.post(
            "/api/v1/soil-reports/upload",
            headers=f_headers,
            files={"file": ("clean_card_dup.png", clean.payload, "image/png")},
        )
        assert r_dup.status_code == 201
        assert r_dup.json()["soil_report"]["duplicate_warning"] is not None

        # 4. Farmer corrects OCR output; raw extracted_fields remain intact alongside farmer_corrected_fields
        r_corr = await c_f.patch(
            f"/api/v1/soil-reports/{rep_id}/farmer-correction",
            headers=f_headers,
            json={"corrected_fields": {"ph": 7.4, "soil_texture": "Clay Loam"}, "notes": "Confirmed from paper card"},
        )
        assert r_corr.status_code == 200
        corr_data = r_corr.json()
        assert corr_data["farmer_corrected_fields"]["soil_texture"] == "Clay Loam"
        assert len(corr_data["ocr_boxes"]) >= 3

        # 5. RBAC: farmer cannot inspect admin verification queue or OCR benchmark endpoint
        assert (await c_f.get("/api/v1/soil-reports", headers=f_headers)).status_code == 403
        assert (await c_f.get("/api/v1/soil-reports/ocr-benchmark", headers=f_headers)).status_code == 403

        r_mine = await c_f.get("/api/v1/soil-reports/mine", headers=f_headers)
        assert r_mine.status_code == 200
        assert all(item["farmer_user_id"] == f1.id for item in r_mine.json())

        # 6. Admin views stored image bytes & verifies soil report
        r_img = await c_wa.get(f"/api/v1/soil-reports/{rep_id}/file", headers=wa_headers)
        assert r_img.status_code == 200
        assert r_img.content.startswith(b"\x89PNG")

        r_ver = await c_wa.post(
            f"/api/v1/soil-reports/{rep_id}/verify",
            headers=wa_headers,
            json={"decision": "verified", "review_notes": "Soil Health Card pH & EC verified cleanly."},
        )
        assert r_ver.status_code == 200
        assert r_ver.json()["status"] == "verified"


@pytest.mark.asyncio
async def test_guided_request_lifecycle_evidence_neutral_wording_and_quotas(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Drafts, offline idempotent sync, version history, withdraw, quotas, info loop, evidence checker & privacy."""
    app, _, db = test_app
    _, wa_secret = await create_test_official(
        db, test_settings, email="wa_req@qwater-ap.example", role_id="water_admin", district_scopes=[510]
    )
    await create_test_farmer(
        db, test_settings, mobile="+919876502222", village_lgd_code=589725, verification_status="verified"
    )
    await create_test_farmer(
        db, test_settings, mobile="+919876503333", village_lgd_code=589725, verification_status="pending"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_fv, AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as c_fp, AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_wa:
        fv_headers = await login_farmer(c_fv, mobile="+919876502222")
        fp_headers = await login_farmer(c_fp, mobile="+919876503333")
        wa_headers = await login_official(c_wa, email="wa_req@qwater-ap.example", totp_secret=wa_secret)

        # 1. Pending verification farmer can save drafts, cannot submit operational water request
        r_pend_draft = await c_fp.post(
            "/api/v1/requests",
            headers=fp_headers,
            json={
                "village_lgd_code": 589725,
                "request_type": "low_rainfall",
                "requested_volume_mcm": 0.02,
                "description": "Draft water request stored before land verification.",
                "is_draft": True,
                "client_draft_id": "offline-draft-99",
            },
        )
        assert r_pend_draft.status_code == 201
        assert r_pend_draft.json()["status"] == "draft"

        r_pend_sub = await c_fp.post(
            "/api/v1/requests",
            headers=fp_headers,
            json={
                "village_lgd_code": 589725,
                "request_type": "low_rainfall",
                "requested_volume_mcm": 0.02,
                "description": "Attempted operational request while unverified.",
                "is_draft": False,
            },
        )
        assert r_pend_sub.status_code == 403

        # 2. Offline draft sync idempotently upserts by client_draft_id + submit bumps version
        r_drf1 = await c_fv.post(
            "/api/v1/requests",
            headers=fv_headers,
            json={
                "village_lgd_code": 589725,
                "request_type": "crop_stage_critical",
                "crop_name": "Paddy",
                "affected_area_acres": 5.0,
                "requested_volume_mcm": 0.04,
                "description": "Initial offline draft saved when cell signal dropped.",
                "is_draft": True,
                "client_draft_id": "client-sync-123",
            },
        )
        assert r_drf1.status_code == 201
        req_id = r_drf1.json()["id"]

        r_drf_sync = await c_fv.patch(
            f"/api/v1/requests/{req_id}",
            headers=fv_headers,
            json={
                "requested_volume_mcm": 0.045,
                "description": "Updated offline draft and submitted when signal resumed.",
                "submit_now": True,
            },
        )
        assert r_drf_sync.status_code == 200
        sub_json = r_drf_sync.json()
        assert sub_json["status"] == "submitted"
        assert sub_json["version"] == 2
        assert len(sub_json["history"]) >= 2

        # 3. Evidence checker output is present and contains zero accusatory terms
        ev = sub_json["evidence_summary"]
        assert ev is not None
        assert ev["is_assistive_only"] is True
        all_ev_text = " ".join(_collect_strings(ev)).lower()
        for term in FORBIDDEN_ACCUSATORY_TERMS:
            assert term not in all_ev_text

        # 4. Admin requests more info -> farmer updates & resubmits -> admin partially approves
        r_info = await c_wa.post(
            f"/api/v1/requests/{req_id}/review",
            headers=wa_headers,
            json={"decision": "needs_more_info", "review_notes": "Please share exact field plot survey block."},
        )
        assert r_info.status_code == 200
        assert r_info.json()["status"] == "needs_more_info"

        r_reply = await c_fv.patch(
            f"/api/v1/requests/{req_id}",
            headers=fv_headers,
            json={"description": "Updated with Survey Block 142/2A next to minor sluice 3.", "submit_now": True},
        )
        assert r_reply.status_code == 200
        assert r_reply.json()["status"] == "under_review"
        assert r_reply.json()["version"] == 3

        r_part = await c_wa.post(
            f"/api/v1/requests/{req_id}/review",
            headers=wa_headers,
            json={
                "decision": "partially_approved",
                "approved_volume_mcm": 0.03,
                "review_notes": "Partially approved based on minor distributary availability.",
            },
        )
        assert r_part.status_code == 200
        assert r_part.json()["status"] == "partially_approved"
        assert r_part.json()["approved_volume_mcm"] == 0.03

        # 5. Exceeding max single-request volume blocked cleanly
        r_over_vol = await c_fv.post(
            "/api/v1/requests",
            headers=fv_headers,
            json={
                "village_lgd_code": 589725,
                "request_type": "low_rainfall",
                "requested_volume_mcm": 4.5,
                "description": "Request exceeding single-request limit.",
            },
        )
        assert r_over_vol.status_code == 400

        # 6. Withdraw flow
        r_w_new = await c_fv.post(
            "/api/v1/requests",
            headers=fv_headers,
            json={
                "village_lgd_code": 589725,
                "request_type": "delayed_canal_supply",
                "requested_volume_mcm": 0.02,
                "description": "Request created for withdrawal check.",
            },
        )
        assert r_w_new.status_code == 201
        wid = r_w_new.json()["id"]
        r_wd = await c_fv.post(
            f"/api/v1/requests/{wid}/withdraw",
            headers=fv_headers,
            json={"reason": "Canal flow arrived this morning."},
        )
        assert r_wd.status_code == 200
        assert r_wd.json()["status"] == "withdrawn"

        # 7. Clusters & Fairness report endpoint
        r_clf = await c_wa.get("/api/v1/requests/admin/clusters-and-fairness", headers=wa_headers)
        assert r_clf.status_code == 200
        assert "fairness_audit" in r_clf.json()

        # 8. Privacy data isolation & export / deletion request
        r_exp_f1 = await c_fv.get("/api/v1/farmer/me/export", headers=fv_headers)
        assert r_exp_f1.status_code == 200
        exp_json = r_exp_f1.json()
        assert all(r["id"] != r_pend_draft.json()["id"] for r in exp_json["water_requests"])

        r_exp_p = await c_fp.get("/api/v1/farmer/me/export", headers=fp_headers)
        assert r_exp_p.status_code == 200
        assert len(r_exp_p.json()["water_requests"]) == 1

        r_del = await c_fp.post(
            "/api/v1/farmer/me/deletion-request",
            headers=fp_headers,
            json={"reason": "Seasonal test cleanup"},
        )
        assert r_del.status_code == 200
        assert r_del.json()["status"] == "deletion_requested"


@pytest.mark.asyncio
async def test_notification_preferences_localization_and_quiet_hours(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Farmer language & channel opt-out prefs control localized templates & quiet hour filtering."""
    app, _, db = test_app
    farmer = await create_test_farmer(
        db, test_settings, mobile="+919876504444", village_lgd_code=589725, verification_status="verified"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_f:
        f_headers = await login_farmer(c_f, mobile="+919876504444")

        r_prof = await c_f.patch(
            "/api/v1/farmer/me/profile",
            headers=f_headers,
            json={
                "preferred_locale": "te",
                "accessibility_prefs": {"large_text": True, "high_contrast": False},
                "notification_prefs": {
                    "channels": {"in_app": True, "sms": False, "whatsapp": True, "push": False},
                    "quiet_hours": {"enabled": True, "start_hour": 22, "end_hour": 6},
                    "opted_out_categories": ["advisory"],
                },
                "accept_privacy_notice": True,
                "complete_onboarding": True,
            },
        )
        assert r_prof.status_code == 200
        assert r_prof.json()["preferred_locale"] == "te"

        await db.refresh(farmer)
        dispatched = await dispatch_farmer_notification(
            db,
            recipient=farmer,
            template_key="request_approved",
            category="request_review",
            reference_type="water_request",
            reference_id="req-demo-test",
            settings=test_settings,
            is_urgent=True,
            ref="REQ-TEST-1",
            note="Approved 0.05 MCM",
        )
        await db.commit()
        channels = {n.channel for n in dispatched}
        assert "in_app" in channels
        assert "whatsapp" in channels
        assert "sms" not in channels
        assert any("ఆమోదించబడింది" in n.title for n in dispatched)

        muted = await dispatch_farmer_notification(
            db,
            recipient=farmer,
            template_key="allocation_published",
            category="advisory",
            settings=test_settings,
            is_urgent=False,
            run="ADV-1",
            note="Routine note",
        )
        assert len(muted) == 0


@pytest.mark.asyncio
async def test_reallocation_loop_request_to_optimizer_to_farmer_outcome(
    test_app: tuple[Any, Any, AsyncSession],
    test_settings: Settings,
) -> None:
    """Full end-to-end loop: verified farmer request -> admin approves -> MILP reallocation -> admin approves -> farmer outcome notice."""
    app, _, db = test_app
    await load_boundaries_from_dir(db, data_dir=Path(test_settings.boundary_data_dir), load_polygons=False)
    await seed_demo_network(db, region_lgd=510, seed=11, village_count=12)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=11, settings=test_settings)

    v_code = (
        await db.execute(select(CanalNode.village_lgd_code).where(CanalNode.village_lgd_code.isnot(None)).limit(1))
    ).scalar_one()

    _, wa_secret = await create_test_official(
        db, test_settings, email="wa_opt@qwater-ap.example", role_id="water_admin", district_scopes=[510]
    )
    _, an_secret = await create_test_official(
        db, test_settings, email="an_opt@qwater-ap.example", role_id="analyst", district_scopes=[510]
    )
    await create_test_farmer(
        db, test_settings, mobile="+919876505555", village_lgd_code=int(v_code), verification_status="verified"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_f, AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as c_wa, AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c_an:
        f_headers = await login_farmer(c_f, mobile="+919876505555")
        wa_headers = await login_official(c_wa, email="wa_opt@qwater-ap.example", totp_secret=wa_secret)
        an_headers = await login_official(c_an, email="an_opt@qwater-ap.example", totp_secret=an_secret)

        # 1. Farmer submits additional water request
        r_req = await c_f.post(
            "/api/v1/requests",
            headers=f_headers,
            json={
                "village_lgd_code": int(v_code),
                "request_type": "crop_stage_critical",
                "crop_name": "Paddy",
                "affected_area_acres": 8.0,
                "requested_volume_mcm": 0.05,
                "description": "Flowering stage deficit requesting supplemental turn.",
            },
        )
        assert r_req.status_code == 201
        req_id = r_req.json()["id"]

        # 2. Water Admin approves request
        r_rev = await c_wa.post(
            f"/api/v1/requests/{req_id}/review",
            headers=wa_headers,
            json={
                "decision": "approved",
                "approved_volume_mcm": 0.05,
                "review_notes": "Confirmed tail gap; schedule for next MILP run.",
            },
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["status"] == "approved"

        # 3. Analyst creates & solves MILP reallocation run (picks up approved_request demand class)
        r_run = await c_an.post(
            "/api/v1/optimizer/runs",
            headers=an_headers,
            json={
                "title": "Reallocation Verification Run",
                "scope_district_lgd": 510,
                "season": "kharif",
                "year": 2025,
                "scenario": "normal",
                "uncertainty_mode": "single",
                "fairness_metric": "max_min",
                "horizon_weeks": 4,
            },
        )
        assert r_run.status_code in {201, 202}, r_run.text
        run_id = r_run.json()["id"]
        r_run_det = await c_an.get(f"/api/v1/optimizer/runs/{run_id}")
        assert r_run_det.status_code == 200
        run_data = r_run_det.json()
        assert run_data["metrics"]["demand_component_label"] == "Approved additional requests"
        assert req_id in run_data["metrics"]["included_request_ids"]

        # 4. Water Admin approves the reallocation run -> updates request outcome + notifies farmer
        r_app = await c_wa.post(
            f"/api/v1/optimizer/runs/{run_id}/approve",
            headers=wa_headers,
            json={"comment": "Approved reallocation including farmer requests.", "allow_drinking_override": True},
        )
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "approved"

        # 5. Farmer sees updated request outcome, dashboard allocation & notification
        r_dash = await c_f.get("/api/v1/farmer/dashboard", headers=f_headers)
        assert r_dash.status_code == 200
        dash = r_dash.json()
        assert dash["approved_allocation"]["has_approved_plan"] is True
        req_entry = next(item for item in dash["latest_requests"] if item["id"] == req_id)
        assert req_entry["status"] in {"fulfilled", "included_in_run"}
        assert req_entry["allocated_extra_mcm"] is not None
        assert req_entry["outcome_reason"] is not None

        r_notif = await c_f.get("/api/v1/notifications", headers=f_headers)
        assert r_notif.status_code == 200
        assert any(n["reference_id"] == req_id and n["category"] == "request_outcome" for n in r_notif.json()["items"])
