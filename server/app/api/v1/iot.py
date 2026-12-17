"""IoT device registry, security provisioning/revocation, ingestion fallback, QC queue & telemetry export."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_principal, get_optional_principal, require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.iot.ingestion import ingest_telemetry_batch
from app.iot.security import (
    build_default_allowed_topics,
    ensure_device_types,
    generate_claim_code,
    verify_claim_and_issue_token,
)
from app.models.iot import (
    DeviceCalibration,
    DeviceInstallation,
    DeviceMaintenanceLog,
    IoTDevice,
    SensorDeadLetter,
    SensorRollupDaily,
    SensorRollupHourly,
)
from app.models.timeseries import SensorReading
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    principal_has_district_scope,
)
from app.schemas.iot_gw_assistant import (
    DeviceCalibrationCreateRequest,
    DeviceClaimRequest,
    DeviceClaimResponse,
    DeviceRegisterRequest,
    DeviceRegisterResponse,
    DeviceStatusUpdateRequest,
    DeviceSummaryItem,
    IoTIngestRequest,
    IoTIngestResponse,
    ReadingQCReviewRequest,
)
from app.services.audit import record_audit_event
from app.services.redis_client import get_redis

router = APIRouter(prefix="/iot", tags=["iot_sensors"])


def _require_non_farmer(principal: Principal) -> None:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers cannot manage IoT sensor fleet; use farmer dashboard endpoints.",
        )


@router.post("/ingest", response_model=IoTIngestResponse)
async def ingest_iot_telemetry(
    payload: IoTIngestRequest,
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
    x_cert_fingerprint: str | None = Header(default=None, alias="X-Cert-Fingerprint"),
    optional_principal: Principal | None = Depends(get_optional_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> IoTIngestResponse:
    """HTTP telemetry fallback for field devices and gateways (enforces token/cert auth unless admin simulator)."""
    frames: list[dict[str, Any]]
    if payload.frames is not None:
        frames = payload.frames
    elif payload.device_code and payload.observed_at and payload.measurements:
        frames = [
            {
                "schema_version": payload.schema_version,
                "device_code": payload.device_code,
                "device_type": payload.device_type,
                "observed_at": payload.observed_at.isoformat(),
                "sequence_no": payload.sequence_no,
                "idempotency_key": payload.idempotency_key,
                "is_demo": payload.is_demo,
                "topic": payload.topic,
                "measurements": [m.model_dump() for m in payload.measurements],
                "health": payload.health,
            }
        ]
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide either `frames` array or single `device_code` + `observed_at` + `measurements`.",
        )

    eff_token = x_device_token or payload.device_token
    eff_cert = x_cert_fingerprint or payload.cert_fingerprint
    # Allow explicit admin simulation bypass ONLY when authenticated as non-farmer official with NETWORK_WRITE and no device token supplied
    admin_bypass = bool(
        optional_principal is not None
        and optional_principal.has_permission(Permission.NETWORK_WRITE)
        and eff_token is None
        and eff_cert is None
    )

    redis = await get_redis(settings)
    res = await ingest_telemetry_batch(
        db,
        frames=frames,
        auth_token=eff_token,
        cert_fingerprint=eff_cert,
        topic=payload.topic,
        redis_client=redis,
        enforce_auth=not admin_bypass,
        gateway_code=payload.gateway_code,
    )
    await db.commit()
    if res.accepted > 0:
        try:
            from app.core.observability import METRICS
            from app.services.read_cache import invalidate_cache_prefix

            METRICS.observe_iot_ingest(res.accepted)
            await invalidate_cache_prefix(redis, "gw:")
        except Exception:
            pass
    return IoTIngestResponse(
        accepted=res.accepted,
        duplicates=res.duplicates,
        dead_lettered=res.dead_lettered,
        quality_counts=res.quality_counts,
        errors=res.errors[:20],
    )


@router.post("/devices", response_model=DeviceRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_iot_device(
    payload: DeviceRegisterRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> DeviceRegisterResponse:
    _require_non_farmer(principal)
    assert_district_in_scope(principal, payload.district_lgd_code)
    await ensure_device_types(db)

    existing = (
        await db.execute(select(IoTDevice).where(IoTDevice.device_code == payload.device_code))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Device '{payload.device_code}' already exists.")

    claim_plain, claim_hash = generate_claim_code()
    expires = datetime.now(timezone.utc) + timedelta(hours=payload.claim_ttl_hours)
    topics = build_default_allowed_topics(
        district_lgd_code=payload.district_lgd_code,
        device_code=payload.device_code,
        device_type_code=payload.device_type_code,
    )

    dev = IoTDevice(
        device_code=payload.device_code,
        device_type_code=payload.device_type_code,
        name=payload.name,
        hardware_class_note=payload.hardware_class_note,
        firmware_version=payload.firmware_version,
        status="provisioned",
        claim_code_hash=claim_hash,
        claim_expires_at=expires,
        allowed_topics_json=topics,
        is_demo=payload.is_demo,
        created_by=principal.user_id,
    )
    db.add(dev)
    await db.flush()

    db.add(
        DeviceInstallation(
            device_id=dev.id,
            station_code=payload.station_code or payload.device_code,
            site_name=payload.site_name or payload.name,
            district_lgd_code=payload.district_lgd_code,
            mandal_lgd_code=payload.mandal_lgd_code,
            village_lgd_code=payload.village_lgd_code,
            canal_id=payload.canal_id,
            reservoir_id=payload.reservoir_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            location={"type": "Point", "coordinates": [payload.longitude, payload.latitude]},
            elevation_masl=payload.elevation_masl,
            measuring_point_height_m=payload.measuring_point_height_m,
            sensor_depth_m=payload.sensor_depth_m,
            aquifer_type=payload.aquifer_type,
            is_demo=payload.is_demo,
        )
    )
    db.add(
        DeviceMaintenanceLog(
            device_id=dev.id,
            action_type="install",
            summary=f"Provisioned {payload.device_code} ({payload.device_type_code})",
            performed_by=principal.user_id,
        )
    )
    await record_audit_event(
        db,
        action="iot.device_registered",
        resource_type="iot_device",
        resource_id=dev.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=payload.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"device_code": dev.device_code, "device_type": dev.device_type_code},
    )
    await db.commit()
    return DeviceRegisterResponse(
        device_id=dev.id,
        device_code=dev.device_code,
        status=dev.status,
        claim_code=claim_plain,
        claim_expires_at=expires,
        allowed_topics=topics,
    )


@router.post("/devices/{device_code}/claim", response_model=DeviceClaimResponse)
async def claim_iot_device(
    device_code: str,
    payload: DeviceClaimRequest,
    db: AsyncSession = Depends(get_db_session),
) -> DeviceClaimResponse:
    """Exchange single-use provisioning claim_code for a scoped per-device bearer token."""
    dev, raw_token = await verify_claim_and_issue_token(
        db,
        device_code=device_code,
        claim_code=payload.claim_code,
        cert_fingerprint=payload.cert_fingerprint_sha256,
    )
    await record_audit_event(
        db,
        action="iot.device_claimed",
        resource_type="iot_device",
        resource_id=dev.id,
        actor_role="device_provisioning",
        outcome="allowed",
        details={"device_code": dev.device_code},
    )
    await db.commit()
    return DeviceClaimResponse(
        device_code=dev.device_code,
        status=dev.status,
        device_token=raw_token,
        allowed_topics=dev.allowed_topics_json or [],
    )


@router.get("/devices")
async def list_iot_devices(
    district_lgd: int | None = Query(default=None),
    device_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)

    stmt = select(IoTDevice, DeviceInstallation).outerjoin(
        DeviceInstallation, DeviceInstallation.device_id == IoTDevice.id
    )
    if device_type:
        stmt = stmt.where(IoTDevice.device_type_code == device_type)
    if status_filter:
        stmt = stmt.where(IoTDevice.status == status_filter)
    pairs = (await db.execute(stmt.order_by(IoTDevice.device_code.asc()))).all()

    filtered = [
        (d, inst)
        for d, inst in pairs
        if inst is None
        or (
            (district_lgd is None or inst.district_lgd_code == district_lgd)
            and principal_has_district_scope(principal, inst.district_lgd_code)
        )
    ]

    codes = [d.device_code for d, _ in filtered]
    latest_map: dict[str, SensorReading] = {}
    if codes:
        sr_rows = list(
            (
                await db.execute(
                    select(SensorReading)
                    .where(SensorReading.sensor_id.in_(codes))
                    .order_by(SensorReading.observed_at.desc())
                    .limit(max(50, len(codes) * 4))
                )
            )
            .scalars()
            .all()
        )
        for sr in sr_rows:
            latest_map.setdefault(sr.sensor_id, sr)

    items: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    counts = {"online": 0, "silent": 0, "faulty": 0, "maintenance": 0, "provisioned": 0, "revoked": 0}

    for d, inst in filtered:
        if d.status == "active":
            counts["online"] += 1
        elif d.status in counts:
            counts[d.status] += 1
        lr = latest_map.get(d.device_code)
        item = DeviceSummaryItem(
            id=d.id,
            device_code=d.device_code,
            device_type_code=d.device_type_code,
            name=d.name,
            status=d.status,
            firmware_version=d.firmware_version,
            district_lgd_code=inst.district_lgd_code if inst else None,
            village_lgd_code=inst.village_lgd_code if inst else None,
            station_code=inst.station_code if inst else None,
            site_name=inst.site_name if inst else None,
            latitude=inst.latitude if inst else None,
            longitude=inst.longitude if inst else None,
            elevation_masl=inst.elevation_masl if inst else None,
            battery_pct=d.battery_pct,
            signal_dbm=d.signal_dbm,
            uptime_pct=d.uptime_pct,
            last_seen_at=d.last_seen_at,
            latest_value=lr.metric_value if lr else None,
            latest_unit=lr.unit if lr else None,
            latest_quality=lr.quality if lr else None,
            is_demo=d.is_demo,
        )
        items.append(item.model_dump(mode="json"))

        if inst is not None:
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [inst.longitude, inst.latitude]},
                    "properties": {
                        "id": d.id,
                        "device_code": d.device_code,
                        "device_type_code": d.device_type_code,
                        "name": d.name,
                        "status": d.status,
                        "latest_value": lr.metric_value if lr else None,
                        "latest_unit": lr.unit if lr else None,
                        "latest_quality": lr.quality if lr else "good",
                        "is_demo": d.is_demo,
                    },
                }
            )

    return {
        "total": len(items),
        "health_summary": counts,
        "devices": items,
        "geojson": {"type": "FeatureCollection", "features": features},
    }


@router.get("/devices/{device_id}")
async def get_iot_device_detail(
    device_id: str,
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    dev = await db.get(IoTDevice, device_id)
    if dev is None:
        dev = (await db.execute(select(IoTDevice).where(IoTDevice.device_code == device_id))).scalar_one_or_none()
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IoT device not found.")

    inst = (await db.execute(select(DeviceInstallation).where(DeviceInstallation.device_id == dev.id))).scalar_one_or_none()
    if inst is not None:
        assert_district_in_scope(principal, inst.district_lgd_code)

    cals = list(
        (await db.execute(select(DeviceCalibration).where(DeviceCalibration.device_id == dev.id).order_by(DeviceCalibration.calibrated_at.desc())))
        .scalars()
        .all()
    )
    maint = list(
        (await db.execute(select(DeviceMaintenanceLog).where(DeviceMaintenanceLog.device_id == dev.id).order_by(DeviceMaintenanceLog.logged_at.desc()).limit(30)))
        .scalars()
        .all()
    )
    readings = list(
        (await db.execute(select(SensorReading).where(SensorReading.sensor_id == dev.device_code).order_by(SensorReading.observed_at.desc()).limit(50)))
        .scalars()
        .all()
    )

    return {
        "device": {
            "id": dev.id,
            "device_code": dev.device_code,
            "device_type_code": dev.device_type_code,
            "name": dev.name,
            "hardware_class_note": dev.hardware_class_note,
            "firmware_version": dev.firmware_version,
            "schema_version": dev.schema_version,
            "status": dev.status,
            "allowed_topics": dev.allowed_topics_json,
            "battery_pct": dev.battery_pct,
            "signal_dbm": dev.signal_dbm,
            "uptime_pct": dev.uptime_pct,
            "last_seen_at": dev.last_seen_at.isoformat() if dev.last_seen_at else None,
            "is_demo": dev.is_demo,
        },
        "installation": {
            "station_code": inst.station_code,
            "site_name": inst.site_name,
            "district_lgd_code": inst.district_lgd_code,
            "village_lgd_code": inst.village_lgd_code,
            "latitude": inst.latitude,
            "longitude": inst.longitude,
            "elevation_masl": inst.elevation_masl,
            "measuring_point_height_m": inst.measuring_point_height_m,
            "sensor_depth_m": inst.sensor_depth_m,
            "aquifer_type": inst.aquifer_type,
        }
        if inst
        else None,
        "calibrations": [
            {
                "id": c.id,
                "metric_type": c.metric_type,
                "slope": c.slope,
                "offset": c.offset,
                "source_reference": c.source_reference,
                "notes": c.notes,
                "calibrated_at": c.calibrated_at.isoformat(),
                "is_active": c.is_active,
            }
            for c in cals
        ],
        "maintenance_logs": [
            {
                "id": m.id,
                "action_type": m.action_type,
                "summary": m.summary,
                "notes": m.notes,
                "logged_at": m.logged_at.isoformat(),
            }
            for m in maint
        ],
        "recent_readings": [
            {
                "id": r.id,
                "metric_type": r.metric_type,
                "raw_value": r.raw_value,
                "corrected_value": r.corrected_value,
                "metric_value": r.metric_value,
                "unit": r.unit,
                "quality": r.quality,
                "quality_reason": r.quality_reason,
                "review_status": r.review_status,
                "is_backfill": r.is_backfill,
                "observed_at": r.observed_at.isoformat(),
                "is_demo": r.is_demo,
            }
            for r in readings
        ],
    }


@router.get("/devices/{device_id}/readings")
async def get_iot_device_readings(
    device_id: str,
    resolution: Literal["raw", "hourly", "daily"] = Query(default="daily"),
    limit: int = Query(default=200, ge=1, le=2000),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    dev = await db.get(IoTDevice, device_id)
    if dev is None:
        dev = (await db.execute(select(IoTDevice).where(IoTDevice.device_code == device_id))).scalar_one_or_none()
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IoT device not found.")
    inst = (await db.execute(select(DeviceInstallation).where(DeviceInstallation.device_id == dev.id))).scalar_one_or_none()
    if inst is not None:
        assert_district_in_scope(principal, inst.district_lgd_code)

    if resolution == "daily":
        rows = list(
            (await db.execute(select(SensorRollupDaily).where(SensorRollupDaily.sensor_id == dev.device_code).order_by(SensorRollupDaily.bucket_date.desc()).limit(limit)))
            .scalars()
            .all()
        )
        return {
            "device_code": dev.device_code,
            "resolution": "daily_rollup",
            "items": [
                {
                    "bucket": r.bucket_date.isoformat(),
                    "metric_type": r.metric_type,
                    "mean_value": r.mean_value,
                    "min_value": r.min_value,
                    "max_value": r.max_value,
                    "sample_count": r.sample_count,
                    "good_count": r.good_count,
                    "suspect_count": r.suspect_count,
                }
                for r in reversed(rows)
            ],
        }

    if resolution == "hourly":
        rows_h = list(
            (await db.execute(select(SensorRollupHourly).where(SensorRollupHourly.sensor_id == dev.device_code).order_by(SensorRollupHourly.bucket_start.desc()).limit(limit)))
            .scalars()
            .all()
        )
        return {
            "device_code": dev.device_code,
            "resolution": "hourly_rollup",
            "items": [
                {
                    "bucket": r.bucket_start.isoformat(),
                    "metric_type": r.metric_type,
                    "mean_value": r.mean_value,
                    "min_value": r.min_value,
                    "max_value": r.max_value,
                    "sample_count": r.sample_count,
                    "good_count": r.good_count,
                    "suspect_count": r.suspect_count,
                }
                for r in reversed(rows_h)
            ],
        }

    raw_rows = list(
        (await db.execute(select(SensorReading).where(SensorReading.sensor_id == dev.device_code).order_by(SensorReading.observed_at.desc()).limit(limit)))
        .scalars()
        .all()
    )
    return {
        "device_code": dev.device_code,
        "resolution": "raw",
        "items": [
            {
                "id": r.id,
                "observed_at": r.observed_at.isoformat(),
                "metric_type": r.metric_type,
                "raw_value": r.raw_value,
                "corrected_value": r.corrected_value,
                "metric_value": r.metric_value,
                "unit": r.unit,
                "quality": r.quality,
                "quality_reason": r.quality_reason,
                "is_backfill": r.is_backfill,
            }
            for r in reversed(raw_rows)
        ],
    }


@router.post("/devices/{device_id}/calibrations", status_code=status.HTTP_201_CREATED)
async def add_device_calibration(
    device_id: str,
    payload: DeviceCalibrationCreateRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    dev = await db.get(IoTDevice, device_id)
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IoT device not found.")
    inst = (await db.execute(select(DeviceInstallation).where(DeviceInstallation.device_id == dev.id))).scalar_one_or_none()
    if inst is not None:
        assert_district_in_scope(principal, inst.district_lgd_code)

    prev = list(
        (await db.execute(select(DeviceCalibration).where(DeviceCalibration.device_id == dev.id, DeviceCalibration.metric_type == payload.metric_type)))
        .scalars()
        .all()
    )
    for p in prev:
        p.is_active = False

    cal = DeviceCalibration(
        device_id=dev.id,
        metric_type=payload.metric_type,
        slope=payload.slope,
        offset=payload.offset,
        curve_json=payload.curve_points,
        source_reference=payload.source_reference,
        notes=payload.notes,
        calibrated_by=principal.user_id,
        is_active=True,
    )
    db.add(cal)
    db.add(
        DeviceMaintenanceLog(
            device_id=dev.id,
            action_type="calibration",
            summary=f"Calibration slope={payload.slope}, offset={payload.offset} ({payload.metric_type})",
            notes=payload.notes,
            performed_by=principal.user_id,
        )
    )
    await db.flush()
    await record_audit_event(
        db,
        action="iot.calibration_updated",
        resource_type="iot_device",
        resource_id=dev.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=inst.district_lgd_code if inst else None,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"metric_type": payload.metric_type, "slope": payload.slope, "offset": payload.offset},
    )
    await db.commit()
    return {"id": cal.id, "device_code": dev.device_code, "slope": cal.slope, "offset": cal.offset, "is_active": True}


@router.patch("/devices/{device_id}/status")
async def update_device_status(
    device_id: str,
    payload: DeviceStatusUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Update operational status or revoke compromised hardware credentials (strictly audited)."""
    _require_non_farmer(principal)
    if principal.role not in {RoleId.WATER_ADMIN, RoleId.SUPER_ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only water_admin or super_admin may alter device maintenance or revocation state.",
        )
    dev = await db.get(IoTDevice, device_id)
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IoT device not found.")
    inst = (await db.execute(select(DeviceInstallation).where(DeviceInstallation.device_id == dev.id))).scalar_one_or_none()
    if inst is not None:
        assert_district_in_scope(principal, inst.district_lgd_code)

    old_status = dev.status
    dev.status = payload.status
    if payload.status == "revoked":
        dev.revoked_at = datetime.now(timezone.utc)
        action_t = "revoke"
    elif payload.status == "maintenance":
        action_t = "maintenance_start"
    else:
        action_t = "maintenance_end" if old_status == "maintenance" else "inspect"

    db.add(
        DeviceMaintenanceLog(
            device_id=dev.id,
            action_type=action_t,
            summary=payload.summary,
            notes=payload.notes,
            performed_by=principal.user_id,
        )
    )
    await record_audit_event(
        db,
        action="iot.device_status_changed",
        resource_type="iot_device",
        resource_id=dev.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=inst.district_lgd_code if inst else None,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": old_status, "after": payload.status, "summary": payload.summary},
    )
    await db.commit()
    return {"id": dev.id, "device_code": dev.device_code, "status": dev.status}


