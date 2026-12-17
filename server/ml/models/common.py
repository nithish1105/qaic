"""Shared evaluation metrics, bootstrap confidence intervals, acceptance gates, and provenance reports."""

from __future__ import annotations

import json
import math
import platform
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn
import statsmodels
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ARTIFACTS_DIR = REPO_ROOT / "server" / "ml_artifacts" / "registry"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reports"
SEED = 42


def get_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def get_environment_lock() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
        "statsmodels": statsmodels.__version__,
    }


def compute_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    *,
    mape_floor: float = 10.0,
) -> dict[str, Any]:
    """Compute MAE, RMSE, R2, bias, and safe MAPE guarded against near-zero denominators."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    mask = np.isfinite(yt) & np.isfinite(yp)
    yt = yt[mask]
    yp = yp[mask]
    if len(yt) == 0:
        return {"n": 0, "mae": 0.0, "rmse": 0.0, "r2": 0.0, "bias": 0.0, "mape_safe_pct": None, "mape_n": 0}

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(root_mean_squared_error(yt, yp))
    r2 = float(r2_score(yt, yp)) if len(yt) >= 2 and float(np.std(yt)) > 1e-8 else 0.0
    bias = float(np.mean(yp - yt))

    nz_mask = np.abs(yt) >= mape_floor
    if int(nz_mask.sum()) > 0:
        mape_pct: float | None = round(float(np.mean(np.abs(yp[nz_mask] - yt[nz_mask]) / np.abs(yt[nz_mask])) * 100.0), 2)
    else:
        mape_pct = None

    return {
        "n": int(len(yt)),
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 4),
        "bias": round(bias, 3),
        "mape_safe_pct": mape_pct,
        "mape_n": int(nz_mask.sum()),
        "mape_floor": mape_floor,
    }


def pinball_loss(y_true: np.ndarray, y_pred_q: np.ndarray, q: float) -> float:
    yt = np.asarray(y_true, dtype=float)
    yq = np.asarray(y_pred_q, dtype=float)
    err = yt - yq
    return round(float(np.mean(np.maximum(q * err, (q - 1.0) * err))), 4)


def bootstrap_group_ci(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    groups: np.ndarray,
    *,
    n_boot: int = 200,
    seed: int = SEED,
) -> dict[str, list[float]]:
    """Deterministic cluster/group bootstrap 95% CI for MAE and RMSE."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    grps = np.asarray(groups)
    unique_g = np.unique(grps)
    if len(unique_g) < 2:
        m = compute_metrics(yt, yp)
        return {"mae_ci95": [m["mae"], m["mae"]], "rmse_ci95": [m["rmse"], m["rmse"]]}

    rng = np.random.default_rng(seed)
    idx_by_g = {g: np.where(grps == g)[0] for g in unique_g}
    maes: list[float] = []
    rmses: list[float] = []
    for _ in range(n_boot):
        sampled_gs = rng.choice(unique_g, size=len(unique_g), replace=True)
        pick = np.concatenate([idx_by_g[g] for g in sampled_gs])
        maes.append(float(mean_absolute_error(yt[pick], yp[pick])))
        rmses.append(float(root_mean_squared_error(yt[pick], yp[pick])))

    return {
        "mae_ci95": [round(float(np.percentile(maes, 2.5)), 3), round(float(np.percentile(maes, 97.5)), 3)],
        "rmse_ci95": [round(float(np.percentile(rmses, 2.5)), 3), round(float(np.percentile(rmses, 97.5)), 3)],
    }


@dataclass(frozen=True)
class AcceptanceVerdict:
    verdict: str  # "adds_value" | "no_better_than_baseline" | "worse"
    accepted: bool
    status: str  # "registered" | "rejected"
    model_mae: float
    best_baseline_name: str
    best_baseline_mae: float
    improvement_mae: float
    cv_noise: float


