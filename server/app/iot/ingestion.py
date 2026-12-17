"""High-throughput IoT ingestion pipeline with security checks, calibration, QC, rollups & dead-lettering."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.iot.quality import (
    assess_reading_quality,
    validate_timestamp_sanity,
)
from app.iot.security import authenticate_device, hash_secret_token, topic_is_authorized
from app.models.iot import (
    DeviceCalibration,
    DeviceInstallation,
    DeviceType,
    IoTDevice,
    SensorDeadLetter,
    SensorRollupDaily,
    SensorRollupHourly,
)
from app.models.timeseries import (
    CanalObservation,
    GroundwaterObservation,
    IngestionRun,
    RainfallObservation,
    SensorReading,
)
from app.services.rate_limit import enforce_rate_limit


@dataclass
class IngestBatchResult:
    accepted: int = 0
    duplicates: int = 0
    dead_lettered: int = 0
    quality_counts: dict[str, int] = field(
        default_factory=lambda: {"good": 0, "suspect": 0, "bad": 0, "calibrating": 0, "missing": 0}
    )
    errors: list[dict[str, str]] = field(default_factory=list)


def _parse_ts(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str):
        s = raw.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
    else:
        raise ValueError("Invalid observed_at timestamp")
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _hour_bucket(dt: datetime) -> datetime:
    utc = _ensure_utc(dt)
    return utc.replace(minute=0, second=0, microsecond=0)


def _day_bucket(dt: datetime) -> datetime:
    utc = _ensure_utc(dt)
    return utc.replace(hour=0, minute=0, second=0, microsecond=0)


async def ingest_telemetry_batch(
    db: AsyncSession,
    *,
    frames: list[dict[str, Any]],
    auth_token: str | None = None,
    cert_fingerprint: str | None = None,
    topic: str | None = None,
    redis_client: Any = None,
    enforce_auth: bool = True,
    gateway_code: str | None = None,
) -> IngestBatchResult:
    """Validate, authenticate, calibrate, QC, store, and roll up a batch of sensor frames cleanly."""
    res = IngestBatchResult()
    if not frames:
        return res

    now = datetime.now(timezone.utc)

    # Authenticate relay gateway first if specified
    if enforce_auth and gateway_code:
        gw_dev, _ = await authenticate_device(
            db,
            device_code=gateway_code,
            auth_token=auth_token,
            cert_fingerprint=cert_fingerprint,
            topic=topic,
            redis_client=redis_client,
            enforce_rate=True,
        )
        gw_dev.last_seen_at = now

    # Preload devices, device types, installations, and active calibrations for all frames in batch
    device_codes = {
        str(f.get("device_code")).strip()
        for f in frames
        if isinstance(f, dict) and f.get("device_code")
    }
    dev_rows = list(
        (await db.execute(select(IoTDevice).where(IoTDevice.device_code.in_(device_codes or {"__NONE__"}))))
        .scalars()
        .all()
    )
    devices_by_code: dict[str, IoTDevice] = {d.device_code: d for d in dev_rows}
    device_ids = [d.id for d in dev_rows]

    dtypes_by_code = {dt.code: dt for dt in (await db.execute(select(DeviceType))).scalars().all()}
    inst_by_dev = {
        i.device_id: i
        for i in (
            await db.execute(
                select(DeviceInstallation).where(DeviceInstallation.device_id.in_(device_ids or ["__NONE__"]))
            )
        )
        .scalars()
        .all()
    }
    cals_raw = list(
        (
            await db.execute(
                select(DeviceCalibration)
                .where(
                    DeviceCalibration.device_id.in_(device_ids or ["__NONE__"]),
                    DeviceCalibration.is_active.is_(True),
                )
                .order_by(DeviceCalibration.calibrated_at.desc())
            )
        )
        .scalars()
        .all()
    )
    cal_by_dev_metric: dict[tuple[str, str], DeviceCalibration] = {}
    for c in cals_raw:
        cal_by_dev_metric.setdefault((c.device_id, c.metric_type), c)

    # Preload recent readings tail for spike/flatline checks (compact window per sensor in batch)
    recent_by_sensor_metric: dict[tuple[str, str], list[float]] = {}
    if device_codes and len(frames) <= 250:
        hist_rows = list(
            (
                await db.execute(
                    select(SensorReading)
                    .where(SensorReading.sensor_id.in_(device_codes))
                    .order_by(SensorReading.observed_at.asc())
                    .limit(len(device_codes) * 16)
                )
            )
            .scalars()
            .all()
        )
        for hr in hist_rows:
            recent_by_sensor_metric.setdefault((hr.sensor_id, hr.metric_type), []).append(float(hr.metric_value))

    # Optional neighbor/cross-check references cached per district
    dist_codes = {inst.district_lgd_code for inst in inst_by_dev.values()}
    gridded_rain_by_dist: dict[int, float] = {}
    neighbor_gw_by_dist: dict[int, list[float]] = {}
    if dist_codes and len(frames) <= 250:
        rain_rows = list(
            (
                await db.execute(
                    select(RainfallObservation)
                    .where(RainfallObservation.district_lgd_code.in_(dist_codes))
                    .order_by(RainfallObservation.observed_at.desc())
                    .limit(40)
                )
            )
            .scalars()
            .all()
        )
        for d_lgd in dist_codes:
            vals = [r.rainfall_mm for r in rain_rows if r.district_lgd_code == d_lgd and not r.source.startswith("IoT")]
            if vals:
                gridded_rain_by_dist[d_lgd] = float(median(vals[:5]))

        gw_recent = list(
            (
                await db.execute(
                    select(GroundwaterObservation)
                    .where(GroundwaterObservation.quality == "good")
                    .order_by(GroundwaterObservation.observed_at.desc())
                    .limit(40)
                )
            )
            .scalars()
            .all()
        )
        for gwo in gw_recent:
            for d_lgd in dist_codes:
                neighbor_gw_by_dist.setdefault(d_lgd, []).append(float(gwo.depth_to_water_m))

    # Candidate idempotency keys across batch
    candidate_keys: set[str] = set()
    parsed_frames: list[tuple[dict[str, Any], IoTDevice, datetime, bool]] = []

    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            res.dead_lettered += 1
            db.add(
                SensorDeadLetter(
                    error_code="invalid_frame_type",
                    error_detail=f"Frame index {idx} is not a JSON object.",
                    raw_payload_json={"frame": str(frame)[:500]},
                )
            )
            continue

        d_code = str(frame.get("device_code") or "").strip()
        frame_topic = str(frame.get("topic") or topic or "") or None
        frame_token = str(frame.get("device_token") or auth_token or "") or None
        frame_cert = str(frame.get("cert_fingerprint") or cert_fingerprint or "") or None

        dev = devices_by_code.get(d_code)
        if dev is None:
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code or "missing", "error": "unknown_device"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code or None,
                    topic=frame_topic,
                    error_code="unknown_device",
                    error_detail=f"Unregistered device_code '{d_code}' rejected.",
                    raw_payload_json=frame,
                )
            )
            continue

        if dev.status == "revoked":
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code, "error": "device_revoked"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code,
                    topic=frame_topic,
                    error_code="device_revoked",
                    error_detail=f"Revoked device '{d_code}' attempted telemetry publish.",
                    raw_payload_json=frame,
                )
            )
            if enforce_auth and len(frames) == 1 and not gateway_code:
                raise HTTPException(status_code=403, detail=f"Device '{d_code}' credentials revoked.")
            continue

        if enforce_auth and not gateway_code:
            # Verify per-device token or cert fingerprint + topic ACL + rate limit
            tok_ok = bool(frame_token and dev.auth_token_hash and hash_secret_token(frame_token) == dev.auth_token_hash)
            cert_ok = bool(
                frame_cert
                and dev.cert_fingerprint_sha256
                and frame_cert.lower().strip() == dev.cert_fingerprint_sha256.lower().strip()
            )
            if not tok_ok and not cert_ok:
                res.dead_lettered += 1
                res.errors.append({"device_code": d_code, "error": "unauthorized_device"})
                db.add(
                    SensorDeadLetter(
                        device_code=d_code,
                        topic=frame_topic,
                        error_code="unauthorized_device",
                        error_detail=f"Invalid or missing token/cert for '{d_code}'.",
                        raw_payload_json={"device_code": d_code},
                    )
                )
                if len(frames) == 1:
                    raise HTTPException(status_code=401, detail=f"Invalid credentials for device '{d_code}'.")
                continue

            if not topic_is_authorized(frame_topic, allowed_topics=dev.allowed_topics_json or [], device_code=d_code):
                res.dead_lettered += 1
                res.errors.append({"device_code": d_code, "error": "topic_acl_denied"})
                db.add(
                    SensorDeadLetter(
                        device_code=d_code,
                        topic=frame_topic,
                        error_code="topic_acl_denied",
                        error_detail=f"Topic '{frame_topic}' denied by ACL for '{d_code}'.",
                        raw_payload_json={"device_code": d_code, "topic": frame_topic},
                    )
                )
                if len(frames) == 1:
                    raise HTTPException(status_code=403, detail=f"Topic ACL violation for '{d_code}'.")
                continue

            if redis_client is not None:
                await enforce_rate_limit(redis_client, bucket=f"iot:{d_code}", max_requests=2500, window_seconds=60)

        # Schema & timestamp sanity
        schema_ver = str(frame.get("schema_version") or "1.0")
        if schema_ver not in {"1.0", "1.1"}:
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code, "error": "unsupported_schema_version"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code,
                    topic=frame_topic,
                    error_code="unsupported_schema_version",
                    error_detail=f"Unsupported schema_version '{schema_ver}'.",
                    raw_payload_json=frame,
                )
            )
            continue

        measurements = frame.get("measurements")
        if not isinstance(measurements, list) or len(measurements) == 0:
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code, "error": "missing_measurements"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code,
                    topic=frame_topic,
                    error_code="missing_measurements",
                    error_detail="measurements array is empty or missing.",
                    raw_payload_json=frame,
                )
            )
            continue

        try:
            obs_at = _parse_ts(frame.get("observed_at"))
        except Exception:
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code, "error": "invalid_timestamp"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code,
                    topic=frame_topic,
                    error_code="invalid_timestamp",
                    error_detail="Unparseable observed_at ISO-8601 timestamp.",
                    raw_payload_json=frame,
                )
            )
            continue

        ts_ok, detected_backfill, ts_reason = validate_timestamp_sanity(obs_at, now=now)
        if not ts_ok:
            res.dead_lettered += 1
            res.errors.append({"device_code": d_code, "error": ts_reason or "bad_timestamp"})
            db.add(
                SensorDeadLetter(
                    device_code=d_code,
                    topic=frame_topic,
                    error_code=ts_reason or "bad_timestamp",
                    error_detail=f"Timestamp '{obs_at.isoformat()}' rejected ({ts_reason}).",
                    raw_payload_json=frame,
                )
            )
            continue

        is_backfill = bool(frame.get("is_backfill") or detected_backfill)
        base_idem = str(frame.get("idempotency_key") or "").strip()
        for m_item in measurements:
            if isinstance(m_item, dict) and m_item.get("metric_type"):
                m_type = str(m_item["metric_type"])
                ikey = base_idem if (base_idem and len(measurements) == 1) else f"{d_code}:{obs_at.isoformat()}:{m_type}"
                candidate_keys.add(ikey)

        parsed_frames.append((frame, dev, obs_at, is_backfill))

    # Single query to detect existing idempotency keys (plus intra-batch dedup)
    existing_keys: set[str] = set()
    if candidate_keys:
        key_list = list(candidate_keys)
        for chunk_i in range(0, len(key_list), 500):
            chunk = key_list[chunk_i : chunk_i + 500]
            rows = (
                await db.execute(
                    select(SensorReading.idempotency_key).where(SensorReading.idempotency_key.in_(chunk))
                )
            ).scalars().all()
            existing_keys.update(str(k) for k in rows if k)

    seen_in_batch: set[str] = set()
    new_readings: list[SensorReading] = []
    new_gw: list[GroundwaterObservation] = []
    new_canal: list[CanalObservation] = []
    new_rain: list[RainfallObservation] = []
    rollup_hr_acc: dict[tuple[str, str, datetime], list[tuple[float, str]]] = {}
    rollup_day_acc: dict[tuple[str, str, datetime], list[tuple[float, str]]] = {}

    for frame, dev, obs_at, is_backfill in parsed_frames:
        inst = inst_by_dev.get(dev.id)
        dtype = dtypes_by_code.get(dev.device_type_code)
        bounds_override = dtype.physical_bounds_json if dtype else None
        is_demo = bool(frame.get("is_demo", dev.is_demo))
        seq_no = frame.get("sequence_no")
        base_idem = str(frame.get("idempotency_key") or "").strip()
        measurements = frame["measurements"]

        # Update device telemetry health snapshot cleanly
        health = frame.get("health") if isinstance(frame.get("health"), dict) else {}
        if dev.last_seen_at is None or obs_at > (
            dev.last_seen_at if dev.last_seen_at.tzinfo else dev.last_seen_at.replace(tzinfo=timezone.utc)
        ):
            dev.last_seen_at = now
        if isinstance(health, dict):
            if health.get("battery_pct") is not None:
                dev.battery_pct = float(health["battery_pct"])
            if health.get("signal_dbm") is not None:
                dev.signal_dbm = float(health["signal_dbm"])
        if frame.get("firmware_version"):
            dev.firmware_version = str(frame["firmware_version"])[:32]
        if isinstance(seq_no, int) and seq_no > dev.last_sequence_no:
            dev.last_sequence_no = seq_no
        if dev.status in {"provisioned", "silent"}:
            dev.status = "active"

        for m_item in measurements:
            if not isinstance(m_item, dict) or m_item.get("metric_type") is None or m_item.get("value") is None:
                res.dead_lettered += 1
                db.add(
                    SensorDeadLetter(
                        device_code=dev.device_code,
                        error_code="invalid_measurement_entry",
                        error_detail="Measurement missing metric_type or numeric value.",
                        raw_payload_json={"device_code": dev.device_code, "measurement": m_item},
                    )
                )
                continue
            try:
                raw_val = float(m_item["value"])
            except (TypeError, ValueError):
                res.dead_lettered += 1
                continue

            m_type = str(m_item["metric_type"])
            unit = str(m_item.get("unit") or "unit")
            ikey = base_idem if (base_idem and len(measurements) == 1) else f"{dev.device_code}:{obs_at.isoformat()}:{m_type}"

            if ikey in existing_keys or ikey in seen_in_batch:
                res.duplicates += 1
                continue
            seen_in_batch.add(ikey)

            cal = cal_by_dev_metric.get((dev.id, m_type))
            hist = recent_by_sensor_metric.get((dev.device_code, m_type), [])
            dist_lgd = inst.district_lgd_code if inst else None

            qc = assess_reading_quality(
                device_status=dev.status,
                metric_type=m_type,
                raw_value=raw_val,
                unit=unit,
                calibration_slope=cal.slope if cal else 1.0,
                calibration_offset=cal.offset if cal else 0.0,
                calibration_curve=cal.curve_json if cal else None,
                bounds_override=bounds_override,
                recent_values=hist[-10:] if hist else None,
                neighbor_values=neighbor_gw_by_dist.get(dist_lgd) if (dist_lgd and m_type == "depth_to_water_m") else None,
                gridded_rain_mm=gridded_rain_by_dist.get(dist_lgd) if (dist_lgd and m_type == "rainfall_mm") else None,
            )

            hist.append(qc.corrected_value)
            recent_by_sensor_metric[(dev.device_code, m_type)] = hist[-12:]
            res.quality_counts[qc.quality] = res.quality_counts.get(qc.quality, 0) + 1
            res.accepted += 1

            src_str = f"IoT {dev.device_type_code}:{dev.device_code}"[:120]
            sr = SensorReading(
                device_id=dev.id,
                sensor_id=dev.device_code,
                village_lgd_code=inst.village_lgd_code if inst else None,
                canal_id=inst.canal_id if inst else None,
                metric_type=m_type,
                metric_value=qc.corrected_value,
                raw_value=qc.raw_value,
                corrected_value=qc.corrected_value,
                unit=qc.normalized_unit,
                observed_at=obs_at,
                source=src_str,
                quality=qc.quality,
                quality_reason=qc.quality_reason,
                idempotency_key=ikey,
                sequence_no=seq_no if isinstance(seq_no, int) else None,
                is_backfill=is_backfill,
                review_status="auto",
                is_demo=is_demo,
                ingested_at=now,
            )
            new_readings.append(sr)

            if qc.quality in {"good", "suspect", "calibrating"}:
                rollup_hr_acc.setdefault((dev.device_code, m_type, _hour_bucket(obs_at)), []).append(
                    (qc.corrected_value, qc.quality)
                )
                rollup_day_acc.setdefault((dev.device_code, m_type, _day_bucket(obs_at)), []).append(
                    (qc.corrected_value, qc.quality)
                )

            # Domain observation tables (never delete raw; record quality flag)
            if inst is not None and m_type == "depth_to_water_m" and qc.quality != "bad":
                wl_masl = round(float(inst.elevation_masl) + float(inst.measuring_point_height_m) - qc.corrected_value, 4)
                new_gw.append(
                    GroundwaterObservation(
                        device_id=dev.id,
                        village_lgd_code=inst.village_lgd_code,
                        mandal_lgd_code=inst.mandal_lgd_code,
                        station_code=inst.station_code or dev.device_code,
                        observed_at=obs_at,
                        depth_to_water_m=qc.corrected_value,
                        raw_depth_m=qc.raw_value,
                        water_level_masl=wl_masl,
                        source=src_str,
                        quality=qc.quality,
                        quality_reason=qc.quality_reason,
                        idempotency_key=ikey,
                        is_backfill=is_backfill,
                        is_demo=is_demo,
                        ingested_at=now,
                    )
                )
            elif inst is not None and inst.canal_id and m_type == "canal_flow_cusecs" and qc.quality != "bad":
                new_canal.append(
                    CanalObservation(
                        canal_id=inst.canal_id,
                        observed_at=obs_at,
                        flow_cusecs=qc.corrected_value,
                        source=src_str,
                        quality=qc.quality,
                        is_demo=is_demo,
                        ingested_at=now,
                    )
                )
            elif inst is not None and m_type == "rainfall_mm" and qc.quality != "bad":
                new_rain.append(
                    RainfallObservation(
                        district_lgd_code=inst.district_lgd_code,
                        mandal_lgd_code=inst.mandal_lgd_code,
                        village_lgd_code=inst.village_lgd_code,
                        observed_at=obs_at,
                        rainfall_mm=qc.corrected_value,
                        source=src_str,
                        quality=qc.quality,
                        is_demo=is_demo,
                        ingested_at=now,
                    )
                )

    if new_readings:
        db.add_all(new_readings)
    if new_gw:
        db.add_all(new_gw)
    if new_canal:
        db.add_all(new_canal)
    if new_rain:
        db.add_all(new_rain)

    # Incremental hourly & daily rollup upserts (zero full-table raw scans on dashboards)
    if rollup_hr_acc:
        sensors_hr = {k[0] for k in rollup_hr_acc}
        buckets_hr = {k[2] for k in rollup_hr_acc}
        min_hr = min(buckets_hr) - timedelta(hours=1)
        max_hr = max(buckets_hr) + timedelta(hours=1)
        exist_hr_rows = list(
            (
                await db.execute(
                    select(SensorRollupHourly).where(
                        SensorRollupHourly.sensor_id.in_(sensors_hr),
                        SensorRollupHourly.bucket_start >= min_hr,
                        SensorRollupHourly.bucket_start <= max_hr,
                    )
                )
            )
            .scalars()
            .all()
        )
        hr_map = {(r.sensor_id, r.metric_type, _hour_bucket(r.bucket_start)): r for r in exist_hr_rows}
        for key, pts in rollup_hr_acc.items():
            vals = [v for v, _ in pts]
            cnt = len(vals)
            good_c = sum(1 for _, q in pts if q == "good")
            susp_c = sum(1 for _, q in pts if q == "suspect")
            row = hr_map.get(key)
            if row is None:
                db.add(
                    SensorRollupHourly(
                        sensor_id=key[0],
                        metric_type=key[1],
                        bucket_start=key[2],
                        sample_count=cnt,
                        good_count=good_c,
                        suspect_count=susp_c,
                        mean_value=round(sum(vals) / cnt, 4),
                        min_value=min(vals),
                        max_value=max(vals),
                    )
                )
            else:
                tot = row.sample_count + cnt
                row.mean_value = round((row.mean_value * row.sample_count + sum(vals)) / tot, 4)
                row.sample_count = tot
                row.good_count += good_c
                row.suspect_count += susp_c
                row.min_value = min(row.min_value, min(vals))
                row.max_value = max(row.max_value, max(vals))

    if rollup_day_acc:
        sensors_day = {k[0] for k in rollup_day_acc}
        buckets_day = {k[2] for k in rollup_day_acc}
        min_day = min(buckets_day) - timedelta(days=1)
        max_day = max(buckets_day) + timedelta(days=1)
        exist_day_rows = list(
            (
                await db.execute(
                    select(SensorRollupDaily).where(
                        SensorRollupDaily.sensor_id.in_(sensors_day),
                        SensorRollupDaily.bucket_date >= min_day,
                        SensorRollupDaily.bucket_date <= max_day,
                    )
                )
            )
            .scalars()
            .all()
        )
        day_map = {(r.sensor_id, r.metric_type, _day_bucket(r.bucket_date)): r for r in exist_day_rows}
        for key, pts in rollup_day_acc.items():
            vals = [v for v, _ in pts]
            cnt = len(vals)
            good_c = sum(1 for _, q in pts if q == "good")
            susp_c = sum(1 for _, q in pts if q == "suspect")
            row_day = day_map.get(key)
            if row_day is None:
                db.add(
                    SensorRollupDaily(
                        sensor_id=key[0],
                        metric_type=key[1],
                        bucket_date=key[2],
                        sample_count=cnt,
                        good_count=good_c,
                        suspect_count=susp_c,
                        mean_value=round(sum(vals) / cnt, 4),
                        min_value=min(vals),
                        max_value=max(vals),
                    )
                )
            else:
                tot = row_day.sample_count + cnt
                row_day.mean_value = round((row_day.mean_value * row_day.sample_count + sum(vals)) / tot, 4)
                row_day.sample_count = tot
                row_day.good_count += good_c
                row_day.suspect_count += susp_c
                row_day.min_value = min(row_day.min_value, min(vals))
                row_day.max_value = max(row_day.max_value, max(vals))

    if res.accepted > 0 or res.dead_lettered > 0:
        db.add(
            IngestionRun(
                connector_key="iot_ingest",
                status="success" if res.dead_lettered == 0 else "partial_with_dlq",
                records_ingested=res.accepted,
                missing_fields_count=res.dead_lettered,
                quality_badge="demo_synthetic" if any(bool(f.get("is_demo")) for f in frames if isinstance(f, dict)) else "measured",
                is_demo=any(bool(f.get("is_demo")) for f in frames if isinstance(f, dict)),
                notes=f"accepted={res.accepted}, duplicates={res.duplicates}, dead_lettered={res.dead_lettered}",
                started_at=now,
                finished_at=datetime.now(timezone.utc),
            )
        )

    await db.flush()
    return res
