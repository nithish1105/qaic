"""Soil report upload, image quality gate, assistive OCR extraction, farmer corrections & admin verification."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import SERVER_ROOT, Settings, get_settings
from app.db.base import get_db_session
from app.models.admin import SoilReport
from app.models.auth import User
from app.models.regions import Village
from app.ocr.pipeline import run_soil_report_ocr_pipeline
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.admin import SoilReportCorrectionRequest, SoilReportItem, SoilReportVerifyRequest
from app.services.audit import record_audit_event
from app.services.notifications import dispatch_farmer_notification
from app.services.storage import get_storage_backend, validate_and_store_upload

router = APIRouter(prefix="/soil-reports", tags=["soil_reports"])


async def _hydrate_soil_report(db: AsyncSession, r: SoilReport, villages: dict[int, Village] | None = None) -> SoilReportItem:
    v = villages.get(r.village_lgd_code) if villages is not None else await db.get(Village, r.village_lgd_code)
    d_lgd = v.district_lgd_code if v else None
    return SoilReportItem(
        id=r.id,
        reference_code=r.reference_code,
        farmer_user_id=r.farmer_user_id,
        village_lgd_code=r.village_lgd_code,
        village_name_en=v.name_en if v else None,
        district_lgd_code=d_lgd,
        sample_date=r.sample_date,
        attachment_filename=r.attachment_filename,
        content_type=r.content_type,
        file_size_bytes=r.file_size_bytes,
        image_sha256=r.image_sha256,
        sample_id_extracted=r.sample_id_extracted,
        has_stored_file=bool(r.storage_key),
        preview_svg_note=r.preview_svg_note,
        extracted_fields=r.extracted_fields_json or {},
        farmer_corrected_fields=r.farmer_corrected_fields_json,
        ocr_provider=r.ocr_provider,
        ocr_raw_text=r.ocr_raw_text,
        ocr_boxes=list(r.ocr_boxes_json or []),
        ocr_field_confidences=dict(r.ocr_field_confidences_json or {}),
        quality_gate=r.quality_gate_json,
        validation_warnings=list(r.validation_warnings_json or []),
        duplicate_warning=r.duplicate_warning,
        ocr_status=r.ocr_status,
        ocr_confidence=r.ocr_confidence,
        assist_note=r.assist_note,
        status=r.status,
        reviewed_by=r.reviewed_by,
        review_notes=r.review_notes,
        reviewed_at=r.reviewed_at,
        is_demo=r.is_demo,
        created_at=r.created_at,
    )


@router.get("/ocr-benchmark")
async def get_ocr_benchmark_summary(
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
) -> dict[str, Any]:
    """Return synthetic Soil Health Card OCR benchmark metrics (explicitly marked demo-validated only)."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Restricted to portal officials.")
    report_path = Path(SERVER_ROOT) / "ml" / "ocr_eval" / "latest_eval_report.json"
    if report_path.is_file():
        data = json.loads(report_path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k != "cases"}
    return {
        "evaluation_label": "demo-validated only (run ml.ocr_eval.benchmark to generate live summary)",
        "provider": "local_structured_ocr",
        "cases_total": 0,
        "quality_gate_accuracy": None,
        "field_extraction_accuracy": None,
    }


