"""Regex + layout heuristics to parse Indian Soil Health Card fields with per-field confidence & range checks."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.ocr.providers import OCRResult, OCRTextSpan

SOIL_TEXTURE_CANONICAL: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"black\s*cotton|vertisol|regur", re.I), "Black Cotton"),
    (re.compile(r"clay\s*loam", re.I), "Clay Loam"),
    (re.compile(r"sandy\s*clay\s*loam", re.I), "Sandy Clay Loam"),
    (re.compile(r"red\s*sandy\s*loam|red\s*loam", re.I), "Red Sandy Loam"),
    (re.compile(r"alluvial\s*silt|silt\s*loam", re.I), "Alluvial Silt"),
    (re.compile(r"sandy\s*loam", re.I), "Sandy Loam"),
    (re.compile(r"\bloam\b|loamy", re.I), "Loamy"),
    (re.compile(r"\bclay\b", re.I), "Clay"),
    (re.compile(r"\bsandy\b|\bsand\b", re.I), "Sandy"),
]


@dataclass
class SoilFieldExtraction:
    fields: dict[str, Any] = field(default_factory=dict)
    confidences: dict[str, float] = field(default_factory=dict)
    boxes: list[dict[str, Any]] = field(default_factory=list)
    validation_warnings: list[str] = field(default_factory=list)
    overall_confidence: float = 0.0
    sample_id_extracted: str | None = None
    sample_date_parsed: datetime | None = None


def _clean_numeric_ocr(raw: str) -> str:
    """Fix common pixel-OCR digit lookalikes strictly inside numeric tokens."""
    return (
        raw.replace("O", "0")
        .replace("o", "0")
        .replace("l", "1")
        .replace("I", "1")
        .replace("S", "5")
        .replace(",", ".")
    )


def _match_num(text: str, pattern: re.Pattern[str]) -> float | None:
    m = pattern.search(text)
    if not m:
        return None
    cleaned = _clean_numeric_ocr(m.group(1))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _match_str(text: str, pattern: re.Pattern[str]) -> str | None:
    m = pattern.search(text)
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(1)).strip(" :-")


def extract_soil_fields(ocr: OCRResult) -> SoilFieldExtraction:
    """Parse pH, EC, OC, N/P/K, micronutrients, texture, lab, sample_id & date + warnings."""
    fields: dict[str, Any] = {}
    confidences: dict[str, float] = {}
    boxes: list[dict[str, Any]] = []

    spans = ocr.spans or [OCRTextSpan(text=ln, bbox=[0.05, 0.1, 0.95, 0.15], confidence=0.75) for ln in ocr.raw_text.splitlines() if ln.strip()]

    num_rules: list[tuple[str, re.Pattern[str]]] = [
        ("ph", re.compile(r"\bp[\s\.]*H\b[\s:=]*([0-9OlI,\.]{1,6})", re.I)),
        ("ec_ds_m", re.compile(r"\b(?:EC|Electrical\s*Conductivity)\b[^0-9OlI]{0,12}([0-9OlI,\.]{1,6})", re.I)),
        ("organic_carbon_pct", re.compile(r"\b(?:OC|Organic\s*Carbon)\b[^0-9OlI]{0,14}([0-9OlI,\.]{1,6})", re.I)),
        ("nitrogen_kg_ha", re.compile(r"\b(?:N|Nitrogen)\b[\s:=()a-zA-Z/]{0,12}([0-9OlI,\.]{1,7})", re.I)),
        ("phosphorus_kg_ha", re.compile(r"\b(?:P|Phosphorus)\b[\s:=()a-zA-Z/]{0,12}([0-9OlI,\.]{1,7})", re.I)),
        ("potassium_kg_ha", re.compile(r"\b(?:K|Potassium)\b[\s:=()a-zA-Z/]{0,12}([0-9OlI,\.]{1,7})", re.I)),
        ("zinc_ppm", re.compile(r"\b(?:Zn|Zinc)\b[^0-9OlI]{0,10}([0-9OlI,\.]{1,6})", re.I)),
        ("boron_ppm", re.compile(r"\b(?:B|Boron)\b[^0-9OlI]{0,10}([0-9OlI,\.]{1,6})", re.I)),
        ("iron_ppm", re.compile(r"\b(?:Fe|Iron)\b[^0-9OlI]{0,10}([0-9OlI,\.]{1,6})", re.I)),
        ("moisture_pct", re.compile(r"\bMoisture\b[^0-9OlI]{0,10}([0-9OlI,\.]{1,6})", re.I)),
    ]

    sample_id_re = re.compile(r"\b(?:Sample\s*[I1l]?D|SHC\s*ID|Card\s*No)\s*[:=#-]?\s*([A-Z0-9][A-Z0-9\.-]{4,32})", re.I)
    sample_id_fallback = re.compile(r"\b(SHC[-\.][A-Z0-9\.-]{4,28})\b", re.I)
    date_re = re.compile(r"\b(?:Date|Sample\s*Date)\s*[:=-]?\s*(\d{4}[-\./]\d{2}[-\./]\d{2}|\d{2}[/\-\.]\d{2}[/\-\.]\d{4})", re.I)
    lab_re = re.compile(r"\b(?:Lab|Laboratory)\s*[:=-]\s*(.+)$", re.I)
    village_re = re.compile(r"\b(?:Village)\s*[:=-]\s*([A-Za-z0-9\s\-]{2,48})", re.I)
    survey_re = re.compile(r"\b(?:Survey\s*No|Survey)\s*[:=#-]?\s*([A-Za-z0-9/\-]{1,24})", re.I)

    def _record(key: str, val: Any, span: OCRTextSpan, conf_boost: float = 0.0) -> None:
        if key in fields and fields[key] is not None:
            return
        fields[key] = val
        conf = round(max(0.25, min(0.99, span.confidence + conf_boost)), 3)
        confidences[key] = conf
        boxes.append(
            {
                "field": key,
                "value": val,
                "confidence": conf,
                "bbox": span.bbox,
                "raw_line": span.text,
            }
        )

    for sp in spans:
        line = sp.text
        for key, pat in num_rules:
            val = _match_num(line, pat)
            if val is not None:
                _record(key, round(val, 2), sp)

        for pat, canonical in SOIL_TEXTURE_CANONICAL:
            if pat.search(line):
                _record("soil_texture", canonical, sp)
                break

        sid = _match_str(line, sample_id_re) or _match_str(line, sample_id_fallback)
        if sid:
            norm_sid = re.sub(r"\.+", "-", sid.upper()).strip("-")
            _record("sample_id", norm_sid, sp)

        d_str = _match_str(line, date_re)
        if d_str:
            _record("sample_date", d_str.replace(".", "-"), sp)

        lab = _match_str(line, lab_re)
        if lab:
            _record("lab_name", lab[:80], sp)

        vname = _match_str(line, village_re)
        if vname:
            _record("village_name", vname[:60], sp)

        sno = _match_str(line, survey_re)
        if sno:
            _record("survey_no", sno[:24], sp)

    # Check plausability / range warnings (never block farmer upload; advise admin review)
    warnings: list[str] = []
    if "ph" in fields and not (3.5 <= float(fields["ph"]) <= 10.5):
        warnings.append(f"Extracted soil pH ({fields['ph']}) is outside expected 3.5–10.5 agronomic range.")
    if "ec_ds_m" in fields and not (0.0 <= float(fields["ec_ds_m"]) <= 12.0):
        warnings.append(f"Extracted EC ({fields['ec_ds_m']} dS/m) is unusually high; confirm decimal placement.")
    if "organic_carbon_pct" in fields and not (0.0 <= float(fields["organic_carbon_pct"]) <= 5.0):
        warnings.append(f"Extracted Organic Carbon ({fields['organic_carbon_pct']}%) exceeds typical 0–5% mineral soil range.")

    parsed_dt: datetime | None = None
    if "sample_date" in fields:
        raw_d = str(fields["sample_date"]).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                parsed_dt = datetime.strptime(raw_d, fmt).replace(tzinfo=timezone.utc)
                fields["sample_date"] = parsed_dt.date().isoformat()
                break
            except ValueError:
                continue
        if parsed_dt is not None:
            now = datetime.now(timezone.utc)
            if parsed_dt > now:
                warnings.append("Sample date on report appears in the future; confirm printed year.")
            elif (now - parsed_dt).days > 365:
                warnings.append(f"Soil report sample date ({fields['sample_date']}) is older than 12 months.")

    overall = round(sum(confidences.values()) / len(confidences), 3) if confidences else 0.0
    return SoilFieldExtraction(
        fields=fields,
        confidences=confidences,
        boxes=boxes,
        validation_warnings=warnings,
        overall_confidence=overall,
        sample_id_extracted=fields.get("sample_id"),
        sample_date_parsed=parsed_dt,
    )
