"""Pluggable OCR provider interfaces + zero-dependency visual pixel OCR & PDF stream parser."""

from __future__ import annotations

import abc
import io
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from app.core.config import Settings
from app.core.url_safety import UnsafeExternalURLError, validate_safe_external_url

ASCII_GLYPHS = (
    "0123456789"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    ".:-/%(),_#"
)


@dataclass
class OCRTextSpan:
    text: str
    bbox: list[float]  # Normalized [x0, y0, x1, y1] in 0..1
    confidence: float


@dataclass
class OCRResult:
    raw_text: str
    spans: list[OCRTextSpan] = field(default_factory=list)
    provider_name: str = "local_structured_ocr"
    is_demo_validated: bool = True


class OCRProvider(abc.ABC):
    """Abstract interface allowing seamless swap between local, Tesseract, PaddleOCR, or cloud OCR."""

    name: str

    @abc.abstractmethod
    def recognize(
        self,
        *,
        raw_payload: bytes,
        content_type: str,
        preprocessed_image: Image.Image | None,
    ) -> OCRResult:
        raise NotImplementedError


def _extract_pdf_text_spans(payload: bytes) -> tuple[str, list[OCRTextSpan]]:
    """Extract text operators from PDF streams (including FlateDecode via zlib) cleanly with zero external deps."""
    lines: list[str] = []

    def _scan_text_ops(chunk: str) -> None:
        # Match literal PDF strings including escaped parentheses `\(` and `\)`
        for arr_match in re.finditer(r"\[(.*?)\]\s*TJ", chunk, flags=re.DOTALL):
            parts = re.findall(r"\(((?:\\.|[^()\\])*)\)", arr_match.group(1))
            joined = "".join(parts).replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\").strip()
            if joined:
                lines.append(joined)
        for tj_match in re.finditer(r"\(((?:\\.|[^()\\])*)\)\s*Tj", chunk):
            val = tj_match.group(1).replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\").strip()
            if val:
                lines.append(val)

    # First inspect uncompressed text commands
    try:
        raw_ascii = payload.decode("latin-1", errors="ignore")
    except Exception:
        raw_ascii = ""
    _scan_text_ops(raw_ascii)

    # Next decompress FlateDecode streams
    for stream_match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", payload, flags=re.DOTALL):
        stream_bytes = stream_match.group(1)
        try:
            decoded = zlib.decompress(stream_bytes).decode("latin-1", errors="ignore")
            _scan_text_ops(decoded)
        except Exception:
            continue

    dedup_lines: list[str] = []
    seen: set[str] = set()
    for ln in lines:
        norm = re.sub(r"\s+", " ", ln).strip()
        if norm and norm not in seen:
            seen.add(norm)
            dedup_lines.append(norm)

    n = max(1, len(dedup_lines))
    spans = [
        OCRTextSpan(
            text=ln,
            bbox=[0.06, round(0.06 + idx * (0.85 / n), 3), 0.94, round(0.06 + (idx + 0.8) * (0.85 / n), 3)],
            confidence=0.92,
        )
        for idx, ln in enumerate(dedup_lines)
    ]
    return "\n".join(dedup_lines), spans


@dataclass
class _GlyphTemplate:
    char: str
    bitmap: np.ndarray  # Flattened normalized 18x26 patch
    aspect: float
    h_rel: float
    y_center_rel: float


@lru_cache(maxsize=1)
def _build_glyph_bank() -> list[_GlyphTemplate]:
    """Build multi-font normalized character bitmap templates using built-in Pillow FreeType."""
    fonts: list[ImageFont.FreeTypeFont | ImageFont.ImageFont] = []
    for sz in (18, 21, 24):
        fonts.append(ImageFont.load_default(size=sz))
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(path):
            try:
                fonts.append(ImageFont.truetype(path, 22))
            except Exception:
                pass

    bank: list[_GlyphTemplate] = []
    tw, th = 18, 26
    for font in fonts:
        h_box = font.getbbox("Hp")
        ref_top = float(h_box[1])
        ref_h = max(8.0, float(h_box[3] - h_box[1]))
        for ch in ASCII_GLYPHS:
            canvas = Image.new("L", (64, 64), 0)
            draw = ImageDraw.Draw(canvas)
            draw.text((10, 10), ch, fill=255, font=font)
            arr = np.asarray(canvas, dtype=np.float32)
            ys, xs = np.where(arr > 45.0)
            if ys.size == 0 or xs.size == 0:
                continue
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            crop = Image.fromarray(arr[y0:y1, x0:x1].astype(np.uint8)).resize((tw, th), Image.Resampling.BILINEAR)
            vec = np.asarray(crop, dtype=np.float32).ravel()
            vec = vec - float(np.mean(vec))
            norm = float(np.linalg.norm(vec))
            if norm < 1e-5:
                continue
            vec = vec / norm

            # Compute relative height and vertical position within standard line height
            gh = float(y1 - y0)
            gy_mid = float((y0 + y1) / 2.0 - 10.0)
            bank.append(
                _GlyphTemplate(
                    char=ch,
                    bitmap=vec,
                    aspect=float(x1 - x0) / max(1.0, gh),
                    h_rel=min(1.5, gh / ref_h),
                    y_center_rel=max(0.0, min(1.0, (gy_mid - ref_top) / ref_h)),
                )
            )
    return bank


