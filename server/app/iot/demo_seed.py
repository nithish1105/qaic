"""Deterministic demo IoT sensor network & hydrogeological parameter seeder (all flagged is_demo=true)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from random import Random
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.iot.ingestion import ingest_telemetry_batch
from app.iot.security import (
    build_default_allowed_topics,
    ensure_device_types,
    hash_secret_token,
)
from app.models.admin import AlertRule
from app.models.network import Canal, CommandArea, Reservoir
from app.models.regions import Village
from app.models.iot import (
    AquiferParameter,
    DeviceCalibration,
    DeviceInstallation,
    DeviceMaintenanceLog,
    GroundwaterStressThreshold,
    IoTDevice,
)

DEMO_SIMULATOR_DEFAULT_TOKEN = "qwdev_demo_simulator_local_token_2026"

DEFAULT_STRESS_THRESHOLDS: list[tuple[str, float, float | None, float, str]] = [
    ("safe", 0.0, 8.0, -0.05, "CGWB GEC-2015 Indicative Depth (<8m bgl, non-declining)"),
    ("semi_critical", 8.0, 12.0, 0.05, "CGWB GEC-2015 Semi-Critical (8-12m or mild decline)"),
    ("critical", 12.0, 16.0, 0.15, "CGWB GEC-2015 Critical (12-16m or >=0.15m/yr decline)"),
    ("over_exploited", 16.0, None, 0.30, "CGWB GEC-2015 Over-Exploited (>16m or >0.30m/yr decline)"),
]

DEFAULT_IOT_ALERT_RULES: list[tuple[str, str, str, float, str, list[str]]] = [
    ("ALERT-GW-FALL", "Groundwater Falling Faster Than 0.5m/7d", "gw_rapid_fall", 0.5, "critical", ["water_admin", "analyst"]),
    ("ALERT-CANAL-LOW", "Canal Flow Below 50% Expected Delivery", "canal_low_flow", 50.0, "warning", ["water_admin", "analyst"]),
    ("ALERT-SOIL-LOW", "Soil Moisture Critically Low (< 22%)", "soil_moisture_critical", 22.0, "warning", ["water_admin", "analyst"]),
    ("ALERT-RAIN-DISAGREE", "Rain Gauge vs Gridded Disagreement (>25mm)", "rain_gauge_disagreement", 25.0, "info", ["analyst"]),
    ("ALERT-DEV-SILENT", "IoT Sensor Silent (> 24 Hours)", "device_silent", 24.0, "critical", ["water_admin", "super_admin"]),
]


@dataclass(frozen=True)
class DemoIoTSeedResult:
    devices_created: int
    readings_ingested: int
    suspect_count: int
    silent_devices: int
    parameters_seeded: int
    is_demo: bool = True


async def ensure_groundwater_defaults(db: AsyncSession, *, district_lgd: int = 510) -> int:
    """Seed configurable CGWB-inspired groundwater stress thresholds, IoT alert rules, and demo aquifer params."""
    for cat, min_d, max_d, min_dec, note in DEFAULT_STRESS_THRESHOLDS:
        if await db.get(GroundwaterStressThreshold, cat) is None:
            db.add(
                GroundwaterStressThreshold(
                    category=cat,
                    min_depth_m=min_d,
                    max_depth_m=max_d,
                    min_decline_m_year=min_dec,
                    source_note=note,
                )
            )

    for code, name, rtype, thresh, sev, roles in DEFAULT_IOT_ALERT_RULES:
        existing_rule = (await db.execute(select(AlertRule).where(AlertRule.code == code))).scalar_one_or_none()
        if existing_rule is None:
            db.add(
                AlertRule(
                    code=code,
                    name=name,
                    rule_type=rtype,
                    threshold_value=thresh,
                    severity=sev,
                    notify_roles_json=roles,
                )
            )

    added_params = 0
    existing_aq = (
        await db.execute(
            select(AquiferParameter).where(AquiferParameter.district_lgd_code == district_lgd)
        )
    ).scalars().first()
    if existing_aq is None:
        ca = (await db.execute(select(CommandArea).limit(1))).scalar_one_or_none()
        db.add(
            AquiferParameter(
                district_lgd_code=district_lgd,
                command_area_id=ca.id if ca else None,
                aquifer_unit="Krishna Delta Alluvial Aquifer (Demo)",
                specific_yield=0.14,
                specific_yield_uncertainty=0.03,
                specific_yield_confidence="medium",
                aquifer_area_ha=12500.0,
                area_uncertainty_pct=12.0,
                area_confidence="medium",
                recession_rate_m_day=0.008,
                canal_seepage_recharge_fraction=0.35,
                source_reference="CGWB GEC-2015 Alluvial Specific Yield Range 0.11-0.17 (Demo Placeholder)",
                quality="estimated",
                is_demo=True,
            )
        )
        added_params += 1
    await db.flush()
    return added_params


async def seed_demo_iot_and_groundwater(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    days_history: int = 90,
    seed: int = 42,
) -> DemoIoTSeedResult:
    """Seed an end-to-end demo IoT sensor network with fault scenarios and groundwater rollups."""
    await ensure_device_types(db)
    params_seeded = await ensure_groundwater_defaults(db, district_lgd=region_lgd)

    existing_sim = (
        await db.execute(select(IoTDevice).where(IoTDevice.device_code == "SIM-PZ-KRS-01"))
    ).scalar_one_or_none()
    if existing_sim is not None:
        devs = list((await db.execute(select(IoTDevice).where(IoTDevice.is_demo.is_(True)))).scalars().all())
        return DemoIoTSeedResult(
            devices_created=len(devs),
            readings_ingested=0,
            suspect_count=0,
            silent_devices=sum(1 for d in devs if d.status == "silent"),
            parameters_seeded=params_seeded,
        )

    rng = Random(seed)
    now = datetime.now(timezone.utc)

    # Locate candidate real villages & infrastructure inside region_lgd
    villages = list(
        (
            await db.execute(
                select(Village)
                .where(Village.district_lgd_code == region_lgd)
                .order_by(Village.lgd_code.asc())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )
    if not villages:
        villages = list((await db.execute(select(Village).order_by(Village.lgd_code.asc()).limit(6))).scalars().all())

    demo_farmer_v = await db.get(Village, 589072)
    if demo_farmer_v is not None:
        villages = [demo_farmer_v] + [v for v in villages if v.lgd_code != 589072]

    canals = list((await db.execute(select(Canal).limit(4))).scalars().all())
    reservoirs = list((await db.execute(select(Reservoir).limit(2))).scalars().all())
    command_areas = list((await db.execute(select(CommandArea).limit(2))).scalars().all())

    def _v(idx: int) -> Village:
        return villages[idx % len(villages)]

    def _coords(v: Village, dlon: float = 0.0, dlat: float = 0.0) -> tuple[float, float]:
        if isinstance(v.centroid, dict) and isinstance(v.centroid.get("coordinates"), list):
            c = v.centroid["coordinates"]
            return float(c[0]) + dlon, float(c[1]) + dlat
        return 80.62 + dlon, 16.51 + dlat

    tok_hash = hash_secret_token(DEMO_SIMULATOR_DEFAULT_TOKEN)

    device_specs: list[dict[str, Any]] = [
        {
            "code": "SIM-GW-KRS-01",
            "type": "iot_gateway",
            "name": "Krishna Central LoRaWAN Solar Gateway",
            "status": "active",
            "v": _v(0),
            "dlon": 0.01,
            "dlat": 0.01,
            "elev": 22.0,
            "mp": 1.2,
            "depth": None,
            "bat": 94.0,
            "sig": -68.0,
            "last_seen_delta_h": 0.2,
        },
        {
            "code": "SIM-PZ-KRS-01",
            "type": "piezometer_dwlr",
            "name": f"{_v(0).name_en} Community Piezometer DWLR",
            "status": "active",
            "v": _v(0),
            "dlon": 0.0,
            "dlat": 0.0,
            "elev": 18.5,
            "mp": 0.6,
            "depth": 35.0,
            "bat": 89.0,
            "sig": -78.0,
            "last_seen_delta_h": 0.5,
        },
        {
            "code": "SIM-PZ-KRS-02",
            "type": "piezometer_dwlr",
            "name": f"{_v(1).name_en} Canal-Adjacent Piezometer",
            "status": "active",
            "v": _v(1),
            "dlon": 0.04,
            "dlat": -0.02,
            "elev": 20.2,
            "mp": 0.5,
            "depth": 30.0,
            "bat": 84.0,
            "sig": -82.0,
            "last_seen_delta_h": 0.8,
        },
        {
            "code": "SIM-PZ-KRS-03",
            "type": "piezometer_dwlr",
            "name": f"{_v(2).name_en} Upland Borehole DWLR",
            "status": "active",
            "v": _v(2),
            "dlon": -0.05,
            "dlat": 0.04,
            "elev": 29.0,
            "mp": 0.6,
            "depth": 45.0,
            "bat": 79.0,
            "sig": -86.0,
            "last_seen_delta_h": 1.0,
        },
        {
            "code": "SIM-PZ-KRS-FAULT",
            "type": "piezometer_dwlr",
            "name": f"{_v(3).name_en} Piezometer (Simulated Drift/Flatline Fault)",
            "status": "faulty",
            "v": _v(3),
            "dlon": 0.07,
            "dlat": 0.03,
            "elev": 21.0,
            "mp": 0.5,
            "depth": 32.0,
            "bat": 41.0,
            "sig": -102.0,
            "last_seen_delta_h": 1.5,
        },
        {
            "code": "SIM-SMS-KRS-01",
            "type": "soil_moisture_sensor",
            "name": f"{_v(0).name_en} Root-Zone Soil Moisture Probe",
            "status": "active",
            "v": _v(0),
            "dlon": 0.008,
            "dlat": -0.006,
            "elev": 18.0,
            "mp": 0.2,
            "depth": 1.0,
            "bat": 77.0,
            "sig": -84.0,
            "last_seen_delta_h": 0.4,
        },
        {
            "code": "SIM-SMS-KRS-02",
            "type": "soil_moisture_sensor",
            "name": f"{_v(2).name_en} Tail-Reach Dry Plot Soil Probe",
            "status": "active",
            "v": _v(2),
            "dlon": -0.03,
            "dlat": 0.02,
            "elev": 25.0,
            "mp": 0.2,
            "depth": 1.0,
            "bat": 73.0,
            "sig": -89.0,
            "last_seen_delta_h": 0.7,
        },
        {
            "code": "SIM-SMS-KRS-SILENT",
            "type": "soil_moisture_sensor",
            "name": f"{_v(3).name_en} Offline Soil Node (Silent Fault)",
            "status": "silent",
            "v": _v(3),
            "dlon": 0.06,
            "dlat": -0.02,
            "elev": 19.0,
            "mp": 0.2,
            "depth": 1.0,
            "bat": 12.0,
            "sig": -115.0,
            "last_seen_delta_h": 38.0,
        },
        {
            "code": "SIM-CFM-KRS-HEAD",
            "type": "canal_flow_meter",
            "name": "Main Canal Headworks Ultrasonic Meter",
            "status": "active",
            "v": _v(0),
            "canal": canals[0] if canals else None,
            "dlon": -0.02,
            "dlat": 0.015,
            "elev": 24.5,
            "mp": 2.0,
            "depth": 4.0,
            "bat": 95.0,
            "sig": -71.0,
            "last_seen_delta_h": 0.3,
        },
        {
            "code": "SIM-CFM-KRS-TAIL",
            "type": "canal_flow_meter",
            "name": "Distributary D4 Tail-Reach Flow Meter",
            "status": "active",
            "v": _v(2),
            "canal": canals[1] if len(canals) > 1 else (canals[0] if canals else None),
            "dlon": 0.05,
            "dlat": -0.03,
            "elev": 17.0,
            "mp": 1.5,
            "depth": 3.0,
            "bat": 90.0,
            "sig": -79.0,
            "last_seen_delta_h": 0.5,
        },
        {
            "code": "SIM-RG-KRS-01",
            "type": "rain_gauge",
            "name": f"{_v(1).name_en} AWS Rain Gauge",
            "status": "active",
            "v": _v(1),
            "dlon": 0.025,
            "dlat": 0.025,
            "elev": 19.5,
            "mp": 1.0,
            "depth": None,
            "bat": 92.0,
            "sig": -75.0,
            "last_seen_delta_h": 0.6,
        },
        {
            "code": "SIM-SWL-PRK-01",
            "type": "surface_water_level_sensor",
            "name": "Prakasam Barrage Radar Water-Level Sensor",
            "status": "active",
            "v": _v(0),
            "reservoir": reservoirs[0] if reservoirs else None,
            "dlon": -0.04,
            "dlat": -0.01,
            "elev": 14.0,
            "mp": 0.0,
            "depth": None,
            "bat": 98.0,
            "sig": -65.0,
            "last_seen_delta_h": 0.2,
        },
    ]

    created_devices: dict[str, IoTDevice] = {}
    for spec in device_specs:
        v = spec["v"]
        lon, lat = _coords(v, spec["dlon"], spec["dlat"])
        seen_at = now - timedelta(hours=float(spec["last_seen_delta_h"]))
        dev = IoTDevice(
            device_code=spec["code"],
            device_type_code=spec["type"],
            name=spec["name"],
            firmware_version="2.4.1",
            schema_version="1.0",
            status=spec["status"],
            auth_token_hash=tok_hash,
            allowed_topics_json=build_default_allowed_topics(
                district_lgd_code=v.district_lgd_code,
                device_code=spec["code"],
                device_type_code=spec["type"],
            ),
            last_sequence_no=500,
            last_seen_at=seen_at,
            battery_pct=spec["bat"],
            signal_dbm=spec["sig"],
            uptime_pct=99.2 if spec["status"] == "active" else 74.0,
            is_demo=True,
        )
        db.add(dev)
        await db.flush()
        created_devices[spec["code"]] = dev

        canal_obj = spec.get("canal")
        res_obj = spec.get("reservoir")
        db.add(
            DeviceInstallation(
                device_id=dev.id,
                station_code=spec["code"],
                site_name=spec["name"],
                district_lgd_code=v.district_lgd_code,
                mandal_lgd_code=v.mandal_lgd_code,
                village_lgd_code=v.lgd_code,
                canal_id=canal_obj.id if canal_obj is not None else None,
                reservoir_id=res_obj.id if res_obj is not None else None,
                command_area_id=command_areas[0].id if command_areas else None,
                latitude=round(lat, 5),
                longitude=round(lon, 5),
                location={"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                elevation_masl=spec["elev"],
                measuring_point_height_m=spec["mp"],
                sensor_depth_m=spec["depth"],
                aquifer_type="Deltaic Alluvium" if "PZ" in spec["code"] else None,
                installed_at=now - timedelta(days=180),
                is_active=True,
                is_demo=True,
            )
        )
        db.add(
            DeviceMaintenanceLog(
                device_id=dev.id,
                action_type="install",
                summary=f"Commissioned {spec['name']} (Demo fixture)",
                notes="Datum surveyed and sensor initialized against local telemetry simulator.",
                logged_at=now - timedelta(days=180),
            )
        )

    # Calibrations on primary piezometer & fault sensor
    db.add(
        DeviceCalibration(
            device_id=created_devices["SIM-PZ-KRS-01"].id,
            metric_type="depth_to_water_m",
            slope=1.0,
            offset=-0.04,
            source_reference="Pre-Monsoon Steel Dipper Tape Check (Demo)",
            notes="-4cm barometric zero offset adjustment.",
            calibrated_at=now - timedelta(days=45),
            valid_until=now + timedelta(days=140),
            is_active=True,
        )
    )
    await db.flush()

    # Generate 90-day daily + recent hourly telemetry covering Pre-Monsoon (May baseline) -> Monsoon recovery -> Current drawdown
    frames: list[dict[str, Any]] = []
    seq = 1
    for d_off in range(days_history, -1, -1):
        ts = (now - timedelta(days=d_off)).replace(hour=6, minute=0, second=0, microsecond=0)
        frac = (days_history - d_off) / max(1, days_history)
        seasonal_recovery = 1.8 * math.sin(math.pi * frac)  # deeper early, recovers mid-season

        # SIM-PZ-KRS-01: net gentle rise from ~9.2m down to ~7.5m (level UP!)
        pz1_val = round(9.2 - 1.65 * frac - 0.35 * math.sin(frac * 3.0) + rng.uniform(-0.04, 0.04), 3)
        frames.append(
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": "SIM-PZ-KRS-01",
                "observed_at": ts.isoformat(),
                "sequence_no": seq,
                "is_demo": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": pz1_val, "unit": "m"}],
            }
        )
        seq += 1

        # SIM-PZ-KRS-02: healthy canal-seepage-fed well (~6.8m -> ~5.9m)
        pz2_val = round(6.8 - 0.9 * frac + rng.uniform(-0.05, 0.05), 3)
        frames.append(
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": "SIM-PZ-KRS-02",
                "observed_at": ts.isoformat(),
                "sequence_no": seq,
                "is_demo": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": pz2_val, "unit": "m"}],
            }
        )
        seq += 1

        # SIM-PZ-KRS-03: upland intensive pumping well declining faster (~13.2m -> ~15.8m) -> rapid fall near end!
        rapid_extra = 0.85 if d_off <= 6 else 0.0
        pz3_val = round(13.2 + 1.8 * frac + rapid_extra + rng.uniform(-0.04, 0.04), 3)
        frames.append(
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": "SIM-PZ-KRS-03",
                "observed_at": ts.isoformat(),
                "sequence_no": seq,
                "is_demo": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": pz3_val, "unit": "m"}],
            }
        )
        seq += 1

        # SIM-PZ-KRS-FAULT: drifts sharply + flatlines at 19.45m on last 8 days -> triggers suspect QC
        pz_fault_val = 19.45 if d_off <= 8 else round(11.0 + (8.0 * frac) + rng.uniform(-0.08, 0.08), 3)
        frames.append(
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": "SIM-PZ-KRS-FAULT",
                "observed_at": ts.isoformat(),
                "sequence_no": seq,
                "is_demo": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": pz_fault_val, "unit": "m"}],
            }
        )
        seq += 1

        # Rain & Canal & Soil (recent 30 days + every 3rd day prior for speed)
        if d_off <= 30 or d_off % 3 == 0:
            rain_mm = round(max(0.0, 22.0 * math.sin(frac * 4.5) + rng.uniform(-8.0, 14.0)), 1)
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "1.5.1",
                    "device_code": "SIM-RG-KRS-01",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "rainfall_mm", "value": rain_mm, "unit": "mm"}],
                }
            )
            seq += 1

            # Head canal vs tail canal (low delivery near tail triggers alert)
            q_head = round(420.0 + 40.0 * math.sin(frac * 6.0) + rng.uniform(-10.0, 10.0), 1)
            q_tail = round(48.0 if d_off <= 3 else (120.0 + rng.uniform(-8.0, 8.0)), 1)
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "3.0.2",
                    "device_code": "SIM-CFM-KRS-HEAD",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "canal_flow_cusecs", "value": q_head, "unit": "cusecs"}],
                }
            )
            seq += 1
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "3.0.2",
                    "device_code": "SIM-CFM-KRS-TAIL",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "canal_flow_cusecs", "value": q_tail, "unit": "cusecs"}],
                }
            )
            seq += 1

            sm1 = round(34.0 + 4.0 * math.cos(frac * 5.0) + rng.uniform(-1.2, 1.2), 1)  # moderate moisture (~30-38%)
            sm2 = round(16.5 + rng.uniform(-1.0, 1.0), 1)  # critically dry tail plot (<22%)
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "1.8.0",
                    "device_code": "SIM-SMS-KRS-01",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "soil_moisture_pct", "value": sm1, "unit": "%"}],
                }
            )
            seq += 1
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "1.8.0",
                    "device_code": "SIM-SMS-KRS-02",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "soil_moisture_pct", "value": sm2, "unit": "%"}],
                }
            )
            seq += 1

            swl = round(16.4 + 0.3 * seasonal_recovery + rng.uniform(-0.05, 0.05), 2)
            frames.append(
                {
                    "schema_version": "1.0",
                    "firmware_version": "2.2.0",
                    "device_code": "SIM-SWL-PRK-01",
                    "observed_at": ts.isoformat(),
                    "sequence_no": seq,
                    "is_demo": True,
                    "measurements": [{"metric_type": "surface_water_level_m", "value": swl, "unit": "m"}],
                }
            )
            seq += 1

    # Also emit Pre-Monsoon May baseline reading (180 days ago) so seasonal Pre vs Post Monsoon delta is vivid
    may_ts = (now - timedelta(days=185)).replace(hour=6, minute=0, second=0, microsecond=0)
    for code, may_d in (
        ("SIM-PZ-KRS-01", 9.65),
        ("SIM-PZ-KRS-02", 7.35),
        ("SIM-PZ-KRS-03", 12.15),
    ):
        frames.append(
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": code,
                "observed_at": may_ts.isoformat(),
                "sequence_no": seq,
                "is_demo": True,
                "is_backfill": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": may_d, "unit": "m"}],
            }
        )
        seq += 1

    # Restore exact status for faulted & silent demo nodes after ingestion
    res = await ingest_telemetry_batch(db, frames=frames, enforce_auth=False)
    created_devices["SIM-PZ-KRS-FAULT"].status = "faulty"
    created_devices["SIM-SMS-KRS-SILENT"].status = "silent"
    created_devices["SIM-SMS-KRS-SILENT"].last_seen_at = now - timedelta(hours=38)
    await db.commit()

    return DemoIoTSeedResult(
        devices_created=len(created_devices),
        readings_ingested=res.accepted,
        suspect_count=res.quality_counts.get("suspect", 0),
        silent_devices=1,
        parameters_seeded=params_seeded,
        is_demo=True,
    )
