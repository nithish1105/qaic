"""IoT device credentials, one-time claim codes, topic ACL enforcement, and revocation."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.iot import DeviceInstallation, DeviceType, IoTDevice
from app.services.rate_limit import enforce_rate_limit

DEFAULT_DEVICE_TYPES: list[dict[str, Any]] = [
    {
        "code": "piezometer_dwlr",
        "name": "Piezometer + Digital Water Level Recorder (DWLR)",
        "category": "groundwater",
        "supported_metrics_json": ["depth_to_water_m", "water_temp_c"],
        "physical_bounds_json": {
            "depth_to_water_m": {"min": 0.0, "max": 120.0, "unit": "m"},
            "water_temp_c": {"min": 5.0, "max": 55.0, "unit": "C"},
        },
        "expected_cadence_seconds": 3600,
        "firmware_min_version": "1.0.0",
        "description": "Submersible vented/absolute pressure transducer logging groundwater depth & temperature.",
    },
    {
        "code": "canal_flow_meter",
        "name": "Ultrasonic / Radar Canal Flow Meter",
        "category": "canal",
        "supported_metrics_json": ["canal_flow_cusecs", "water_level_m", "gate_opening_pct"],
        "physical_bounds_json": {
            "canal_flow_cusecs": {"min": 0.0, "max": 250000.0, "unit": "cusecs"},
            "water_level_m": {"min": 0.0, "max": 30.0, "unit": "m"},
            "gate_opening_pct": {"min": 0.0, "max": 100.0, "unit": "%"},
        },
        "expected_cadence_seconds": 900,
        "firmware_min_version": "1.0.0",
        "description": "Open-channel stage and discharge RTU for main canals and distributary heads.",
    },
    {
        "code": "soil_moisture_sensor",
        "name": "Multi-Depth Soil Moisture & EC Probe",
        "category": "soil",
        "supported_metrics_json": ["soil_moisture_pct", "soil_ec_ds_m"],
        "physical_bounds_json": {
            "soil_moisture_pct": {"min": 0.0, "max": 100.0, "unit": "%"},
            "soil_ec_ds_m": {"min": 0.0, "max": 25.0, "unit": "dS/m"},
        },
        "expected_cadence_seconds": 3600,
        "firmware_min_version": "1.0.0",
        "description": "FDR/capacitance root-zone volumetric water content and salinity probe.",
    },
    {
        "code": "rain_gauge",
        "name": "Automatic Tipping-Bucket Rain Gauge",
        "category": "rainfall",
        "supported_metrics_json": ["rainfall_mm"],
        "physical_bounds_json": {
            "rainfall_mm": {"min": 0.0, "max": 450.0, "unit": "mm"},
        },
        "expected_cadence_seconds": 3600,
        "firmware_min_version": "1.0.0",
        "description": "Hourly precipitation accumulation gauge calibrated to IMD/APSAC norms.",
    },
    {
        "code": "surface_water_level_sensor",
        "name": "Non-Contact Radar Surface Water-Level Sensor",
        "category": "surface",
        "supported_metrics_json": ["surface_water_level_m", "water_level_m"],
        "physical_bounds_json": {
            "surface_water_level_m": {"min": 0.0, "max": 150.0, "unit": "m"},
            "water_level_m": {"min": 0.0, "max": 150.0, "unit": "m"},
        },
        "expected_cadence_seconds": 900,
        "firmware_min_version": "1.0.0",
        "description": "Barrage/reservoir non-contact stage sensor referenced against GTS MSL.",
    },
    {
        "code": "iot_gateway",
        "name": "Solar LoRaWAN / Cellular IoT Gateway",
        "category": "gateway",
        "supported_metrics_json": ["gateway_uptime_pct", "queued_frames"],
        "physical_bounds_json": {
            "gateway_uptime_pct": {"min": 0.0, "max": 100.0, "unit": "%"},
            "queued_frames": {"min": 0.0, "max": 100000.0, "unit": "count"},
        },
        "expected_cadence_seconds": 1800,
        "firmware_min_version": "1.0.0",
        "description": "Edge aggregator relaying signed/buffered sensor batches via MQTTS or HTTP fallback.",
    },
]


def hash_secret_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_claim_code() -> tuple[str, str]:
    plain = f"QWCLAIM-{secrets.token_urlsafe(12)}"
    return plain, hash_secret_token(plain)


def generate_device_token() -> tuple[str, str]:
    plain = f"qwdev_{secrets.token_urlsafe(24)}"
    return plain, hash_secret_token(plain)


async def ensure_device_types(db: AsyncSession) -> list[DeviceType]:
    existing = {d.code: d for d in (await db.execute(select(DeviceType))).scalars().all()}
    for spec in DEFAULT_DEVICE_TYPES:
        if spec["code"] not in existing:
            db.add(DeviceType(**spec))
    await db.flush()
    return list((await db.execute(select(DeviceType).order_by(DeviceType.code.asc()))).scalars().all())


def build_default_allowed_topics(*, district_lgd_code: int, device_code: str, device_type_code: str) -> list[str]:
    base = [
        f"qwater/ap/{district_lgd_code}/devices/{device_code}/telemetry",
        f"qwater/ap/{district_lgd_code}/devices/{device_code}/health",
    ]
    if device_type_code == "iot_gateway":
        base.append(f"qwater/ap/{district_lgd_code}/gateways/{device_code}/batch")
    return base


def topic_is_authorized(topic: str | None, *, allowed_topics: list[str], device_code: str) -> bool:
    if not topic:
        return True  # HTTP ingestion fallback may omit topic
    if not allowed_topics:
        return f"/devices/{device_code}/" in topic or f"/gateways/{device_code}/" in topic
    for pat in allowed_topics:
        if pat.endswith("#") and topic.startswith(pat[:-1]):
            return True
        if topic == pat:
            return True
    return False


async def authenticate_device(
    db: AsyncSession,
    *,
    device_code: str,
    auth_token: str | None,
    cert_fingerprint: str | None = None,
    topic: str | None = None,
    redis_client: Any = None,
    enforce_rate: bool = True,
) -> tuple[IoTDevice, DeviceInstallation | None]:
    """Verify per-device token or X.509 cert fingerprint, revocation status, topic ACL & rate limit."""
    dev = (await db.execute(select(IoTDevice).where(IoTDevice.device_code == device_code))).scalar_one_or_none()
    if dev is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Unknown IoT device '{device_code}'.")
    if dev.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Credentials for device '{device_code}' have been revoked.",
        )

    token_ok = False
    if auth_token and dev.auth_token_hash:
        token_ok = hmac.compare_digest(hash_secret_token(auth_token), dev.auth_token_hash)

    cert_ok = False
    if cert_fingerprint and dev.cert_fingerprint_sha256:
        cert_ok = hmac.compare_digest(cert_fingerprint.lower().strip(), dev.cert_fingerprint_sha256.lower().strip())

    if not token_ok and not cert_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or missing credentials for device '{device_code}'.",
        )

    if not topic_is_authorized(topic, allowed_topics=dev.allowed_topics_json or [], device_code=dev.device_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Topic '{topic}' violates topic ACL for device '{device_code}'.",
        )

    if enforce_rate and redis_client is not None:
        limit = 1200 if dev.device_type_code == "iot_gateway" else 240
        await enforce_rate_limit(redis_client, bucket=f"iot:{dev.device_code}", max_requests=limit, window_seconds=60)

    inst = (
        await db.execute(select(DeviceInstallation).where(DeviceInstallation.device_id == dev.id))
    ).scalar_one_or_none()
    return dev, inst


async def verify_claim_and_issue_token(
    db: AsyncSession,
    *,
    device_code: str,
    claim_code: str,
    cert_fingerprint: str | None = None,
) -> tuple[IoTDevice, str]:
    """Consume single-use claim code and issue per-device credential token."""
    dev = (await db.execute(select(IoTDevice).where(IoTDevice.device_code == device_code))).scalar_one_or_none()
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_code}' not found.")
    if dev.status == "revoked":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Revoked device cannot be claimed.")
    if not dev.claim_code_hash:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Claim code already consumed or not provisioned.")
    now = datetime.now(timezone.utc)
    if dev.claim_expires_at is not None:
        exp = dev.claim_expires_at if dev.claim_expires_at.tzinfo else dev.claim_expires_at.replace(tzinfo=timezone.utc)
        if now > exp:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="One-time claim code expired.")

    if not hmac.compare_digest(hash_secret_token(claim_code.strip()), dev.claim_code_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid device claim code.")

    raw_token, token_hash = generate_device_token()
    dev.auth_token_hash = token_hash
    dev.claim_code_hash = None  # strictly single-use
    dev.claim_expires_at = None
    if cert_fingerprint:
        dev.cert_fingerprint_sha256 = cert_fingerprint.lower().strip()
    dev.status = "active"
    await db.flush()
    return dev, raw_token
