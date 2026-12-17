"""Reports for unsupported/untrained models (B, D, F, G, C-Inflow) and combined training_summary.md."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml.models.common import DEFAULT_REPORTS_DIR, SEED, get_environment_lock, get_git_commit

UNSUPPORTED_SPECS: list[dict[str, Any]] = [
    {
        "slug": "water_stress",
        "model_key": "water_stress_estimator",
        "title": "Model B: Village Water-Stress Estimator",
        "status": "not_trained_keep_rule_based",
        "reason": "Zero real stress labels (yield loss, drought declarations, or crop condition reports), 0 Sentinel-2 NDVI files, and 0 soil moisture files exist in /datasets.",
        "fallback": "Keep Prompt 5 transparent weighted rule-based WSI: WSI = clip(0.35*Rain_Deficit + 0.25*(1-SMI) + 0.25*NDVI_Deficit + 0.15*GW_Decline, 0, 1).",
        "missing": [
            "Village/mandal crop yield loss or drought declaration ground-truth labels",
            "Sentinel-2 NDVI & Soil Moisture Index multi-year time series",
        ],
    },
    {
        "slug": "reservoir_inflow",
        "model_key": "reservoir_inflow_seasonal",
        "title": "Model C (Sub-model): Reservoir Inflow Trend & Forecasting",
        "status": "not_trained_no_time_series",
        "reason": "Zero reservoir time series exist in /datasets. AP_Member2/reservoir_storage_curves.csv has only 8 static FRL reference rows (explicitly noted in infrastructure_sources.txt).",
        "fallback": "Prompt 6 & Prompt 9 optimizers continue using scenario inflows marked is_demo=True until NWDP/APWRIMS historical reservoir CSVs are ingested.",
        "missing": [
            "Daily/weekly reservoir inflow, outflow, and live storage CSVs (e.g., Srisailam, Nagarjuna Sagar, Polavaram, Somasila)",
        ],
    },
    {
        "slug": "canal_loss_calibration",
        "model_key": "canal_loss_calibrator",
        "title": "Model D: Canal Loss & Delivery Calibration",
        "status": "not_trained_missing_paired_gauges",
        "reason": "Both canal flow CSVs in /datasets (canal_observations.csv, outlet_observations.csv) carry *_SYNTHETIC_DEMO tags and lack paired real upstream-vs-downstream reach discharge series.",
        "fallback": "Keep Member 3 CWC/APWRD design loss coefficients and flag missing 61.2% reach coefficients cleanly for human review.",
        "missing": [
            "Real paired upstream head-regulator & downstream reach discharge measurements",
        ],
    },
    {
        "slug": "soil_report_ocr",
        "model_key": "soil_report_ocr",
        "title": "Model F: Soil Health Card OCR Pipeline",
        "status": "not_trained_no_real_images",
        "reason": "Zero real Soil Health Card scans or annotated ground-truth labels exist in /datasets.",
        "fallback": "Prompt 8 OCR pipeline remains marked 'demo-validated only' based on server/ml/ocr_eval synthetic fixtures.",
        "missing": [
            "Consented real Soil Health Card scans across Telugu, English, Hindi, and Tamil with human-verified ground-truth JSON",
        ],
    },
    {
        "slug": "request_evidence_ranker",
        "model_key": "request_evidence_ranker",
        "title": "Model G: Farmer Request Evidence Ranker",
        "status": "not_trained_no_outcomes",
        "reason": "Zero historical water request decision logs (approved / partially_approved / rejected) exist in /datasets.",
        "fallback": "Keep Prompt 8 neutral, explainable rule-based evidence checker (never uses protected/personal attributes).",
        "missing": [
            "Anonymized historical farmer request logs with administrator review outcomes and binding constraints",
        ],
    },
]


def write_untrained_model_reports(reports_dir: Path = DEFAULT_REPORTS_DIR) -> list[dict[str, Any]]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    written: list[dict[str, Any]] = []
    for spec in UNSUPPORTED_SPECS:
        payload = {
            **spec,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": get_git_commit(),
            "is_demo_trained": True,
        }
        (reports_dir / f"model_{spec['slug']}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        lines = [
            f"# Model Report — {spec['title']}",
            "",
            f"- **Status**: `{spec['status']}`",
            f"- **Model Key**: `{spec['model_key']}`",
            f"- **Decision**: Not trained because `/datasets` does not contain usable labels or series.",
            "",
            "## Reason (From Dataset Audit)",
            "",
            spec["reason"],
            "",
            "## Production Fallback Retained",
            "",
            spec["fallback"],
            "",
            "## Required Real Data to Unlock Training",
            "",
            *[f"- {m}" for m in spec["missing"]],
        ]
        (reports_dir / f"model_{spec['slug']}.md").write_text("\n".join(lines), encoding="utf-8")
        written.append(payload)
    return written


def write_training_summary(
    *,
    trained_reports: list[dict[str, Any]],
    untrained_reports: list[dict[str, Any]],
    audit_bundle_hash: str,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> tuple[Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_rows: list[dict[str, Any]] = []
    for rep in trained_reports:
        acc = rep.get("acceptance") or {}
        tm = rep.get("test_metrics") or {}
        summary_rows.append(
            {
                "model_key": rep["model_key"],
                "title": rep["title"],
                "status": rep["status"],
                "verdict": acc.get("verdict", rep["status"]),
                "is_demo_trained": rep["is_demo_trained"],
                "test_mae": tm.get("mae"),
                "test_r2": tm.get("r2"),
                "best_baseline_name": acc.get("best_baseline_name"),
                "best_baseline_mae": acc.get("best_baseline_mae"),
                "margin_vs_baseline": acc.get("improvement_mae"),
                "cv_noise": acc.get("cv_noise"),
                "data_window": f"{str(rep.get('data_window_start', ''))[:10]} -> {str(rep.get('data_window_end', ''))[:10]}",
                "reason": rep.get("label_warning"),
            }
        )
    for urep in untrained_reports:
        summary_rows.append(
            {
                "model_key": urep["model_key"],
                "title": urep["title"],
                "status": urep["status"],
                "verdict": "not_trained",
                "is_demo_trained": True,
                "test_mae": None,
                "test_r2": None,
                "best_baseline_name": None,
                "best_baseline_mae": None,
                "margin_vs_baseline": None,
                "cv_noise": None,
                "data_window": "n/a",
                "reason": urep["reason"],
            }
        )

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "audit_bundle_sha256": audit_bundle_hash,
        "git_commit": get_git_commit(),
        "seed": SEED,
        "environment": get_environment_lock(),
        "models": summary_rows,
    }
    json_path = reports_dir / "training_summary.json"
    md_path = reports_dir / "training_summary.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# Q-WATER AP — Combined Model Training & Validation Summary",
        "",
        f"- **Generated (UTC)**: `{payload['generated_at_utc']}`",
        f"- **Dataset Bundle SHA-256**: `{audit_bundle_hash}`",
        f"- **Git Commit**: `{payload['git_commit']}` | **Seed**: `{SEED}`",
        "",
        "> **Acceptance Gate Rule**: A candidate model is registered ONLY if its held-out test MAE improves upon the best baseline by strictly more than its cross-validation fold noise (`improvement > cv_noise`). Registration does NOT auto-activate (`is_active=False`).",
        "",
        "| Model | Status | Verdict | Demo Flag | Test MAE | Best Baseline (MAE) | Margin vs CV Noise | Notes |",
        "| --- | --- | --- | --- | ---: | --- | ---: | --- |",
    ]
    for r in summary_rows:
        mae_s = str(r["test_mae"]) if r["test_mae"] is not None else "n/a"
        b_s = f"{r['best_baseline_name']} ({r['best_baseline_mae']})" if r["best_baseline_name"] else "n/a"
        m_s = f"{r['margin_vs_baseline']:+.3f} (noise {r['cv_noise']})" if r["margin_vs_baseline"] is not None else "n/a"
        reason_clean = str(r["reason"] or "").replace("|", "/")
        lines.append(
            f"| **{r['title']}** (`{r['model_key']}`) | `{r['status']}` | `{r['verdict']}` | `{r['is_demo_trained']}` | {mae_s} | {b_s} | {m_s} | {reason_clean} |"
        )

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path, json_path
