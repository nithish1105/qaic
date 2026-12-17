"""Benchmark evaluation harness for Soil Health Card OCR & quality gate (demo-validated only)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.ocr.pipeline import run_soil_report_ocr_pipeline
from ml.ocr_eval.synthetic_cards import generate_synthetic_soil_card_suite

EVALUATED_NUMERIC_FIELDS: list[tuple[str, float]] = [
    ("ph", 0.15),
    ("ec_ds_m", 0.15),
    ("organic_carbon_pct", 0.1),
    ("nitrogen_kg_ha", 5.0),
    ("phosphorus_kg_ha", 3.0),
    ("potassium_kg_ha", 5.0),
]

EVALUATED_TEXT_FIELDS = ["soil_texture", "sample_id", "sample_date"]


def evaluate_ocr_suite(*, save_json_path: Path | None = None) -> dict[str, Any]:
    """Run synthetic Soil Health Card evaluation and report honest metrics."""
    settings = Settings()
    suite = generate_synthetic_soil_card_suite()

    quality_correct = 0
    quality_total = len(suite)
    field_hits = 0
    field_total = 0
    per_field_stats: dict[str, dict[str, int]] = {
        k: {"hits": 0, "total": 0}
        for k in ([f[0] for f in EVALUATED_NUMERIC_FIELDS] + EVALUATED_TEXT_FIELDS)
    }
    case_details: list[dict[str, Any]] = []

    for case in suite:
        out = run_soil_report_ocr_pipeline(
            payload=case.payload,
            content_type=case.content_type,
            settings=settings,
        )
        q_ok = out.quality_gate.passed == case.expected_quality_pass
        if case.expected_issue is not None:
            q_ok = q_ok and (case.expected_issue in out.quality_gate.issues)
        if q_ok:
            quality_correct += 1

        matched_fields: dict[str, bool] = {}
        extracted = out.extraction.fields if out.extraction else {}

        if case.expected_quality_pass and case.expected_fields:
            for key, tol in EVALUATED_NUMERIC_FIELDS:
                exp = case.expected_fields.get(key)
                if exp is None:
                    continue
                field_total += 1
                per_field_stats[key]["total"] += 1
                got = extracted.get(key)
                ok = isinstance(got, (int, float)) and abs(float(got) - float(exp)) <= tol
                matched_fields[key] = ok
                if ok:
                    field_hits += 1
                    per_field_stats[key]["hits"] += 1

            for key in EVALUATED_TEXT_FIELDS:
                exp = case.expected_fields.get(key)
                if exp is None:
                    continue
                field_total += 1
                per_field_stats[key]["total"] += 1
                got = str(extracted.get(key) or "").strip().lower()
                ok = got == str(exp).strip().lower()
                matched_fields[key] = ok
                if ok:
                    field_hits += 1
                    per_field_stats[key]["hits"] += 1

        case_details.append(
            {
                "case_id": case.case_id,
                "bucket": case.bucket,
                "quality_passed": out.quality_gate.passed,
                "quality_issues": out.quality_gate.issues,
                "quality_correct": q_ok,
                "ocr_status": out.ocr_status,
                "overall_confidence": out.extraction.overall_confidence if out.extraction else 0.0,
                "matched_fields": matched_fields,
                "extracted_fields": extracted,
                "raw_text": out.ocr.raw_text if out.ocr else "",
            }
        )

    summary = {
        "evaluation_label": "demo-validated only (synthetic Soil Health Card evaluation set)",
        "provider": "local_structured_ocr",
        "cases_total": quality_total,
        "quality_gate_accuracy": round(quality_correct / max(1, quality_total), 4),
        "field_extraction_accuracy": round(field_hits / max(1, field_total), 4),
        "field_hits": field_hits,
        "field_total": field_total,
        "per_field_accuracy": {
            k: round(v["hits"] / max(1, v["total"]), 4) for k, v in per_field_stats.items()
        },
        "caveat": (
            "Measured on synthetic computer-rendered Soil Health Cards (clean, skewed/noisy, low-contrast, PDF, "
            "and controlled defect simulations). Not calibrated on handwritten or creased field laboratory cards; "
            "all OCR outputs require farmer review and water_admin verification."
        ),
        "cases": case_details,
    }
    if save_json_path is not None:
        save_json_path.parent.mkdir(parents=True, exist_ok=True)
        save_json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    out_file = Path(__file__).resolve().parent / "latest_eval_report.json"
    rep = evaluate_ocr_suite(save_json_path=out_file)
    print(json.dumps({k: v for k, v in rep.items() if k != "cases"}, indent=2))
