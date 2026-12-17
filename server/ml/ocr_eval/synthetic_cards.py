"""Generate labelled synthetic AP Soil Health Card PNG & PDF specimens for OCR & quality-gate evaluation."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont


@dataclass
class SyntheticSoilCard:
    case_id: str
    bucket: str  # "clean" | "skew_noise" | "low_contrast" | "pdf_scan" | "blurry" | "glare" | "too_dark" | "cropped"
    expected_quality_pass: bool
    expected_issue: str | None
    content_type: str
    payload: bytes
    expected_fields: dict[str, Any] = field(default_factory=dict)


def _render_card_image(
    *,
    fields: dict[str, Any],
    size: tuple[int, int] = (860, 1080),
    skew_deg: float = 0.0,
    noise_std: float = 0.0,
    blur_radius: float = 0.0,
    glare_overlay: bool = False,
    darken_factor: float = 1.0,
    crop_margins: bool = False,
    low_contrast: bool = False,
) -> Image.Image:
    bg_lum = 248 if not low_contrast else 205
    ink_lum = 15 if not low_contrast else 65
    img = Image.new("L", size, bg_lum)
    draw = ImageDraw.Draw(img)

    font_title = ImageFont.load_default(size=24)
    font_body = ImageFont.load_default(size=21)

    # Border unless testing cropped-edges defect
    if not crop_margins:
        draw.rectangle([24, 24, size[0] - 24, size[1] - 24], outline=ink_lum + 40, width=2)

    lines = [
        "SOIL HEALTH CARD - ANDHRA PRADESH",
        f"Sample ID: {fields['sample_id']}",
        f"Lab: {fields['lab_name']}",
        f"Village: {fields['village_name']}",
        f"Survey No: {fields['survey_no']}",
        f"Date: {fields['sample_date']}",
        f"Soil Texture: {fields['soil_texture']}",
        f"pH: {fields['ph']}",
        f"EC: {fields['ec_ds_m']} dS/m",
        f"OC: {fields['organic_carbon_pct']} %",
        f"Nitrogen (N): {fields['nitrogen_kg_ha']} kg/ha",
        f"Phosphorus (P): {fields['phosphorus_kg_ha']} kg/ha",
        f"Potassium (K): {fields['potassium_kg_ha']} kg/ha",
        f"Zinc (Zn): {fields['zinc_ppm']} ppm",
    ]

    x_start = 4 if crop_margins else 60
    y = 8 if crop_margins else 64
    for idx, line in enumerate(lines):
        fnt = font_title if idx == 0 else font_body
        draw.text((x_start, y), line, fill=ink_lum, font=fnt)
        y += 58 if idx == 0 else 54

    if crop_margins:
        # Place heavy edge text clipped on two edges to represent a cropped frame
        draw.rectangle([0, 0, size[0], 4], fill=ink_lum)
        draw.rectangle([0, size[1] - 4, size[0], size[1]], fill=ink_lum)

    if abs(skew_deg) > 0.1:
        img = img.rotate(skew_deg, resample=Image.Resampling.BILINEAR, fillcolor=bg_lum)

    if blur_radius > 0.0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    arr = np.asarray(img, dtype=np.float32)

    if glare_overlay:
        # Simulate flash blowout washing out ink across center/upper-right of card
        arr[:, :] = np.clip(arr + 190.0, 253.0, 255.0)
    elif darken_factor < 1.0:
        arr = np.clip(arr * darken_factor, 0.0, 255.0)

    if noise_std > 0.0:
        rng = np.random.default_rng(42)
        arr = np.clip(arr + rng.normal(0.0, noise_std, size=arr.shape), 0.0, 255.0)

    return Image.fromarray(arr.astype(np.uint8), mode="L")


def _render_card_pdf(fields: dict[str, Any]) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(0, 10, text="SOIL HEALTH CARD - ANDHRA PRADESH", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    for row in [
        f"Sample ID: {fields['sample_id']}",
        f"Lab: {fields['lab_name']}",
        f"Village: {fields['village_name']}",
        f"Survey No: {fields['survey_no']}",
        f"Date: {fields['sample_date']}",
        f"Soil Texture: {fields['soil_texture']}",
        f"pH: {fields['ph']}",
        f"EC: {fields['ec_ds_m']} dS/m",
        f"OC: {fields['organic_carbon_pct']} %",
        f"Nitrogen (N): {fields['nitrogen_kg_ha']} kg/ha",
        f"Phosphorus (P): {fields['phosphorus_kg_ha']} kg/ha",
        f"Potassium (K): {fields['potassium_kg_ha']} kg/ha",
        f"Zinc (Zn): {fields['zinc_ppm']} ppm",
    ]:
        pdf.cell(0, 8, text=row, new_x="LMARGIN", new_y="NEXT")
    out = pdf.output()
    return bytes(out)


def generate_synthetic_soil_card_suite() -> list[SyntheticSoilCard]:
    """Build a reproducible labelled synthetic evaluation suite (explicitly demo-validated only)."""
    profiles = [
        {
            "sample_id": "SHC-AP-2026-101",
            "lab_name": "KVK Ghantasala Soil Lab",
            "village_name": "Pamidimukkala",
            "survey_no": "142/2A",
            "sample_date": "2026-10-14",
            "soil_texture": "Clay Loam",
            "ph": 7.4,
            "ec_ds_m": 0.68,
            "organic_carbon_pct": 0.56,
            "nitrogen_kg_ha": 245.0,
            "phosphorus_kg_ha": 28.0,
            "potassium_kg_ha": 310.0,
            "zinc_ppm": 0.85,
        },
        {
            "sample_id": "SHC-AP-2026-204",
            "lab_name": "ANGRAU Guntur Regional Lab",
            "village_name": "Kankipadu",
            "survey_no": "88/B",
            "sample_date": "2026-09-22",
            "soil_texture": "Black Cotton",
            "ph": 7.9,
            "ec_ds_m": 1.15,
            "organic_carbon_pct": 0.48,
            "nitrogen_kg_ha": 198.0,
            "phosphorus_kg_ha": 22.0,
            "potassium_kg_ha": 340.0,
            "zinc_ppm": 0.62,
        },
        {
            "sample_id": "SHC-AP-2026-309",
            "lab_name": "Machilipatnam Coastal Lab",
            "village_name": "Avanigadda",
            "survey_no": "51/3",
            "sample_date": "2026-11-02",
            "soil_texture": "Alluvial Silt",
            "ph": 8.1,
            "ec_ds_m": 2.45,
            "organic_carbon_pct": 0.42,
            "nitrogen_kg_ha": 212.0,
            "phosphorus_kg_ha": 19.0,
            "potassium_kg_ha": 285.0,
            "zinc_ppm": 0.54,
        },
        {
            "sample_id": "SHC-AP-2026-412",
            "lab_name": "Nandyal Krishi Kendra Lab",
            "village_name": "Atmakur",
            "survey_no": "210/1",
            "sample_date": "2026-10-05",
            "soil_texture": "Red Sandy Loam",
            "ph": 6.6,
            "ec_ds_m": 0.41,
            "organic_carbon_pct": 0.39,
            "nitrogen_kg_ha": 175.0,
            "phosphorus_kg_ha": 24.0,
            "potassium_kg_ha": 220.0,
            "zinc_ppm": 0.71,
        },
    ]

    cases: list[SyntheticSoilCard] = []

    def _to_png_bytes(img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    # 1. Clean scans (4 PNG + 2 PDF)
    for idx, prof in enumerate(profiles, start=1):
        clean_img = _render_card_image(fields=prof)
        cases.append(
            SyntheticSoilCard(
                case_id=f"clean-png-{idx}",
                bucket="clean",
                expected_quality_pass=True,
                expected_issue=None,
                content_type="image/png",
                payload=_to_png_bytes(clean_img),
                expected_fields=prof,
            )
        )

    for idx, prof in enumerate(profiles[:2], start=1):
        cases.append(
            SyntheticSoilCard(
                case_id=f"clean-pdf-{idx}",
                bucket="pdf_scan",
                expected_quality_pass=True,
                expected_issue=None,
                content_type="application/pdf",
                payload=_render_card_pdf(prof),
                expected_fields=prof,
            )
        )

    # 2. Tilted & slightly noisy smartphone photos (should pass quality gate + extract cleanly)
    for idx, prof in enumerate(profiles[:2], start=1):
        skew_img = _render_card_image(fields=prof, skew_deg=2.8 if idx == 1 else -2.5, noise_std=3.0)
        cases.append(
            SyntheticSoilCard(
                case_id=f"skew-noise-{idx}",
                bucket="skew_noise",
                expected_quality_pass=True,
                expected_issue=None,
                content_type="image/png",
                payload=_to_png_bytes(skew_img),
                expected_fields=prof,
            )
        )

    # 3. Overcast lower-contrast scan
    lc_img = _render_card_image(fields=profiles[2], low_contrast=True)
    cases.append(
        SyntheticSoilCard(
            case_id="low-contrast-1",
            bucket="low_contrast",
            expected_quality_pass=True,
            expected_issue=None,
            content_type="image/png",
            payload=_to_png_bytes(lc_img),
            expected_fields=profiles[2],
        )
    )

    # 4. Quality-gate failure cases
    blur_img = _render_card_image(fields=profiles[0], blur_radius=4.0)
    cases.append(
        SyntheticSoilCard(
            case_id="defect-blurry",
            bucket="blurry",
            expected_quality_pass=False,
            expected_issue="blurry",
            content_type="image/png",
            payload=_to_png_bytes(blur_img),
            expected_fields={},
        )
    )

    glare_img = _render_card_image(fields=profiles[0], glare_overlay=True)
    cases.append(
        SyntheticSoilCard(
            case_id="defect-glare",
            bucket="glare",
            expected_quality_pass=False,
            expected_issue="glare",
            content_type="image/png",
            payload=_to_png_bytes(glare_img),
            expected_fields={},
        )
    )

    dark_img = _render_card_image(fields=profiles[0], darken_factor=0.14)
    cases.append(
        SyntheticSoilCard(
            case_id="defect-dark",
            bucket="too_dark",
            expected_quality_pass=False,
            expected_issue="too_dark",
            content_type="image/png",
            payload=_to_png_bytes(dark_img),
            expected_fields={},
        )
    )

    tiny_img = _render_card_image(fields=profiles[0], size=(240, 300))
    cases.append(
        SyntheticSoilCard(
            case_id="defect-low-res",
            bucket="low_resolution",
            expected_quality_pass=False,
            expected_issue="low_resolution",
            content_type="image/png",
            payload=_to_png_bytes(tiny_img),
            expected_fields={},
        )
    )

    crop_img = _render_card_image(fields=profiles[0], crop_margins=True)
    cases.append(
        SyntheticSoilCard(
            case_id="defect-cropped",
            bucket="cropped",
            expected_quality_pass=False,
            expected_issue="cropped_edges",
            content_type="image/png",
            payload=_to_png_bytes(crop_img),
            expected_fields={},
        )
    )

    return cases
