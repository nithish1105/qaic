"""Data health dashboard & guided CSV import wizard (preview, validate, commit, rollback) with provenance."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.ingestion.crops_csv import import_village_crop_areas_csv
from app.models.admin import ImportWizardJob
from app.models.agriculture import VillageCropArea
from app.models.network import Canal, Reservoir
from app.models.regions import DataSource, Village
from app.models.timeseries import GroundwaterObservation, IngestionRun, ReservoirObservation
from app.policy.rbac import Permission, Principal, RoleId
from app.schemas.admin import ImportWizardJobItem, ImportWizardPreviewRequest
from app.services.audit import record_audit_event

router = APIRouter(prefix="/imports", tags=["data_imports"])


def _to_job_item(job: ImportWizardJob) -> ImportWizardJobItem:
    return ImportWizardJobItem(
        id=job.id,
        dataset_type=job.dataset_type,
        filename=job.filename,
        checksum_sha256=job.checksum_sha256,
        status=job.status,
        rows_total=job.rows_total,
        rows_valid=job.rows_valid,
        rows_inserted=job.rows_inserted,
        rows_updated=job.rows_updated,
        errors=job.errors_json or [],
        diff_preview=job.diff_preview_json or {},
        is_demo=job.is_demo,
        created_at=job.created_at,
        committed_at=job.committed_at,
        rolled_back_at=job.rolled_back_at,
    )


@router.get("/sources")
async def list_data_sources_and_runs(
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Data sources and ingestion health are restricted to portal officials.",
        )
    sources = list((await db.execute(select(DataSource).order_by(DataSource.ingested_at.desc()))).scalars().all())
    runs = list((await db.execute(select(IngestionRun).order_by(IngestionRun.finished_at.desc()).limit(50))).scalars().all())
    return {
        "sources": [
            {
                "id": s.id,
                "name": s.name,
                "provider": s.provider,
                "license": s.license,
                "url": s.url,
                "checksum_sha256": s.checksum_sha256,
                "notes": s.notes,
                "ingested_at": s.ingested_at.isoformat(),
            }
            for s in sources
        ],
        "ingestion_runs": [
            {
                "id": r.id,
                "connector_key": r.connector_key,
                "status": r.status,
                "records_ingested": r.records_ingested,
                "missing_fields_count": r.missing_fields_count,
                "quality_badge": r.quality_badge,
                "is_demo": r.is_demo,
                "notes": r.notes,
                "finished_at": r.finished_at.isoformat(),
            }
            for r in runs
        ],
    }


@router.get("/jobs", response_model=list[ImportWizardJobItem])
async def list_import_wizard_jobs(
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ImportWizardJobItem]:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Import wizard jobs are restricted to portal officials.",
        )
    rows = list((await db.execute(select(ImportWizardJob).order_by(ImportWizardJob.created_at.desc()).limit(40))).scalars().all())
    return [_to_job_item(r) for r in rows]


def _parse_mapped_rows(csv_text: str, mapping: dict[str, str]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    out: list[dict[str, str]] = []
    for raw in reader:
        remapped: dict[str, str] = {}
        for k, v in raw.items():
            if k is None:
                continue
            target_col = mapping.get(k.strip(), k.strip())
            remapped[target_col] = (v or "").strip()
        out.append(remapped)
    return out


@router.post("/wizard/preview", response_model=ImportWizardJobItem)
async def preview_import_wizard(
    payload: ImportWizardPreviewRequest,
    principal: Principal = Depends(require_permission(Permission.DEMAND_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> ImportWizardJobItem:
    """Validate uploaded CSV rows with column mapping and return dry-run diff + row errors without committing."""
    sha = hashlib.sha256(payload.csv_text.encode("utf-8")).hexdigest()
    rows = _parse_mapped_rows(payload.csv_text, payload.column_mapping)
    errors: list[dict[str, Any]] = []
    valid_rows: list[dict[str, Any]] = []

    if payload.dataset_type == "reservoir_observations_csv":
        res_by_code = {r.code: r for r in (await db.execute(select(Reservoir))).scalars().all()}
        for idx, r in enumerate(rows, start=2):
            code = r.get("reservoir_code", "")
            stor_raw = r.get("storage_mcm", "")
            if code not in res_by_code:
                errors.append({"row": idx, "column": "reservoir_code", "message": f"Unknown reservoir code '{code}'."})
                continue
            try:
                stor = float(stor_raw)
                if stor < 0:
                    raise ValueError("Storage cannot be negative.")
                inflow = float(r.get("inflow_cusecs") or 0.0)
                outflow = float(r.get("outflow_cusecs") or 0.0)
                valid_rows.append({"reservoir_id": res_by_code[code].id, "reservoir_code": code, "storage_mcm": stor, "inflow_cusecs": inflow, "outflow_cusecs": outflow})
            except ValueError as exc:
                errors.append({"row": idx, "column": "storage_mcm", "message": str(exc)})

    elif payload.dataset_type == "groundwater_csv":
        villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
        for idx, r in enumerate(rows, start=2):
            try:
                v_lgd = int(r.get("village_lgd_code") or 0)
                if v_lgd not in villages:
                    raise ValueError(f"Unknown village_lgd_code {v_lgd}.")
                depth = float(r.get("depth_to_water_m") or -1.0)
                if depth < 0 or depth > 500:
                    raise ValueError("depth_to_water_m must be between 0 and 500.")
                valid_rows.append({"village_lgd_code": v_lgd, "station_code": r.get("station_code") or f"GW-{v_lgd}", "depth_to_water_m": depth})
            except ValueError as exc:
                errors.append({"row": idx, "column": "village_lgd_code", "message": str(exc)})

    elif payload.dataset_type == "crops_csv":
        villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
        for idx, r in enumerate(rows, start=2):
            try:
                v_lgd = int(r.get("village_lgd_code") or 0)
                if v_lgd not in villages:
                    raise ValueError(f"Unknown village_lgd_code {v_lgd}.")
                area = float(r.get("area_ha") or -1.0)
                if area <= 0:
                    raise ValueError("area_ha must be > 0.")
                if not r.get("crop_code"):
                    raise ValueError("Missing crop_code.")
                valid_rows.append(r)
            except ValueError as exc:
                errors.append({"row": idx, "column": "village_lgd_code", "message": str(exc)})

    elif payload.dataset_type == "network_csv":
        canals = {c.code: c for c in (await db.execute(select(Canal))).scalars().all()}
        for idx, r in enumerate(rows, start=2):
            code = r.get("canal_code", "")
            cap_raw = r.get("design_capacity_cumecs", "")
            if code not in canals:
                errors.append({"row": idx, "column": "canal_code", "message": f"Unknown canal_code '{code}'."})
                continue
            try:
                cap = float(cap_raw)
                if cap <= 0:
                    raise ValueError("design_capacity_cumecs must be > 0.")
                valid_rows.append({"canal_id": canals[code].id, "canal_code": code, "design_capacity_cumecs": cap})
            except ValueError as exc:
                errors.append({"row": idx, "column": "design_capacity_cumecs", "message": str(exc)})

    job = ImportWizardJob(
        dataset_type=payload.dataset_type,
        filename=payload.filename,
        checksum_sha256=sha,
        status="previewed",
        rows_total=len(rows),
        rows_valid=len(valid_rows),
        errors_json=errors,
        diff_preview_json={"sample_valid_rows": valid_rows[:10], "all_valid_rows": valid_rows, "raw_csv_text": payload.csv_text},
        is_demo=payload.is_demo,
        created_by=principal.user_id,
    )
    db.add(job)
    await db.commit()
    return _to_job_item(job)


@router.post("/wizard/{job_id}/commit", response_model=ImportWizardJobItem)
async def commit_import_wizard(
    job_id: str,
    principal: Principal = Depends(require_permission(Permission.DEMAND_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> ImportWizardJobItem:
    job = await db.get(ImportWizardJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found.")
    if job.status != "previewed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Job cannot be committed from status '{job.status}'.")
    if job.rows_valid == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid rows available to commit. Fix validation errors first.")

    now = datetime.now(timezone.utc)
    inserted_ids: list[str] = []
    updated = 0
    valid_rows: list[dict[str, Any]] = list((job.diff_preview_json or {}).get("all_valid_rows", []))

    if job.dataset_type == "reservoir_observations_csv":
        for vr in valid_rows:
            obs = ReservoirObservation(
                reservoir_id=str(vr["reservoir_id"]),
                observed_at=now,
                storage_mcm=float(vr["storage_mcm"]),
                inflow_cusecs=float(vr.get("inflow_cusecs", 0.0)),
                outflow_cusecs=float(vr.get("outflow_cusecs", 0.0)),
                source=f"wizard:{job.filename}",
                quality="measured" if not job.is_demo else "demo_synthetic",
                is_demo=job.is_demo,
            )
            db.add(obs)
            await db.flush()
            inserted_ids.append(obs.id)
    elif job.dataset_type == "groundwater_csv":
        for vr in valid_rows:
            gw = GroundwaterObservation(
                village_lgd_code=int(vr["village_lgd_code"]),
                station_code=str(vr["station_code"]),
                observed_at=now,
                depth_to_water_m=float(vr["depth_to_water_m"]),
                source=f"wizard:{job.filename}",
                quality="measured" if not job.is_demo else "demo_synthetic",
                is_demo=job.is_demo,
            )
            db.add(gw)
            await db.flush()
            inserted_ids.append(gw.id)
    elif job.dataset_type == "crops_csv":
        pre_ids = set((await db.execute(select(VillageCropArea.id))).scalars().all())
        raw_csv = str((job.diff_preview_json or {}).get("raw_csv_text", ""))
        rep = await import_village_crop_areas_csv(db, csv_text=raw_csv, is_demo=job.is_demo)
        await db.flush()
        post_ids = set((await db.execute(select(VillageCropArea.id))).scalars().all())
        updated = rep.updated
        job.rows_inserted = rep.inserted
        job.rows_updated = rep.updated
        inserted_ids = sorted(post_ids - pre_ids)
    elif job.dataset_type == "network_csv":
        for vr in valid_rows:
            canal = await db.get(Canal, str(vr["canal_id"]))
            if canal is not None:
                canal.design_capacity_cumecs = float(vr["design_capacity_cumecs"])
                updated += 1

    job.status = "committed"
    job.rows_inserted = len(inserted_ids) if job.dataset_type != "crops_csv" else job.rows_inserted
    job.rows_updated = updated
    job.inserted_ids_json = inserted_ids
    job.committed_at = now

    db.add(
        IngestionRun(
            connector_key=f"wizard_{job.dataset_type}",
            status="success",
            records_ingested=job.rows_inserted + job.rows_updated,
            missing_fields_count=len(job.errors_json or []),
            quality_badge="demo_synthetic" if job.is_demo else "measured",
            is_demo=job.is_demo,
            checksum_sha256=job.checksum_sha256,
            notes=f"Committed {job.filename} via Import Wizard",
            started_at=now,
            finished_at=now,
        )
    )
    await record_audit_event(
        db,
        action="imports.committed",
        resource_type="import_wizard_job",
        resource_id=job.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"dataset_type": job.dataset_type, "inserted": job.rows_inserted, "updated": job.rows_updated},
    )
    await db.commit()
    return _to_job_item(job)


@router.post("/wizard/{job_id}/rollback", response_model=ImportWizardJobItem)
async def rollback_import_wizard(
    job_id: str,
    principal: Principal = Depends(require_permission(Permission.DEMAND_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> ImportWizardJobItem:
    """Safely roll back rows inserted by a committed import wizard job."""
    job = await db.get(ImportWizardJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found.")
    if job.status != "committed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Only committed jobs can be rolled back (status: '{job.status}').")

    ids = list(job.inserted_ids_json or [])
    if ids:
        if job.dataset_type == "reservoir_observations_csv":
            await db.execute(delete(ReservoirObservation).where(ReservoirObservation.id.in_(ids)))
        elif job.dataset_type == "groundwater_csv":
            await db.execute(delete(GroundwaterObservation).where(GroundwaterObservation.id.in_(ids)))
        elif job.dataset_type == "crops_csv":
            await db.execute(delete(VillageCropArea).where(VillageCropArea.id.in_(ids)))

    job.status = "rolled_back"
    job.rolled_back_at = datetime.now(timezone.utc)
    await record_audit_event(
        db,
        action="imports.rolled_back",
        resource_type="import_wizard_job",
        resource_id=job.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"reverted_ids_count": len(ids)},
    )
    await db.commit()
    return _to_job_item(job)