@router.get("/qc-queue")
async def list_qc_review_queue(
    quality_filter: Literal["suspect", "bad", "all"] = Query(default="suspect"),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _require_non_farmer(principal)
    stmt = select(SensorReading)
    if quality_filter == "all":
        stmt = stmt.where(SensorReading.quality.in_(["suspect", "bad", "calibrating"]))
    else:
        stmt = stmt.where(SensorReading.quality == quality_filter)
    rows = list((await db.execute(stmt.order_by(SensorReading.observed_at.desc()).limit(limit))).scalars().all())
    return [
        {
            "id": r.id,
            "sensor_id": r.sensor_id,
            "metric_type": r.metric_type,
            "raw_value": r.raw_value,
            "corrected_value": r.corrected_value,
            "metric_value": r.metric_value,
            "unit": r.unit,
            "quality": r.quality,
            "quality_reason": r.quality_reason,
            "review_status": r.review_status,
            "review_notes": r.review_notes,
            "observed_at": r.observed_at.isoformat(),
            "is_demo": r.is_demo,
        }
        for r in rows
    ]


@router.post("/readings/{reading_id}/review")
async def review_suspect_reading(
    reading_id: str,
    payload: ReadingQCReviewRequest,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if principal.role not in {RoleId.WATER_ADMIN, RoleId.ANALYST, RoleId.SUPER_ADMIN}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Auditors have read-only QC access.")
    sr = await db.get(SensorReading, reading_id)
    if sr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor reading not found.")

    before = {"quality": sr.quality, "review_status": sr.review_status}
    if payload.action == "accept":
        sr.review_status = "accepted"
        sr.quality = "good"
    elif payload.action == "reject":
        sr.review_status = "rejected"
        sr.quality = "bad"
    else:
        sr.review_status = "annotated"

    sr.reviewed_by = principal.user_id
    sr.reviewed_at = datetime.now(timezone.utc)
    sr.review_notes = payload.notes

    await record_audit_event(
        db,
        action="iot.reading_qc_reviewed",
        resource_type="sensor_reading",
        resource_id=sr.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": {"quality": sr.quality, "review_status": sr.review_status}, "notes": payload.notes},
    )
    await db.commit()
    return {"id": sr.id, "quality": sr.quality, "review_status": sr.review_status, "review_notes": sr.review_notes}


@router.get("/dead-letters")
async def list_dead_letters(
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _require_non_farmer(principal)
    rows = list(
        (await db.execute(select(SensorDeadLetter).order_by(SensorDeadLetter.received_at.desc()).limit(limit)))
        .scalars()
        .all()
    )
    return [
        {
            "id": d.id,
            "device_code": d.device_code,
            "topic": d.topic,
            "error_code": d.error_code,
            "error_detail": d.error_detail,
            "received_at": d.received_at.isoformat(),
        }
        for d in rows
    ]


@router.get("/export")
async def export_station_data(
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    device_code: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    principal: Principal = Depends(require_permission(Permission.REPORTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    """Export station telemetry with quality flags, calibration raw vs corrected, and provenance."""
    _require_non_farmer(principal)
    stmt = select(SensorReading)
    if device_code:
        stmt = stmt.where(SensorReading.sensor_id == device_code)
    rows = list((await db.execute(stmt.order_by(SensorReading.observed_at.desc()).limit(limit))).scalars().all())

    headers_row = [
        "sensor_id",
        "observed_at",
        "metric_type",
        "raw_value",
        "corrected_value",
        "unit",
        "quality_flag",
        "quality_reason",
        "review_status",
        "source",
        "is_demo",
    ]
    data_rows = [
        [
            r.sensor_id,
            r.observed_at.isoformat(),
            r.metric_type,
            r.raw_value if r.raw_value is not None else r.metric_value,
            r.corrected_value if r.corrected_value is not None else r.metric_value,
            r.unit,
            r.quality,
            r.quality_reason or "",
            r.review_status,
            r.source,
            str(r.is_demo),
        ]
        for r in rows
    ]

    if format == "xlsx":
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "IoT_Telemetry_Export"
        ws.append(["# Q-WATER AP Station Data Export (Quality flags & raw values preserved)"])
        ws.append(headers_row)
        for dr in data_rows:
            ws.append(dr)
        buf = io.BytesIO()
        wb.save(buf)
        return Response(
            content=buf.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="qwater-iot-telemetry.xlsx"'},
        )

    sbuf = io.StringIO()
    writer = csv.writer(sbuf)
    writer.writerow(headers_row)
    writer.writerows(data_rows)
    return Response(
        content=sbuf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="qwater-iot-telemetry.csv"'},
    )
