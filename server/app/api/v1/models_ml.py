"""ML Model Registry endpoints: listing, metrics/drift inspection, training, and analyst/admin activation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.ml.features import FEATURE_COLUMNS
from app.ml.pipeline import check_feature_drift, train_and_register_models
from app.models.demand import MLModelRegistry, VillageDemandPeriod
from app.policy.rbac import Permission, Principal
from app.schemas.demand import MLModelItem, MLModelRegistryResponse
from app.services.audit import record_audit_event

router = APIRouter(prefix="/models", tags=["models"])


def _to_model_item(m: MLModelRegistry) -> MLModelItem:
    return MLModelItem(
        id=m.id,
        model_key=m.model_key,
        title=m.title,
        version=m.version,
        algorithm=m.algorithm,
        training_mode=m.training_mode,
        is_demo_trained=m.is_demo_trained,
        is_active=m.is_active,
        data_window_start=m.data_window_start,
        data_window_end=m.data_window_end,
        feature_names=m.feature_names_json or [],
        metrics=m.metrics_json or {},
        feature_importance=m.feature_importance_json or {},
        notes=m.notes,
        activated_by=m.activated_by,
        activated_at=m.activated_at,
        created_at=m.created_at,
    )


@router.get("", response_model=MLModelRegistryResponse)
async def list_ml_models(
    _principal: Principal = Depends(require_permission(Permission.MODELS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> MLModelRegistryResponse:
    rows = list((await db.execute(select(MLModelRegistry).order_by(MLModelRegistry.created_at.desc()))).scalars().all())
    items = [_to_model_item(r) for r in rows]

    active_rf = next((r for r in rows if r.model_key == "demand_rf" and r.is_active), None)
    ref_rf = active_rf or next((r for r in rows if r.model_key == "demand_rf"), None)

    drift_report: dict[str, object] = {"drift_detected": False, "out_of_range_features": [], "checked_rows": 0}
    if ref_rf and ref_rf.training_baseline_stats_json:
        recent = list(
            (
                await db.execute(
                    select(VillageDemandPeriod)
                    .where(VillageDemandPeriod.period_type == "weekly", VillageDemandPeriod.scenario == "normal")
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        feat_rows = [
            {
                "et0_mm_day": r.et0_mm_day,
                "rainfall_mm": r.rainfall_mm,
                "delivery_loss_factor": r.delivery_loss_factor,
                "week_index": float(r.period_index),
            }
            for r in recent
        ]
        # Filter baseline keys to subset evaluated directly from demand periods
        subset_stats = {
            k: v
            for k, v in ref_rf.training_baseline_stats_json.items()
            if k in FEATURE_COLUMNS and k in {"et0_mm_day", "rainfall_mm", "delivery_loss_factor", "week_index"}
        }
        drift_report = check_feature_drift(feature_rows=feat_rows, baseline_stats=subset_stats)

    return MLModelRegistryResponse(
        items=items,
        drift_report=drift_report,
        active_demand_model=f"{active_rf.model_key}:{active_rf.version}" if active_rf else None,
        active_baseline_note=(
            f"ML override active: {active_rf.model_key}:{active_rf.version}"
            if active_rf
            else "FAO-56 physics baseline active (all candidate ML models require passing validation & explicit activation)."
        ),
        validation_summary=_load_pipeline_validation_summary(),
    )


def _load_pipeline_validation_summary() -> list[dict[str, Any]]:
    """Read audited model validation summaries & baseline comparisons from /reports when present."""
    reports_dir = Path(__file__).resolve().parents[4] / "reports"
    summary_file = reports_dir / "training_summary.json"
    if not summary_file.is_file():
        return []
    try:
        payload = json.loads(summary_file.read_text(encoding="utf-8"))
    except Exception:
        return []

    rows = list(payload.get("models") or [])
    # Attach detailed comparison tables from model_<slug>.json where present
    slug_map: dict[str, str] = {
        "demand_rf": "crop_demand_surrogate",
        "rainfall_trend_lr": "rainfall_trend",
        "groundwater_level_forecast": "groundwater_trend",
    }
    enriched: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        slug = slug_map.get(str(row.get("model_key", "")))
        if slug:
            detail_path = reports_dir / f"model_{slug}.json"
            if detail_path.is_file():
                try:
                    det = json.loads(detail_path.read_text(encoding="utf-8"))
                    item["comparison_table"] = det.get("comparison_table")
                    item["bootstrap_ci95"] = det.get("test_bootstrap_ci95")
                    item["limitations"] = det.get("limitations")
                except Exception:
                    pass
        enriched.append(item)
    return enriched


@router.post("/train", response_model=list[MLModelItem], status_code=status.HTTP_201_CREATED)
async def train_models_endpoint(
    season: str = Query(default="kharif"),
    year: int = Query(default=2025),
    principal: Principal = Depends(require_permission(Permission.DEMAND_RECOMPUTE)),
    db: AsyncSession = Depends(get_db_session),
) -> list[MLModelItem]:
    vtag = datetime.now(timezone.utc).strftime("v%Y%m%d%H%M%S")
    reports = await train_and_register_models(
        db,
        season=season,
        year=year,
        version_tag=vtag,
        trained_by_user_id=principal.user_id,
    )
    if not reports:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient computed demand records to train ML models. Run demand recompute first.",
        )
    await record_audit_event(
        db,
        action="models.train",
        resource_type="ml_model_registry",
        resource_id=vtag,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        outcome="allowed",
        details={"season": season, "year": year, "models": [r.model_key for r in reports]},
    )
    await db.commit()
    rows = list((await db.execute(select(MLModelRegistry).where(MLModelRegistry.version == vtag))).scalars().all())
    return [_to_model_item(r) for r in rows]


@router.post("/{model_id}/activate", response_model=MLModelItem)
async def activate_ml_model(
    model_id: str,
    principal: Principal = Depends(require_permission(Permission.MODELS_ACTIVATE)),
    db: AsyncSession = Depends(get_db_session),
) -> MLModelItem:
    target = (await db.execute(select(MLModelRegistry).where(MLModelRegistry.id == model_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model registry entry not found.")

    siblings = list(
        (await db.execute(select(MLModelRegistry).where(MLModelRegistry.model_key == target.model_key))).scalars().all()
    )
    for sib in siblings:
        sib.is_active = sib.id == target.id

    target.activated_by = principal.user_id
    target.activated_at = datetime.now(timezone.utc)

    await record_audit_event(
        db,
        action="models.activate",
        resource_type="ml_model_registry",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        outcome="allowed",
        details={"model_key": target.model_key, "version": target.version, "is_demo_trained": target.is_demo_trained},
    )
    await db.commit()
    await db.refresh(target)
    return _to_model_item(target)
