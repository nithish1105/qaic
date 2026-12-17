"""Single reproducible entrypoint (`python -m ml.run_all`) running audit, pipeline, training, validation & registry."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.db.base import get_engine, get_session_factory
from app.db.triggers import ensure_sqlite_schema_and_triggers
from app.main import ensure_roles_seeded
from app.models.demand import MLModelRegistry
from ml.audit_datasets import DEFAULT_DATASETS_DIR, DEFAULT_REPORTS_DIR, run_audit
from ml.models.common import DEFAULT_ARTIFACTS_DIR
from ml.models.model_a_demand import train_model_a_demand
from ml.models.model_c_rainfall import train_model_c_rainfall
from ml.models.model_e_groundwater import train_model_e_groundwater
from ml.models.untrainable_reports import write_training_summary, write_untrained_model_reports
from ml.pipeline.features import DEFAULT_FEATURES_DIR, build_all_feature_tables


async def register_accepted_models_in_db(reports: list[dict[str, Any]]) -> list[str]:
    """Idempotently register ONLY validation-accepted models in MLModelRegistry (never auto-activating)."""
    settings = get_settings()
    engine = get_engine(settings)
    if not settings.is_postgres:
        await ensure_sqlite_schema_and_triggers(engine)
    await ensure_roles_seeded(settings)

    factory = get_session_factory(settings)
    registered_keys: list[str] = []
    async with factory() as db:
        for rep in reports:
            acc = rep.get("acceptance") or {}
            if not acc.get("accepted"):
                continue

            model_key = str(rep["model_key"])
            version = str(rep["version"])
            metrics_payload = {
                **(rep.get("test_metrics") or {}),
                "verdict": acc.get("verdict"),
                "best_baseline_name": acc.get("best_baseline_name"),
                "best_baseline_mae": acc.get("best_baseline_mae"),
                "improvement_mae": acc.get("improvement_mae"),
                "cv_noise": acc.get("cv_noise"),
                "bootstrap_ci95": rep.get("test_bootstrap_ci95"),
                "comparison_table": rep.get("comparison_table"),
                "data_version_hash": rep.get("data_version_hash"),
                "git_commit": rep.get("git_commit"),
                "label_warning": rep.get("label_warning"),
            }
            if rep.get("empirical_interval_coverage_80") is not None:
                metrics_payload["conformal_80_coverage"] = rep["empirical_interval_coverage_80"]
            if rep.get("pinball_scores"):
                metrics_payload["pinball_scores"] = rep["pinball_scores"]
                metrics_payload["record_years"] = rep.get("record_years")
            if rep.get("mann_kendall_summary"):
                metrics_payload["mann_kendall_summary"] = rep["mann_kendall_summary"]

            feat_imp = rep.get("feature_importance") or {}
            if rep.get("shap_summary"):
                metrics_payload["shap_summary"] = rep["shap_summary"]

            existing = (
                await db.execute(
                    select(MLModelRegistry).where(
                        MLModelRegistry.model_key == model_key,
                        MLModelRegistry.version == version,
                    )
                )
            ).scalar_one_or_none()

            win_start = datetime.fromisoformat(str(rep["data_window_start"])).astimezone(timezone.utc)
            win_end = datetime.fromisoformat(str(rep["data_window_end"])).astimezone(timezone.utc)

            if existing is None:
                db.add(
                    MLModelRegistry(
                        model_key=model_key,
                        title=str(rep["title"]),
                        version=version,
                        algorithm=str(rep["algorithm"])[:80],
                        training_mode=str(rep["training_mode"]),
                        is_demo_trained=bool(rep["is_demo_trained"]),
                        is_active=False,  # Strictly requires explicit human analyst/admin activation
                        data_window_start=win_start,
                        data_window_end=win_end,
                        feature_names_json=list(rep.get("features") or []),
                        training_baseline_stats_json=dict(rep.get("feature_ranges") or {}),
                        metrics_json=metrics_payload,
                        feature_importance_json=feat_imp,
                        artifact_path=str(rep.get("artifact_path") or ""),
                        notes=str(rep.get("label_warning") or ""),
                    )
                )
            else:
                existing.metrics_json = metrics_payload
                existing.training_baseline_stats_json = dict(rep.get("feature_ranges") or {})
                existing.feature_importance_json = feat_imp
                existing.artifact_path = str(rep.get("artifact_path") or "")
                existing.notes = str(rep.get("label_warning") or "")
            registered_keys.append(f"{model_key}:{version}")

        await db.commit()
    await engine.dispose()
    return registered_keys


def run_pipeline_and_training(
    *,
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    features_dir: Path = DEFAULT_FEATURES_DIR,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    fast_mode: bool = False,
    skip_db: bool = False,
) -> dict[str, Any]:
    """Execute end-to-end Audit -> Pipeline -> Model Training/Validation -> Registry."""
    audit = run_audit(datasets_dir=datasets_dir, reports_dir=reports_dir)
    bundle_hash = str(audit["summary"]["bundle_checksum_sha256"])
    version_tag = f"{'fast-' if fast_mode else ''}ds-{bundle_hash[:8]}"

    pipe_res = build_all_feature_tables(
        datasets_dir=datasets_dir,
        features_dir=features_dir,
        max_demand_villages=18 if fast_mode else None,
    )
    tables = pipe_res["tables"]

    trained_reports: list[dict[str, Any]] = []
    if audit["model_readiness"]["Model A (Crop-Water Demand)"]["trainable"]:
        trained_reports.append(
            train_model_a_demand(
                tables["demand_features"]["df"],
                data_version_hash=tables["demand_features"]["manifest"]["data_version_hash"],
                version_tag=version_tag,
                artifacts_dir=artifacts_dir,
                reports_dir=reports_dir,
                fast_mode=fast_mode,
            )
        )
    if audit["model_readiness"]["Model C (Rainfall & Reservoir-Inflow Trend)"]["trainable"]:
        trained_reports.append(
            train_model_c_rainfall(
                tables["rainfall_monthly"]["df"],
                data_version_hash=tables["rainfall_monthly"]["manifest"]["data_version_hash"],
                version_tag=version_tag,
                artifacts_dir=artifacts_dir,
                reports_dir=reports_dir,
            )
        )
    if audit["model_readiness"]["Model E (Groundwater Trend & Forecasting)"]["trainable"]:
        trained_reports.append(
            train_model_e_groundwater(
                tables["groundwater_quarterly"]["df"],
                data_version_hash=tables["groundwater_quarterly"]["manifest"]["data_version_hash"],
                version_tag=version_tag,
                artifacts_dir=artifacts_dir,
                reports_dir=reports_dir,
            )
        )

    untrained = write_untrained_model_reports(reports_dir=reports_dir)
    summary_md, summary_json = write_training_summary(
        trained_reports=trained_reports,
        untrained_reports=untrained,
        audit_bundle_hash=bundle_hash,
        reports_dir=reports_dir,
    )

    # Save reproducible environment lockfile alongside registry artifacts
    import importlib.metadata

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    locked_pkgs = sorted(
        f"{dist.metadata['Name']}=={dist.version}"
        for dist in importlib.metadata.distributions()
        if dist.metadata.get("Name")
    )
    (artifacts_dir / "requirements-lock.txt").write_text("\n".join(locked_pkgs) + "\n", encoding="utf-8")

    registered: list[str] = []
    if not skip_db:
        registered = asyncio.run(register_accepted_models_in_db(trained_reports))

    return {
        "audit": audit,
        "version_tag": version_tag,
        "trained_reports": trained_reports,
        "untrained_reports": untrained,
        "summary_md": str(summary_md),
        "summary_json": str(summary_json),
        "registered_in_db": registered,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full Q-WATER AP dataset audit, ML pipeline & validation.")
    parser.add_argument("--fast", action="store_true", help="Run CI fast subset sampling.")
    parser.add_argument("--skip-db", action="store_true", help="Skip DB registration.")
    parser.add_argument("--datasets-dir", type=Path, default=DEFAULT_DATASETS_DIR)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR)
    args = parser.parse_args()

    out = run_pipeline_and_training(
        datasets_dir=args.datasets_dir,
        reports_dir=args.reports_dir,
        fast_mode=args.fast,
        skip_db=args.skip_db,
    )
    print(f"Run completed cleanly (version={out['version_tag']}).")
    for rep in out["trained_reports"]:
        acc = rep["acceptance"]
        print(
            f"- {rep['model_key']}: status={rep['status']} verdict={acc['verdict']} "
            f"test_mae={acc['model_mae']} vs best_baseline({acc['best_baseline_name']}={acc['best_baseline_mae']}) "
            f"[margin={acc['improvement_mae']:+.3f}, cv_noise={acc['cv_noise']}]"
        )
    print(f"Registered in MLModelRegistry (inactive pending approval): {out['registered_in_db']}")
    print(f"Summary written to: {out['summary_md']}")


if __name__ == "__main__":
    main()
