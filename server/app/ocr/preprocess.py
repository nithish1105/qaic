"""Image preprocessing for Soil Health Cards: EXIF orient, deskew, contrast stretch & mild denoise."""

from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small tilt (-10 to +10 deg) by maximizing horizontal ink projection variance."""
    h, w = gray.shape
    scale = min(1.0, 420.0 / max(1, max(h, w)))
    if scale < 1.0:
        small = Image.fromarray(gray.astype(np.uint8)).resize(
            (max(32, int(w * scale)), max(32, int(h * scale))),
            Image.Resampling.BILINEAR,
        )
        s_arr = np.asarray(small, dtype=np.float32)
    else:
        s_arr = gray

    thresh = float(np.percentile(s_arr, 25)) * 0.5 + float(np.mean(s_arr)) * 0.5
    ink = (s_arr < min(170.0, thresh)).astype(np.float32)
    if float(np.sum(ink)) < 25.0:
        return 0.0

    best_angle = 0.0
    best_score = -1.0
    for angle in np.linspace(-8.0, 8.0, 65):
        rot = ndimage.rotate(ink, float(angle), reshape=False, order=1, mode="constant", cval=0.0)
        row_sums = np.sum(rot, axis=1)
        score = float(np.var(row_sums))
        if score > best_score:
            best_score = score
            best_angle = float(angle)

    if abs(best_angle) < 1.0:
        return 0.0
    return round(best_angle, 2)


def preprocess_image_bytes(payload: bytes) -> tuple[Image.Image, dict[str, Any]]:
    """Decode raw bytes, fix EXIF rotation, stretch contrast, lightly denoise if noisy, and deskew."""
    with Image.open(io.BytesIO(payload)) as raw:
        img = ImageOps.exif_transpose(raw).convert("L")

    arr = np.asarray(img, dtype=np.float32)

    # Contrast stretch ONLY when image genuinely lacks black ink or white paper highlight
    # Never use p2 on sparse-ink documents (text covers ~2%, so p2 hits background!)
    min_lum = float(np.percentile(arr, 0.2))
    max_lum = float(np.percentile(arr, 99.5))
    contrast_stretched = False
    if max_lum - min_lum > 20.0 and (min_lum > 45.0 or max_lum < 215.0):
        arr = np.clip((arr - min_lum) * (255.0 / (max_lum - min_lum)), 0.0, 255.0)
        contrast_stretched = True

    # Mild salt-and-pepper noise check via high-frequency diff vs median filter
    denoised = False
    med = ndimage.median_filter(arr, size=3)
    noise_level = float(np.mean(np.abs(arr - med)))
    if noise_level > 6.5 and noise_level < 18.0:
        arr = 0.35 * arr + 0.65 * med
        denoised = True

    skew_deg = _estimate_skew_angle(arr)
    if abs(skew_deg) >= 1.25:
        arr = ndimage.rotate(arr, skew_deg, reshape=False, order=1, mode="constant", cval=float(np.percentile(arr, 95)))

    out_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="L")
    return out_img, {
        "skew_angle_deg": skew_deg,
        "contrast_stretched": contrast_stretched,
        "denoised": denoised,
        "width": out_img.width,
        "height": out_img.height,
    }