def evaluate_acceptance(
    *,
    model_mae: float,
    baselines: dict[str, dict[str, Any]],
    cv_maes: list[float],
) -> AcceptanceVerdict:
    """Register only if held-out test MAE beats best baseline by more than CV fold noise."""
    best_b_name = min(baselines.keys(), key=lambda k: float(baselines[k]["mae"]))
    best_b_mae = float(baselines[best_b_name]["mae"])
    improvement = best_b_mae - float(model_mae)
    cv_noise = float(np.std(cv_maes, ddof=1)) if len(cv_maes) >= 2 else max(0.01, 0.02 * best_b_mae)

    if improvement > cv_noise:
        verdict = "adds_value"
        accepted = True
        status = "registered"
    elif improvement >= -cv_noise:
        verdict = "no_better_than_baseline"
        accepted = False
        status = "rejected"
    else:
        verdict = "worse"
        accepted = False
        status = "rejected"

    return AcceptanceVerdict(
        verdict=verdict,
        accepted=accepted,
        status=status,
        model_mae=round(float(model_mae), 3),
        best_baseline_name=best_b_name,
        best_baseline_mae=round(best_b_mae, 3),
        improvement_mae=round(improvement, 3),
        cv_noise=round(cv_noise, 3),
    )


def compute_feature_ranges(df: pd.DataFrame, feature_cols: list[str]) -> dict[str, dict[str, float]]:
    ranges: dict[str, dict[str, float]] = {}
    for col in feature_cols:
        if col not in df.columns:
            continue
        s = pd.to_numeric(df[col], errors="coerce").dropna().astype(float)
        if s.empty:
            continue
        ranges[col] = {
            "mean": round(float(s.mean()), 4),
            "std": round(float(max(1e-6, s.std(ddof=0))), 4),
            "min": round(float(s.min()), 4),
            "max": round(float(s.max()), 4),
            "p05": round(float(s.quantile(0.05)), 4),
            "p95": round(float(s.quantile(0.95)), 4),
        }
    return ranges


def write_model_report(
    report: dict[str, Any],
    *,
    slug: str,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> tuple[Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / f"model_{slug}.json"
    md_path = reports_dir / f"model_{slug}.md"

    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    acc = report.get("acceptance") or {}
    lines: list[str] = [
        f"# Model Report — {report['title']}",
        "",
        f"- **Model Key**: `{report['model_key']}` (`v={report['version']}`)",
        f"- **Status**: `{report['status']}` | **Verdict**: `{acc.get('verdict', report['status'])}`",
        f"- **Demo / Field Validated**: `is_demo_trained={report['is_demo_trained']}` — {report['label_warning']}",
        f"- **Data Window**: `{report.get('data_window_start')}` -> `{report.get('data_window_end')}`",
        f"- **Data Version Hash**: `{report.get('data_version_hash', 'n/a')}`",
        f"- **Git Commit**: `{report.get('git_commit')}` | **Seed**: `{report.get('seed', SEED)}`",
        "",
        "## 1. Split & Row Counts",
        "",
    ]
    for k, v in (report.get("split_summary") or {}).items():
        lines.append(f"- **{k}**: `{v}`")

    lines.extend([
        "",
        "## 2. Held-Out Test Performance vs. Baselines",
        "",
        "| Candidate / Baseline | MAE | RMSE | R2 | Signed Bias | Safe MAPE (%) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for name, m in (report.get("comparison_table") or {}).items():
        mape_s = f"{m['mape_safe_pct']:.2f}%" if m.get("mape_safe_pct") is not None else "n/a"
        lines.append(f"| {name} | {m.get('mae', 'n/a')} | {m.get('rmse', 'n/a')} | {m.get('r2', 'n/a')} | {m.get('bias', 'n/a')} | {mape_s} |")

    if acc:
        lines.extend([
            "",
            f"- **Best Baseline**: `{acc.get('best_baseline_name')}` (MAE=`{acc.get('best_baseline_mae')}`)",
            f"- **Held-out Margin**: `{acc.get('improvement_mae')}` vs CV fold noise `{acc.get('cv_noise')}` -> Accepted=`{acc.get('accepted')}`",
        ])
    ci = report.get("test_bootstrap_ci95")
    if ci:
        lines.append(f"- **Test 95% Bootstrap CI**: MAE `{ci.get('mae_ci95')}`, RMSE `{ci.get('rmse_ci95')}`")

    if report.get("extra_sections_md"):
        lines.extend(["", report["extra_sections_md"]])

    if report.get("feature_ranges"):
        lines.extend([
            "",
            "## 3. Valid Input Ranges & Drift Guardrails",
            "",
            "| Feature | Min | Max | Mean | Std |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        for fname, st in report["feature_ranges"].items():
            lines.append(f"| `{fname}` | {st['min']} | {st['max']} | {st['mean']} | {st['std']} |")

    lines.extend(["", "## 4. Limitations (Plain Language)", ""])
    for lim in report.get("limitations", []):
        lines.append(f"- {lim}")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path, json_path