def _strip_border_lines(binary_ink: np.ndarray) -> np.ndarray:
    """Remove long card border/table lines & frame components so row projection segments individual text lines."""
    cleaned = binary_ink.copy()
    h, w = cleaned.shape
    row_dens = np.mean(cleaned, axis=1)
    col_dens = np.mean(cleaned, axis=0)
    cleaned[row_dens > 0.40, :] = 0
    cleaned[:, col_dens > 0.30] = 0

    # Remove any connected component spanning a large frame edge (even when skewed)
    labeled, n_comp = ndimage.label(cleaned, structure=np.ones((3, 3), dtype=np.int8))
    if n_comp > 0:
        slices = ndimage.find_objects(labeled)
        for comp_id, slc in enumerate(slices, start=1):
            if slc is None:
                continue
            ys, xs = slc
            bh = ys.stop - ys.start
            bw = xs.stop - xs.start
            if bw > int(0.32 * w) or bh > int(0.18 * h):
                cleaned[labeled == comp_id] = 0

    # Suppress extreme outer 4px frame artifacts
    cleaned[:4, :] = 0
    cleaned[max(0, h - 4) :, :] = 0
    cleaned[:, :4] = 0
    cleaned[:, max(0, w - 4) :] = 0
    return cleaned


def _segment_lines(binary_ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Detect horizontal text bands via row ink density after removing document border lines."""
    ink_clean = _strip_border_lines(binary_ink)
    row_counts = np.sum(ink_clean, axis=1)
    h, _ = ink_clean.shape
    lines: list[tuple[int, int, int, int]] = []
    in_band = False
    y_start = 0
    for y in range(h):
        if row_counts[y] >= 1 and not in_band:
            in_band = True
            y_start = y
        elif row_counts[y] < 1 and in_band:
            in_band = False
            if y - y_start >= 6:
                band = ink_clean[y_start:y, :]
                col_counts = np.sum(band, axis=0)
                xs = np.where(col_counts > 0)[0]
                if xs.size > 0:
                    lines.append((int(xs.min()), y_start, int(xs.max()) + 1, y))
    if in_band and h - y_start >= 6:
        band = ink_clean[y_start:h, :]
        col_counts = np.sum(band, axis=0)
        xs = np.where(col_counts > 0)[0]
        if xs.size > 0:
            lines.append((int(xs.min()), y_start, int(xs.max()) + 1, h))
    return lines


def _recognize_line_glyphs(
    gray_line: np.ndarray,
    ink_line: np.ndarray,
    bank: list[_GlyphTemplate],
) -> tuple[str, float]:
    """Segment a single cropped text line into characters/spaces and match normalized glyphs."""
    line_h, line_w = ink_line.shape
    col_sums = np.sum(ink_line, axis=0)

    # Identify contiguous character horizontal runs
    runs: list[tuple[int, int]] = []
    in_ch = False
    x0 = 0
    for x in range(line_w):
        if col_sums[x] > 0 and not in_ch:
            in_ch = True
            x0 = x
        elif col_sums[x] == 0 and in_ch:
            in_ch = False
            runs.append((x0, x))
    if in_ch:
        runs.append((x0, line_w))

    if not runs:
        return "", 0.0

    # Handle touching characters cautiously if run width is wide (> 1.15 * line_h)
    refined_runs: list[tuple[int, int]] = []
    for rx0, rx1 in runs:
        rw = rx1 - rx0
        if rw > max(16, int(line_h * 1.15)):
            mid_window = col_sums[rx0 + 3 : rx1 - 3]
            if mid_window.size > 2:
                split_rel = int(np.argmin(mid_window)) + 3
                if col_sums[rx0 + split_rel] <= max(2, int(line_h * 0.25)):
                    refined_runs.append((rx0, rx0 + split_rel))
                    refined_runs.append((rx0 + split_rel + 1, rx1))
                    continue
        refined_runs.append((rx0, rx1))

    tw, th = 18, 26
    space_thresh = max(4.0, line_h * 0.28)
    out_chars: list[str] = []
    scores: list[float] = []
    prev_x1: int | None = None

    for rx0, rx1 in refined_runs:
        if prev_x1 is not None and (rx0 - prev_x1) >= space_thresh:
            out_chars.append(" ")
        prev_x1 = rx1

        sub_ink = ink_line[:, rx0:rx1]
        ys, xs = np.where(sub_ink > 0)
        if ys.size == 0 or xs.size == 0:
            continue
        cy0, cy1 = int(ys.min()), int(ys.max()) + 1
        cx0, cx1 = int(rx0 + xs.min()), int(rx0 + xs.max()) + 1
        cw, ch = cx1 - cx0, cy1 - cy0
        if cw <= 0 or ch <= 0:
            continue

        # Crop inverted luminance (white ink on dark background = 255 - gray)
        patch = 255.0 - gray_line[cy0:cy1, cx0:cx1]
        resized = Image.fromarray(np.clip(patch, 0, 255).astype(np.uint8)).resize((tw, th), Image.Resampling.BILINEAR)
        vec = np.asarray(resized, dtype=np.float32).ravel()
        vec = vec - float(np.mean(vec))
        norm = float(np.linalg.norm(vec))
        if norm < 1e-5:
            continue
        vec = vec / norm

        aspect = float(cw) / max(1.0, float(ch))
        h_rel = min(1.5, float(ch) / max(1.0, float(line_h)))
        y_center_rel = float((cy0 + cy1) / 2.0) / max(1.0, float(line_h))

        best_char = "?"
        best_score = -1.0
        for tpl in bank:
            cos_sim = float(np.dot(vec, tpl.bitmap))
            aspect_diff = abs(aspect - tpl.aspect) / max(0.35, max(aspect, tpl.aspect))
            h_diff = abs(h_rel - tpl.h_rel)
            y_diff = abs(y_center_rel - tpl.y_center_rel)
            score = cos_sim - 0.16 * aspect_diff - 0.18 * h_diff - 0.15 * y_diff
            if score > best_score:
                best_score = score
                best_char = tpl.char

        out_chars.append(best_char)
        # Map cosine-adjusted score into calibrated [0.25..0.99] confidence
        scores.append(max(0.25, min(0.99, (best_score + 0.1) / 1.05)))

    text = "".join(out_chars).strip()
    conf = float(sum(scores) / len(scores)) if scores else 0.0
    return text, round(conf, 3)


class LocalStructuredOCRProvider(OCRProvider):
    """Offline zero-dependency OCR using PDF stream parsing + pixel glyph recognition."""

    name = "local_structured_ocr"

    def recognize(
        self,
        *,
        raw_payload: bytes,
        content_type: str,
        preprocessed_image: Image.Image | None,
    ) -> OCRResult:
        if (content_type or "").lower() == "application/pdf":
            pdf_text, pdf_spans = _extract_pdf_text_spans(raw_payload)
            return OCRResult(
                raw_text=pdf_text,
                spans=pdf_spans,
                provider_name=self.name,
                is_demo_validated=True,
            )

        if preprocessed_image is None:
            return OCRResult(raw_text="", spans=[], provider_name=self.name, is_demo_validated=True)

        arr = np.asarray(preprocessed_image, dtype=np.float32)
        h, w = arr.shape
        # Adaptive dark-ink mask: preserve anti-aliased thin glyph stems
        bg = ndimage.uniform_filter(arr, size=max(19, (min(w, h) // 16) | 1))
        binary_ink = ((bg - arr) > 25.0) & (arr < 210.0)
        binary_ink_u8 = _strip_border_lines(binary_ink.astype(np.uint8))

        line_boxes = _segment_lines(binary_ink_u8)
        bank = _build_glyph_bank()
        spans: list[OCRTextSpan] = []
        raw_lines: list[str] = []

        for x0, y0, x1, y1 in line_boxes[:60]:
            text, conf = _recognize_line_glyphs(arr[y0:y1, :], binary_ink_u8[y0:y1, :], bank)
            if len(text) < 2:
                continue
            raw_lines.append(text)
            spans.append(
                OCRTextSpan(
                    text=text,
                    bbox=[
                        round(x0 / max(1, w), 3),
                        round(y0 / max(1, h), 3),
                        round(x1 / max(1, w), 3),
                        round(y1 / max(1, h), 3),
                    ],
                    confidence=conf,
                )
            )

        return OCRResult(
            raw_text="\n".join(raw_lines),
            spans=spans,
            provider_name=self.name,
            is_demo_validated=True,
        )


class TesseractOCRProvider(OCRProvider):
    """Subprocess Tesseract adapter used when native tesseract binary is installed."""

    name = "tesseract"

    def recognize(
        self,
        *,
        raw_payload: bytes,
        content_type: str,
        preprocessed_image: Image.Image | None,
    ) -> OCRResult:
        if not shutil.which("tesseract") or preprocessed_image is None:
            return LocalStructuredOCRProvider().recognize(
                raw_payload=raw_payload, content_type=content_type, preprocessed_image=preprocessed_image
            )
        w, h = preprocessed_image.size
        with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
            preprocessed_image.save(tmp.name, format="PNG")
            proc = subprocess.run(
                ["tesseract", tmp.name, "stdout", "--psm", "6", "tsv"],
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
        if proc.returncode != 0 or not proc.stdout:
            return LocalStructuredOCRProvider().recognize(
                raw_payload=raw_payload, content_type=content_type, preprocessed_image=preprocessed_image
            )

        lines_acc: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for row in proc.stdout.splitlines()[1:]:
            cols = row.split("\t")
            if len(cols) < 12 or not cols[11].strip():
                continue
            key = (cols[2], cols[3], cols[4])
            lines_acc.setdefault(key, []).append(
                {
                    "text": cols[11].strip(),
                    "left": int(cols[6]),
                    "top": int(cols[7]),
                    "width": int(cols[8]),
                    "height": int(cols[9]),
                    "conf": max(0.0, float(cols[10]) / 100.0),
                }
            )
        spans: list[OCRTextSpan] = []
        raw_lines: list[str] = []
        for words in lines_acc.values():
            line_txt = " ".join(x["text"] for x in words)
            x0 = min(x["left"] for x in words) / max(1, w)
            y0 = min(x["top"] for x in words) / max(1, h)
            x1 = max(x["left"] + x["width"] for x in words) / max(1, w)
            y1 = max(x["top"] + x["height"] for x in words) / max(1, h)
            conf = sum(x["conf"] for x in words) / len(words)
            raw_lines.append(line_txt)
            spans.append(OCRTextSpan(text=line_txt, bbox=[round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)], confidence=round(conf, 3)))
        return OCRResult(raw_text="\n".join(raw_lines), spans=spans, provider_name=self.name, is_demo_validated=True)


class CloudOCRProvider(OCRProvider):
    """HTTP OCR adapter when an external cloud Vision/OCR endpoint is explicitly configured."""

    name = "cloud_ocr"

    def __init__(self, endpoint_url: str | None, api_key: str | None) -> None:
        self.endpoint_url = endpoint_url
        self.api_key = api_key

    def recognize(
        self,
        *,
        raw_payload: bytes,
        content_type: str,
        preprocessed_image: Image.Image | None,
    ) -> OCRResult:
        if not self.endpoint_url:
            return LocalStructuredOCRProvider().recognize(
                raw_payload=raw_payload, content_type=content_type, preprocessed_image=preprocessed_image
            )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        files = {"file": ("soil_report", raw_payload, content_type)}
        resp = httpx.post(self.endpoint_url, headers=headers, files=files, timeout=15.0)
        resp.raise_for_status()
        data = resp.json()
        spans = [
            OCRTextSpan(text=s["text"], bbox=s["bbox"], confidence=float(s.get("confidence", 0.8)))
            for s in data.get("spans", [])
        ]
        return OCRResult(
            raw_text=data.get("raw_text", ""),
            spans=spans,
            provider_name=self.name,
            is_demo_validated=bool(data.get("is_demo_validated", False)),
        )


def get_ocr_provider(settings: Settings | None = None) -> OCRProvider:
    if settings and settings.ocr_provider == "cloud" and settings.ocr_cloud_url:
        try:
            safe_url = validate_safe_external_url(
                settings.ocr_cloud_url,
                is_prod=settings.app_env in {"staging", "production"},
            )
            return CloudOCRProvider(safe_url, settings.ocr_cloud_api_key)
        except UnsafeExternalURLError:
            return LocalStructuredOCRProvider()
    if settings and settings.ocr_provider == "tesseract" and shutil.which("tesseract"):
        return TesseractOCRProvider()
    return LocalStructuredOCRProvider()
