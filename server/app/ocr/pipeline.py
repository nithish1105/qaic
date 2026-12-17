"""End-to-end Soil Report OCR pipeline: quality gate -> preprocess -> OCR -> extraction."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.ocr.extractor import SoilFieldExtraction, extract_soil_fields
from app.ocr.preprocess import preprocess_image_bytes
from app.ocr.providers import OCRResult, get_ocr_provider
from app.ocr.quality import QualityGateResult, evaluate_image_quality


@dataclass
class SoilOCRReportOutput:
    quality_gate: QualityGateResult
    preprocessing: dict[str, Any] = field(default_factory=dict)
    ocr: OCRResult | None = None
    extraction: SoilFieldExtraction | None = None
    ocr_status: str = "pending"
    assist_note: str = ""


def run_soil_report_ocr_pipeline(
    *,
    payload: bytes,
    content_type: str,
    settings: Settings | None = None,
    bypass_quality_gate: bool = False,
) -> SoilOCRReportOutput:
    """Run image quality checks, preprocessing, OCR recognition, and field parsing."""
    q_res = evaluate_image_quality(payload, content_type)
    if not q_res.passed and not bypass_quality_gate:
        tip = q_res.tips_en[0] if q_res.tips_en else "Please upload a clearer photo."
        return SoilOCRReportOutput(
            quality_gate=q_res,
            ocr_status="quality_rejected",
            assist_note=f"Assistive check flagged photo quality issue(s): {', '.join(q_res.issues)}. {tip}",
        )

    prep_img = None
    prep_meta: dict[str, Any] = {"format": content_type}
    if (content_type or "").lower() != "application/pdf":
        prep_img, prep_meta = preprocess_image_bytes(payload)

    provider = get_ocr_provider(settings)
    ocr_res = provider.recognize(raw_payload=payload, content_type=content_type, preprocessed_image=prep_img)
    ext = extract_soil_fields(ocr_res)

    field_cnt = len(ext.fields)
    if field_cnt >= 3:
        status = "extracted"
        note = (
            f"Assistive OCR ({provider.name}, demo-validated only) extracted {field_cnt} field(s) "
            f"at {int(ext.overall_confidence * 100)}% confidence. Confirm highlighted values."
        )
    elif field_cnt > 0:
        status = "partial"
        note = (
            f"Assistive OCR ({provider.name}, demo-validated only) found {field_cnt} field(s). "
            "Fill or correct any missing fields below."
        )
    else:
        status = "needs_manual_entry"
        note = (
            "No printed Soil Health Card parameters could be extracted automatically. "
            "You can still submit and type pH, EC, or soil type below."
        )

    return SoilOCRReportOutput(
        quality_gate=q_res,
        preprocessing=prep_meta,
        ocr=ocr_res,
        extraction=ext,
        ocr_status=status,
        assist_note=note,
    )