@router.get("/mine", response_model=list[SoilReportItem])
async def list_my_soil_reports(
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[SoilReportItem]:
    """Return ONLY soil reports uploaded by the authenticated farmer."""
    rows = list(
        (
            await db.execute(
                select(SoilReport)
                .where(SoilReport.farmer_user_id == principal.user_id)
                .order_by(SoilReport.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    return [await _hydrate_soil_report(db, r, villages) for r in rows]


@router.get("", response_model=list[SoilReportItem])
async def list_soil_reports(
    status_filter: str | None = Query(default=None, alias="status"),
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[SoilReportItem]:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Soil report verification queue is restricted to portal officials. Use /soil-reports/mine.",
        )
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    stmt = select(SoilReport).order_by(SoilReport.created_at.desc())
    if status_filter:
        stmt = stmt.where(SoilReport.status == status_filter)
    rows = list((await db.execute(stmt)).scalars().all())
    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}

    items: list[SoilReportItem] = []
    for r in rows:
        v = villages.get(r.village_lgd_code)
        d_lgd = v.district_lgd_code if v else None
        if district_lgd is not None and d_lgd != district_lgd:
            continue
        if not principal_has_district_scope(principal, d_lgd):
            continue
        items.append(await _hydrate_soil_report(db, r, villages))
    return items


@router.post("/upload")
async def upload_soil_report(
    response: Response,
    file: UploadFile = File(...),
    village_lgd_code: int | None = Form(default=None),
    allow_low_quality: bool = Form(default=False),
    manual_ph: float | None = Form(default=None),
    manual_ec_ds_m: float | None = Form(default=None),
    manual_soil_texture: str | None = Form(default=None),
    principal: Principal = Depends(require_permission(Permission.REQUESTS_UPLOAD)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Validate upload, run quality gate + OCR extraction + duplicate check, and store SoilReport."""
    target_v = principal.village_lgd_code if principal.role == RoleId.FARMER else (village_lgd_code or principal.village_lgd_code)
    if target_v is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="village_lgd_code is required.")
    village = await db.get(Village, target_v)
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {target_v} not found.")
    assert_village_access(
        principal,
        village_lgd_code=target_v,
        district_lgd_code=village.district_lgd_code,
    )

    temp_id = secrets.token_hex(8)
    stored, raw_bytes = await validate_and_store_upload(
        file, settings=settings, request_id=temp_id, prefix="soil_reports"
    )
    ocr_out = run_soil_report_ocr_pipeline(
        payload=raw_bytes,
        content_type=stored.content_type,
        settings=settings,
        bypass_quality_gate=allow_low_quality,
    )

    if not ocr_out.quality_gate.passed and not allow_low_quality:
        response.status_code = status.HTTP_200_OK
        return {
            "saved": False,
            "quality_gate": ocr_out.quality_gate.to_dict(),
            "retake_tips": ocr_out.quality_gate.tips_en,
            "assist_note": ocr_out.assist_note,
            "soil_report": None,
        }

    ext = ocr_out.extraction
    extracted_fields: dict[str, Any] = dict(ext.fields) if ext else {}
    if manual_ph is not None and "ph" not in extracted_fields:
        extracted_fields["ph"] = manual_ph
    if manual_ec_ds_m is not None and "ec_ds_m" not in extracted_fields:
        extracted_fields["ec_ds_m"] = manual_ec_ds_m
    if manual_soil_texture and "soil_texture" not in extracted_fields:
        extracted_fields["soil_texture"] = manual_soil_texture

    # Duplicate SHA-256 or Sample ID checks (informational warning only)
    dup_warnings: list[str] = []
    same_hash = (
        await db.execute(
            select(SoilReport.reference_code).where(SoilReport.image_sha256 == stored.sha256_hex).limit(1)
        )
    ).scalar_one_or_none()
    if same_hash:
        dup_warnings.append(f"This exact file matches an earlier upload ({same_hash}).")

    sample_id_val = ext.sample_id_extracted if ext else None
    if sample_id_val:
        same_sid = (
            await db.execute(
                select(SoilReport.reference_code).where(SoilReport.sample_id_extracted == sample_id_val).limit(1)
            )
        ).scalar_one_or_none()
        if same_sid:
            dup_warnings.append(f"Sample ID {sample_id_val} also appears on earlier card {same_sid}.")

    now = datetime.now(timezone.utc)
    ref_code = f"SOIL-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    rep = SoilReport(
        reference_code=ref_code,
        farmer_user_id=principal.user_id,
        village_lgd_code=target_v,
        sample_date=(ext.sample_date_parsed if (ext and ext.sample_date_parsed) else now),
        attachment_filename=stored.original_filename,
        storage_key=stored.storage_key,
        content_type=stored.content_type,
        file_size_bytes=stored.size_bytes,
        image_sha256=stored.sha256_hex,
        sample_id_extracted=sample_id_val,
        preview_svg_note=f"Uploaded Soil Card ({stored.original_filename})",
        extracted_fields_json=extracted_fields,
        ocr_provider=ocr_out.ocr.provider_name if ocr_out.ocr else "local_structured_ocr",
        ocr_raw_text=ocr_out.ocr.raw_text if ocr_out.ocr else None,
        ocr_boxes_json=ext.boxes if ext else [],
        ocr_field_confidences_json=ext.confidences if ext else {},
        quality_gate_json=ocr_out.quality_gate.to_dict(),
        validation_warnings_json=ext.validation_warnings if ext else [],
        duplicate_warning=" ".join(dup_warnings) if dup_warnings else None,
        ocr_status=ocr_out.ocr_status,
        ocr_confidence=ext.overall_confidence if ext else 0.0,
        assist_note=ocr_out.assist_note,
        status="needs_resampling" if not ocr_out.quality_gate.passed else "pending_verification",
        is_demo=False,
    )
    db.add(rep)
    await db.flush()

    await record_audit_event(
        db,
        action="soil_reports.uploaded",
        resource_type="soil_report",
        resource_id=rep.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=village.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"ocr_status": rep.ocr_status, "fields": list(extracted_fields.keys())},
    )
    await db.commit()

    hydrated = await _hydrate_soil_report(db, rep)
    response.status_code = status.HTTP_201_CREATED
    return {
        "saved": True,
        "quality_gate": ocr_out.quality_gate.to_dict(),
        "retake_tips": ocr_out.quality_gate.tips_en,
        "assist_note": ocr_out.assist_note,
        "soil_report": hydrated.model_dump(mode="json"),
    }


@router.patch("/{report_id}/farmer-correction", response_model=SoilReportItem)
async def submit_farmer_soil_correction(
    report_id: str,
    payload: SoilReportCorrectionRequest,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_CREATE)),
    db: AsyncSession = Depends(get_db_session),
) -> SoilReportItem:
    """Save farmer-confirmed/corrected soil card values alongside immutable raw OCR extracts."""
    rep = await db.get(SoilReport, report_id)
    if rep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soil report not found.")
    if rep.farmer_user_id != principal.user_id and principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the uploading farmer may confirm values.")

    merged = dict(rep.extracted_fields_json or {})
    merged.update(payload.corrected_fields)
    rep.farmer_corrected_fields_json = merged
    if payload.notes:
        rep.assist_note = f"{rep.assist_note or ''} Farmer note: {payload.notes}".strip()

    v = await db.get(Village, rep.village_lgd_code)
    await record_audit_event(
        db,
        action="soil_reports.farmer_corrected",
        resource_type="soil_report",
        resource_id=rep.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=v.district_lgd_code if v else None,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"corrected_keys": sorted(payload.corrected_fields.keys())},
    )
    await db.commit()
    return await _hydrate_soil_report(db, rep)


@router.get("/{report_id}/file")
async def get_soil_report_file(
    report_id: str,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve uploaded Soil Health Card scan safely for admin side-by-side OCR inspection."""
    rep = await db.get(SoilReport, report_id)
    if rep is None or not rep.storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soil report file not available.")
    if principal.role == RoleId.FARMER:
        if rep.farmer_user_id != principal.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    else:
        v = await db.get(Village, rep.village_lgd_code)
        assert_district_in_scope(principal, v.district_lgd_code if v else None)

    backend = get_storage_backend(settings)
    data = await backend.load(key=rep.storage_key)
    return Response(content=data, media_type=rep.content_type or "image/png")


@router.post("/{report_id}/verify", response_model=SoilReportItem)
async def verify_soil_report(
    report_id: str,
    payload: SoilReportVerifyRequest,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_REVIEW)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> SoilReportItem:
    rep = await db.get(SoilReport, report_id)
    if rep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soil report not found.")
    v = await db.get(Village, rep.village_lgd_code)
    d_lgd = v.district_lgd_code if v else None
    assert_district_in_scope(principal, d_lgd)

    now = datetime.now(timezone.utc)
    rep.status = payload.decision
    rep.reviewed_by = principal.user_id
    rep.review_notes = payload.review_notes
    rep.reviewed_at = now

    if rep.farmer_user_id:
        farmer = await db.get(User, rep.farmer_user_id)
        if farmer is not None:
            await dispatch_farmer_notification(
                db,
                recipient=farmer,
                template_key="soil_report_verified",
                category="soil_report",
                reference_type="soil_report",
                reference_id=rep.id,
                settings=settings,
                is_urgent=True,
                ref=rep.reference_code,
                status=payload.decision,
                note=payload.review_notes,
                title=f"Soil report {rep.reference_code}: {payload.decision}",
                body=payload.review_notes,
            )

    await record_audit_event(
        db,
        action="soil_reports.verified",
        resource_type="soil_report",
        resource_id=rep.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=d_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"decision": payload.decision, "notes": payload.review_notes},
    )
    await db.commit()
    return await _hydrate_soil_report(db, rep)
