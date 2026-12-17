"""Production ML demand inference with schema/range validation, conformal uncertainty, and FAO-56 fallback."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import joblib
import numpy as np

MethodType = Literal["FAO-56", "ML", "blended"]
FAO56_BASELINE_VERSION = "fao56-physics-v1"


@dataclass(frozen=True)
class DemandInferenceResult:
    predicted_m3: float
    uncertainty_low_m3: float
    uncertainty_high_m3: float
    method: MethodType
    model_version: str
    is_fallback: bool
    fallback_reason: str | None = None
    out_of_range_features: list[str] = field(default_factory=list)
    missing_features: list[str] = field(default_factory=list)
    ml_raw_m3: float | None = None


def load_model_bundle(artifact_path: str | Path) -> tuple[Any, dict[str, Any]] | None:
    """Safely load a serialized joblib model + feature schema/range metadata."""
    p = Path(artifact_path)
    if not p.is_file():
        return None
    obj = joblib.load(p)
    if isinstance(obj, dict) and "model" in obj:
        meta = dict(obj.get("metadata") or {})
        meta_sidecar = p.with_suffix(".meta.json")
        if not meta and meta_sidecar.is_file():
            meta = json.loads(meta_sidecar.read_text(encoding="utf-8"))
        return obj["model"], meta
    meta_sidecar = p.with_suffix(".meta.json")
    meta = json.loads(meta_sidecar.read_text(encoding="utf-8")) if meta_sidecar.is_file() else {}
    return obj, meta


def validate_inference_features(
    features: dict[str, Any],
    *,
    required_features: list[str],
    feature_ranges: dict[str, dict[str, float]],
    z_limit: float = 3.5,
) -> tuple[bool, list[str], list[str], list[float]]:
    """Validate completeness, finiteness, and training bounds before invoking an ML artifact."""
    missing: list[str] = []
    out_of_range: list[str] = []
    ordered_vals: list[float] = []

    for fname in required_features:
        raw_v = features.get(fname)
        if raw_v is None:
            missing.append(fname)
            continue
        try:
            fval = float(raw_v)
        except (TypeError, ValueError):
            missing.append(fname)
            continue
        if not math.isfinite(fval):
            missing.append(fname)
            continue

        ordered_vals.append(fval)
        stats = feature_ranges.get(fname)
        if stats:
            f_min = float(stats.get("min", fval))
            f_max = float(stats.get("max", fval))
            f_mean = float(stats.get("mean", fval))
            f_std = max(1e-6, float(stats.get("std", 1.0)))
            z = abs(fval - f_mean) / f_std
            if fval < f_min or fval > f_max or z > z_limit:
                out_of_range.append(fname)

    ok = len(missing) == 0 and len(out_of_range) == 0
    return ok, missing, out_of_range, ordered_vals


def predict_demand_with_fallback(
    *,
    features: dict[str, Any],
    fao56_baseline_m3: float,
    fao56_low_m3: float | None = None,
    fao56_high_m3: float | None = None,
    active_model: Any | None = None,
    model_metadata: dict[str, Any] | None = None,
    blend_weight: float = 0.5,
) -> DemandInferenceResult:
    """Evaluate active ML model if in-range, else safely fall back to FAO-56 baseline."""
    safe_base = max(0.0, float(fao56_baseline_m3))
    base_lo = round(max(0.0, float(fao56_low_m3)) if fao56_low_m3 is not None else safe_base * 0.85, 2)
    base_hi = round(max(base_lo, float(fao56_high_m3)) if fao56_high_m3 is not None else safe_base * 1.20, 2)

    if active_model is None or not model_metadata:
        return DemandInferenceResult(
            predicted_m3=round(safe_base, 2),
            uncertainty_low_m3=base_lo,
            uncertainty_high_m3=base_hi,
            method="FAO-56",
            model_version=FAO56_BASELINE_VERSION,
            is_fallback=False,
            fallback_reason=None,
        )

    req_features = list(model_metadata.get("feature_names") or [])
    feat_ranges = dict(model_metadata.get("feature_ranges") or {})
    ver_label = f"{model_metadata.get('model_key', 'demand_rf')}:{model_metadata.get('version', 'unknown')}"

    if not req_features:
        return DemandInferenceResult(
            predicted_m3=round(safe_base, 2),
            uncertainty_low_m3=base_lo,
            uncertainty_high_m3=base_hi,
            method="FAO-56",
            model_version=FAO56_BASELINE_VERSION,
            is_fallback=True,
            fallback_reason="Model artifact missing required feature schema.",
        )

    ok, missing, out_of_range, vec = validate_inference_features(
        features,
        required_features=req_features,
        feature_ranges=feat_ranges,
    )
    if not ok:
        reasons: list[str] = []
        if missing:
            reasons.append(f"missing features ({', '.join(missing[:5])})")
        if out_of_range:
            reasons.append(f"out-of-range inputs ({', '.join(out_of_range[:5])})")
        return DemandInferenceResult(
            predicted_m3=round(safe_base, 2),
            uncertainty_low_m3=base_lo,
            uncertainty_high_m3=base_hi,
            method="FAO-56",
            model_version=FAO56_BASELINE_VERSION,
            is_fallback=True,
            fallback_reason=f"Reverted to FAO-56 physics baseline due to {'; '.join(reasons)}.",
            out_of_range_features=out_of_range,
            missing_features=missing,
        )

    X_row = np.asarray([vec], dtype=float)
    ml_raw = max(0.0, float(active_model.predict(X_row)[0]))

    # Conformal RF interval if tree estimators are available
    q_pad = float(model_metadata.get("conformal_q80_pad", 0.0))
    if hasattr(active_model, "estimators_") and isinstance(active_model.estimators_, list):
        tree_preds = np.array([float(est.predict(X_row)[0]) for est in active_model.estimators_], dtype=float)
        ml_lo = max(0.0, float(np.percentile(tree_preds, 10)) - q_pad)
        ml_hi = max(ml_lo, float(np.percentile(tree_preds, 90)) + q_pad)
    else:
        ml_lo = max(0.0, ml_raw * 0.85 - q_pad)
        ml_hi = max(ml_lo, ml_raw * 1.15 + q_pad)

    w = max(0.0, min(1.0, float(blend_weight)))
    if abs(w - 1.0) < 1e-6:
        method: MethodType = "ML"
        out_val = ml_raw
    elif w <= 1e-6:
        method = "FAO-56"
        out_val = safe_base
    else:
        method = "blended"
        out_val = w * ml_raw + (1.0 - w) * safe_base

    return DemandInferenceResult(
        predicted_m3=round(out_val, 2),
        uncertainty_low_m3=round(ml_lo, 2),
        uncertainty_high_m3=round(ml_hi, 2),
        method=method,
        model_version=ver_label,
        is_fallback=False,
        ml_raw_m3=round(ml_raw, 2),
    )
