"""Modular OCR & image quality-gate package for Soil Health Card & field verification uploads."""

from app.ocr.pipeline import SoilOCRReportOutput, run_soil_report_ocr_pipeline
from app.ocr.quality import QualityGateResult, evaluate_image_quality

__all__ = [
    "QualityGateResult",
    "SoilOCRReportOutput",
    "evaluate_image_quality",
    "run_soil_report_ocr_pipeline",
]
