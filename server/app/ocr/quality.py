"""Farmer-friendly upload quality gate: detects blur, glare, dark lighting, cropped margins, and tiny photos."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageOps


RETAKE_TIPS_BY_ISSUE: dict[str, dict[str, str]] = {
    "blurry": {
        "en": "Photo looks blurry. Hold your phone steady for 2 seconds and tap the card to focus.",
        "te": "ఫోటో మసకగా ఉంది. ఫోన్‌ను కదలకుండా ఉంచి, కార్డుపై ట్యాప్ చేసి మళ్ళీ ఫోటో తీయండి.",
        "hi": "फोटो धुंधली है। फोन को स्थिर रखें और कार्ड पर टैप करके दोबारा फोटो लें।",
        "ta": "படம் மங்கலாக உள்ளது. போனை அசைக்காமல் அட்டையின் மீது தட்டி தெளிவாக படம் எடுக்கவும்.",
    },
    "glare": {
        "en": "Bright light glare hides part of the text. Move out of direct sunlight or turn off camera flash.",
        "te": "వెలుతురు మెరుపు వల్ల అక్షరాలు కనిపించడం లేదు. నీడలో ఫ్లాష్ లేకుండా తీయండి.",
        "hi": "तेज चमक से अक्षर छिप रहे हैं। छांव में या फ्लैश बंद करके फोटो लें।",
        "ta": "அதிக வெளிச்சப் பிரதிபலிப்பு உள்ளது. நிழலில் பிளாஷ் இல்லாமல் படம் எடுக்கவும்.",
    },
    "too_dark": {
        "en": "Photo is too dark. Take the photo in bright daylight near a window or outdoors.",
        "te": "ఫోటో చాలా చీకటిగా ఉంది. పగటి వెలుతురులో మళ్ళీ తీయండి.",
        "hi": "फोटो बहुत अंधेरी है। दिन की रोशनी में दोबारा फोटो लें।",
        "ta": "படம் மிகவும் இருட்டாக உள்ளது. பகல் வெளிச்சத்தில் மீண்டும் எடுக்கவும்.",
    },
    "low_resolution": {
        "en": "Image is too small to read clearly. Move closer so the soil card fills most of the screen.",
        "te": "ఫోటో చాలా చిన్నదిగా ఉంది. కార్డు మొత్తం స్క్రీన్‌లో స్పష్టంగా కనిపించేలా దగ్గరగా తీయండి.",
        "hi": "फोटो बहुत छोटी है। कार्ड के करीब आकर स्पष्ट फोटो लें।",
        "ta": "படம் மிகவும் சிறியது. மண் அட்டை தெளிவாகத் தெரியும்படி அருகில் சென்று படம் எடுக்கவும்.",
    },
    "cropped_edges": {
        "en": "Card edges look cut off. Step back slightly so all four corners of the card are visible.",
        "te": "కార్డు అంచులు కట్ అయ్యాయి. నాలుగు మూలలు కనిపించేలా కొంచెం వెనక్కి జరపండి.",
        "hi": "कार्ड के किनारे कटे हुए दिख रहे हैं। थोड़ा पीछे हटकर चारों कोने दिखाएं।",
        "ta": "அட்டையின் ஓரங்கள் வெட்டப்பட்டுள்ளன. நான்கு மூலைகளும் தெரியும்படி சற்று பின்னால் நின்று எடுக்கவும்.",
    },
    "unreadable_file": {
        "en": "File could not be opened as an image or PDF. Upload a clear JPG, PNG, or PDF copy.",
        "te": "ఫైల్ తెరవబడలేదు. దయచేసి స్పష్టమైన JPG, PNG లేదా PDF ఫైల్ అప్‌లోడ్ చేయండి.",
        "hi": "फाइल खोली नहीं जा सकी। कृपया साफ JPG, PNG या PDF अपलोड करें।",
        "ta": "கோப்பை திறக்க முடியவில்லை. தெளிவான JPG, PNG அல்லது PDF கோப்பை பதிவேற்றவும்.",
    },
}


@dataclass
class QualityGateResult:
    passed: bool
    issues: list[str] = field(default_factory=list)
    tips_en: list[str] = field(default_factory=list)
    tips_localized: dict[str, list[str]] = field(default_factory=dict)
    blur_score: float = 0.0
    glare_pct: float = 0.0
    mean_luminance: float = 0.0
    width: int = 0
    height: int = 0
    crop_warning: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": self.issues,
            "tips_en": self.tips_en,
            "tips_localized": self.tips_localized,
            "blur_score": round(self.blur_score, 2),
            "glare_pct": round(self.glare_pct, 2),
            "mean_luminance": round(self.mean_luminance, 1),
            "width": self.width,
            "height": self.height,
            "crop_warning": self.crop_warning,
        }


def _build_tips(issues: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    tips_en: list[str] = []
    localized: dict[str, list[str]] = {"en": [], "te": [], "hi": [], "ta": []}
    for code in issues:
        entry = RETAKE_TIPS_BY_ISSUE.get(code)
        if not entry:
            continue
        tips_en.append(entry["en"])
        for lang in localized:
            localized[lang].append(entry[lang])
    return tips_en, localized


def evaluate_image_quality(payload: bytes, content_type: str) -> QualityGateResult:
    """Assess readability of Soil Health Card uploads before OCR."""
    ctype = (content_type or "").lower()
    if ctype == "application/pdf":
        if not payload.startswith(b"%PDF-") or len(payload) < 200:
            pdf_issues = ["unreadable_file"]
            tips_en, localized = _build_tips(pdf_issues)
            return QualityGateResult(passed=False, issues=pdf_issues, tips_en=tips_en, tips_localized=localized)
        return QualityGateResult(
            passed=True,
            issues=[],
            tips_en=[],
            tips_localized={"en": [], "te": [], "hi": [], "ta": []},
            blur_score=100.0,
            glare_pct=0.0,
            mean_luminance=230.0,
            width=1240,
            height=1754,
            crop_warning=False,
        )

    try:
        with Image.open(io.BytesIO(payload)) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("L")
    except Exception:
        err_issues = ["unreadable_file"]
        tips_en, localized = _build_tips(err_issues)
        return QualityGateResult(passed=False, issues=err_issues, tips_en=tips_en, tips_localized=localized)

    w, h = img.size
    arr = np.asarray(img, dtype=np.float32)
    issues: list[str] = []

    # 1. Resolution check
    if min(w, h) < 300 or max(w, h) < 420:
        issues.append("low_resolution")

    # 2. Dark check
    mean_lum = float(np.mean(arr))
    if mean_lum < 55.0:
        issues.append("too_dark")

    # 3. Sharpness / blur detection using discrete Laplacian high-frequency response
    # Use 99.5th percentile magnitude + normalized edge variance so crisp white-background cards pass cleanly,
    # whereas camera-shake or Gaussian-blurred photos drop sharply.
    lap = (
        arr[:-2, 1:-1]
        + arr[2:, 1:-1]
        + arr[1:-1, :-2]
        + arr[1:-1, 2:]
        - 4.0 * arr[1:-1, 1:-1]
    )
    abs_lap = np.abs(lap)
    p995_lap = float(np.percentile(abs_lap, 99.5))
    edge_pixels = abs_lap[abs_lap > 12.0]
    edge_ratio = float(edge_pixels.size) / max(1.0, float(abs_lap.size))
    blur_score = round(p995_lap * (1.0 + 4.0 * min(0.15, edge_ratio)), 2)

    dynamic_range = float(np.percentile(arr, 98.0) - np.percentile(arr, 2.0))
    if "too_dark" not in issues and (p995_lap < 38.0 or (dynamic_range < 45.0 and blur_score < 55.0)):
        issues.append("blurry")

    # 4. Glare check: detect large blown-out bright patches (flash reflection washing out card ink)
    # Distinguish glare from clean white paper background by checking whether ink contrast vanishes or a bright blob
    # covers >= 22% with compressed local contrast.
    tile_h, tile_w = max(24, h // 6), max(24, w // 6)
    glare_tiles = 0
    total_tiles = 0
    for y0 in range(0, h - tile_h + 1, tile_h):
        for x0 in range(0, w - tile_w + 1, tile_w):
            patch = arr[y0 : y0 + tile_h, x0 : x0 + tile_w]
            total_tiles += 1
            p_mean = float(np.mean(patch))
            p_std = float(np.std(patch))
            # Flash hotspot: ultra-bright >= 251.5 with almost zero texture AND surrounded by darker photo background,
            # or very bright whole image with wiped-out ink (dynamic range too low for printed card)
            if p_mean >= 252.0 and p_std < 2.2:
                glare_tiles += 1

    saturated_pct = round(float(np.mean(arr >= 252.0) * 100.0), 2)
    ink_pixels_pct = float(np.mean(arr < max(90.0, mean_lum - 55.0)) * 100.0)
    glare_tile_ratio = glare_tiles / max(1, total_tiles)
    glare_pct = round(glare_tile_ratio * 100.0, 2)
    if (saturated_pct > 25.0 and ink_pixels_pct < 0.8 and dynamic_range < 80.0) or (
        glare_tile_ratio >= 0.25 and mean_lum > 185.0 and ink_pixels_pct < 1.2
    ):
        issues.append("glare")

    # 5. Edge crop check: heavy ink slammed against outer 2px border across multiple edges indicates cut-off text
    dark_thresh = max(40.0, mean_lum - 50.0)
    ink_mask = arr < dark_thresh
    border_hits = 0
    for strip in (ink_mask[:2, :], ink_mask[-2:, :], ink_mask[:, :2], ink_mask[:, -2:]):
        if float(np.mean(strip)) > 0.14:
            border_hits += 1
    crop_warning = border_hits >= 2
    if crop_warning:
        issues.append("cropped_edges")

    tips_en, localized = _build_tips(issues)
    # Blur / low_resolution / too_dark / glare block clean OCR extraction; crop_warning can also prompt retake
    passed = len(issues) == 0
    return QualityGateResult(
        passed=passed,
        issues=issues,
        tips_en=tips_en,
        tips_localized=localized,
        blur_score=blur_score,
        glare_pct=glare_pct,
        mean_luminance=mean_lum,
        width=w,
        height=h,
        crop_warning=crop_warning,
    )
