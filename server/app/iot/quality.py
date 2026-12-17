"""Automated IoT telemetry validation, calibration curve application, and quality flags pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any


VALID_QUALITY_FLAGS = frozenset({"good", "suspect", "bad", "missing", "calibrating"})

DEFAULT_METRIC_BOUNDS: dict[str, tuple[float, float, str]] = {
    "depth_to_water_m": (0.0, 120.0, "m"),
    "water_temp_c": (2.0, 55.0, "C"),
    "canal_flow_cusecs": (0.0, 250000.0, "cusecs"),
    "water_level_m": (0.0, 150.0, "m"),
    "surface_water_level_m": (0.0, 150.0, "m"),
    "gate_opening_pct": (0.0, 100.0, "%"),
    "soil_moisture_pct": (0.0, 100.0, "%"),
    "soil_ec_ds_m": (0.0, 25.0, "dS/m"),
    "rainfall_mm": (0.0, 450.0, "mm"),
    "gateway_uptime_pct": (0.0, 100.0, "%"),
    "queued_frames": (0.0, 100000.0, "count"),
}


@dataclass(frozen=True)
class QualityAssessment:
    metric_type: str
    raw_value: float
    corrected_value: float
    normalized_unit: str
    quality: str  # good | suspect | bad | missing | calibrating
    quality_reason: str | None


def normalize_measurement_unit(metric_type: str, value: float, unit: str) -> tuple[float, str, str | None]:
    """Normalize supported metric unit variants to canonical platform units."""
    u = unit.strip().lower()
    if metric_type in {"depth_to_water_m", "water_level_m", "surface_water_level_m"}:
        if u in {"m", "meter", "meters"}:
            return value, "m", None
        if u in {"cm", "centimeter", "centimeters"}:
            return value / 100.0, "m", None
        if u in {"ft", "feet"}:
            return value * 0.3048, "m", None
        return value, "m", f"unsupported_unit:{unit}"
    if metric_type == "canal_flow_cusecs":
        if u in {"cusecs", "cfs", "ft3/s"}:
            return value, "cusecs", None
        if u in {"m3/s", "cumecs"}:
            return value / (0.3048**3), "cusecs", None
        return value, "cusecs", f"unsupported_unit:{unit}"
    if metric_type == "soil_moisture_pct":
        if u in {"%", "pct", "vwc", "fraction"}:
            if u == "fraction" and 0.0 <= value <= 1.0:
                return value * 100.0, "%", None
            return value, "%", None
        return value, "%", f"unsupported_unit:{unit}"
    if metric_type == "rainfall_mm":
        if u in {"mm", "mm/hr", "mm/day"}:
            return value, "mm", None
        if u == "cm":
            return value * 10.0, "mm", None
        return value, "mm", f"unsupported_unit:{unit}"
    expected_u = DEFAULT_METRIC_BOUNDS.get(metric_type, (0.0, 1e9, unit))[2]
    return value, expected_u, None


def apply_calibration_curve(
    raw_value: float,
    *,
    slope: float = 1.0,
    offset: float = 0.0,
    curve_points: list[dict[str, float]] | None = None,
) -> float:
    """Apply linear or piecewise calibration correction without altering stored raw_value."""
    if curve_points and len(curve_points) >= 2:
        pts = sorted(curve_points, key=lambda p: float(p.get("raw", 0.0)))
        if raw_value <= float(pts[0]["raw"]):
            return float(pts[0]["calibrated"]) + (raw_value - float(pts[0]["raw"])) * slope
        if raw_value >= float(pts[-1]["raw"]):
            return float(pts[-1]["calibrated"]) + (raw_value - float(pts[-1]["raw"])) * slope
        for idx in range(len(pts) - 1):
            x0, y0 = float(pts[idx]["raw"]), float(pts[idx]["calibrated"])
            x1, y1 = float(pts[idx + 1]["raw"]), float(pts[idx + 1]["calibrated"])
            if x0 <= raw_value <= x1 and x1 > x0:
                frac = (raw_value - x0) / (x1 - x0)
                return y0 + frac * (y1 - y0)
    return raw_value * slope + offset


def validate_timestamp_sanity(observed_at: datetime, *, now: datetime | None = None) -> tuple[bool, bool, str | None]:
    """Verify timestamp is neither too far in the future nor impossibly old; detect backfill."""
    ref = now or datetime.now(timezone.utc)
    obs = observed_at if observed_at.tzinfo is not None else observed_at.replace(tzinfo=timezone.utc)
    if obs > ref + timedelta(minutes=10):
        return False, False, "future_timestamp_rejected"
    if obs < ref - timedelta(days=3650):
        return False, False, "stale_ancient_timestamp_rejected"
    is_backfill = (ref - obs) > timedelta(hours=2)
    return True, is_backfill, None


def assess_reading_quality(
    *,
    device_status: str,
    metric_type: str,
    raw_value: float,
    unit: str,
    calibration_slope: float = 1.0,
    calibration_offset: float = 0.0,
    calibration_curve: list[dict[str, float]] | None = None,
    bounds_override: dict[str, Any] | None = None,
    recent_values: list[float] | None = None,
    neighbor_values: list[float] | None = None,
    gridded_rain_mm: float | None = None,
    upstream_or_downstream_flow_cusecs: float | None = None,
) -> QualityAssessment:
    """Layer calibration & deterministic automated QC checks (spike, flatline, drift, cross-checks)."""
    norm_raw, norm_unit, unit_err = normalize_measurement_unit(metric_type, float(raw_value), unit)
    corrected = round(
        apply_calibration_curve(
            norm_raw,
            slope=calibration_slope,
            offset=calibration_offset,
            curve_points=calibration_curve,
        ),
        5,
    )

    if unit_err is not None:
        return QualityAssessment(
            metric_type=metric_type,
            raw_value=raw_value,
            corrected_value=corrected,
            normalized_unit=norm_unit,
            quality="bad",
            quality_reason=unit_err,
        )

    if device_status == "maintenance":
        return QualityAssessment(
            metric_type=metric_type,
            raw_value=raw_value,
            corrected_value=corrected,
            normalized_unit=norm_unit,
            quality="calibrating",
            quality_reason="device_in_maintenance_or_calibration",
        )

    # Physical range validation
    min_b, max_b, _ = DEFAULT_METRIC_BOUNDS.get(metric_type, (-1e9, 1e9, norm_unit))
    if bounds_override and metric_type in bounds_override:
        b = bounds_override[metric_type]
        min_b = float(b.get("min", min_b))
        max_b = float(b.get("max", max_b))

    if corrected < min_b or corrected > max_b:
        return QualityAssessment(
            metric_type=metric_type,
            raw_value=raw_value,
            corrected_value=corrected,
            normalized_unit=norm_unit,
            quality="bad",
            quality_reason=f"out_of_physical_range:[{min_b},{max_b}]",
        )

    reasons: list[str] = []

    # 1. Spike detection vs recent sensor history (modified Z-score + step jump)
    hist = recent_values or []
    if len(hist) >= 4:
        med = median(hist)
        abs_devs = [abs(v - med) for v in hist]
        mad = max(median(abs_devs), 1e-4)
        mod_z = 0.6745 * abs(corrected - med) / mad
        step_jump = abs(corrected - hist[-1])
        jump_limit = {
            "depth_to_water_m": 2.5,
            "soil_moisture_pct": 25.0,
            "canal_flow_cusecs": max(50.0, abs(hist[-1]) * 0.65),
            "surface_water_level_m": 1.8,
            "rainfall_mm": 120.0,
        }.get(metric_type, max(10.0, abs(med) * 0.75))
        if mod_z > 5.0 and step_jump > jump_limit:
            reasons.append(f"spike_detected(delta={step_jump:.2f},z={mod_z:.1f})")

    # 2. Flatline detection (5+ identical consecutive samples excluding zero rainfall)
    if len(hist) >= 5 and not (metric_type == "rainfall_mm" and abs(corrected) < 1e-6):
        tail5 = hist[-5:] + [corrected]
        if max(tail5) - min(tail5) < 1e-5:
            reasons.append("flatline_detected(6_identical_samples)")

    # 3. Spatial drift check against neighboring sensors of same metric
    if neighbor_values:
        nb_med = median(neighbor_values)
        drift_limit = {
            "depth_to_water_m": 4.0,
            "soil_moisture_pct": 22.0,
            "surface_water_level_m": 2.5,
        }.get(metric_type, max(25.0, abs(nb_med) * 0.60))
        if abs(corrected - nb_med) > drift_limit:
            reasons.append(f"neighbor_drift_detected(diff={corrected - nb_med:+.2f}_vs_median={nb_med:.2f})")

    # 4. Rain gauge cross-check against district gridded/sibling rainfall
    if metric_type == "rainfall_mm" and gridded_rain_mm is not None:
        if abs(corrected - gridded_rain_mm) > max(25.0, gridded_rain_mm * 1.5):
            reasons.append(f"rain_gauge_disagreement(gauge={corrected:.1f}mm,grid={gridded_rain_mm:.1f}mm)")

    # 5. Canal flow cross-check against upstream/downstream reach sensor
    if metric_type == "canal_flow_cusecs" and upstream_or_downstream_flow_cusecs is not None and upstream_or_downstream_flow_cusecs > 5.0:
        ratio = corrected / upstream_or_downstream_flow_cusecs
        if ratio < 0.35 or ratio > 1.85:
            reasons.append(f"canal_reach_mismatch(ratio={ratio:.2f})")

    if reasons:
        return QualityAssessment(
            metric_type=metric_type,
            raw_value=raw_value,
            corrected_value=corrected,
            normalized_unit=norm_unit,
            quality="suspect",
            quality_reason="; ".join(reasons)[:235],
        )

    return QualityAssessment(
        metric_type=metric_type,
        raw_value=raw_value,
        corrected_value=corrected,
        normalized_unit=norm_unit,
        quality="good",
        quality_reason=None,
    )
