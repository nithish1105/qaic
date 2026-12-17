"""Andhra Pradesh FAO-56 crop reference catalog & regional calendar defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agriculture import Crop, CropCalendar, CropCoefficient


@dataclass(frozen=True)
class DefaultCropSpec:
    crop_code: str
    name_en: str
    name_te: str
    name_hi: str
    name_ta: str
    default_season: str
    root_depth_m: float
    max_height_m: float
    default_efficiency: float
    is_paddy: bool
    puddling_mm: float
    percolation_mm_day: float
    stages: tuple[tuple[str, float, int, float], ...]  # (stage, kc, days, ky)
    sowing_start_doy: int
    sowing_end_doy: int
    harvest_doy: int
    source_reference: str


DEFAULT_AP_CROPS: list[DefaultCropSpec] = [
    DefaultCropSpec(
        crop_code="PADDY_KHARIF",
        name_en="Paddy (Rice)",
        name_te="వరి (ఖరీఫ్)",
        name_hi="धान (खरीफ)",
        name_ta="நெல் (கரீப்)",
        default_season="kharif",
        root_depth_m=0.6,
        max_height_m=1.0,
        default_efficiency=0.45,
        is_paddy=True,
        puddling_mm=150.0,
        percolation_mm_day=2.5,
        stages=(
            ("initial", 1.05, 30, 1.0),
            ("development", 1.12, 30, 1.05),
            ("mid", 1.20, 45, 1.10),
            ("late", 0.75, 25, 0.70),
        ),
        sowing_start_doy=182,
        sowing_end_doy=200,
        harvest_doy=312,
        source_reference="FAO-56 Table 12 (Rice) + APWRD Delta Standard",
    ),
    DefaultCropSpec(
        crop_code="COTTON",
        name_en="Cotton",
        name_te="పత్తి",
        name_hi="कपास",
        name_ta="பருத்தி",
        default_season="kharif",
        root_depth_m=1.3,
        max_height_m=1.4,
        default_efficiency=0.60,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.35, 30, 0.40),
            ("development", 0.75, 50, 0.65),
            ("mid", 1.15, 55, 0.85),
            ("late", 0.60, 45, 0.35),
        ),
        sowing_start_doy=175,
        sowing_end_doy=195,
        harvest_doy=355,
        source_reference="FAO-56 Table 12 (Cotton)",
    ),
    DefaultCropSpec(
        crop_code="CHILLI",
        name_en="Chilli (Peppers)",
        name_te="మిరప",
        name_hi="मिर्च",
        name_ta="மிளகாய்",
        default_season="kharif",
        root_depth_m=0.8,
        max_height_m=0.7,
        default_efficiency=0.70,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.60, 25, 0.80),
            ("development", 0.85, 35, 0.90),
            ("mid", 1.05, 45, 1.10),
            ("late", 0.85, 25, 0.70),
        ),
        sowing_start_doy=205,
        sowing_end_doy=225,
        harvest_doy=335,
        source_reference="FAO-56 Table 12 (Sweet Peppers / Chilli)",
    ),
    DefaultCropSpec(
        crop_code="GROUNDNUT",
        name_en="Groundnut (Peanut)",
        name_te="వేరుశెనగ",
        name_hi="मूंगफली",
        name_ta="நிலக்கடலை",
        default_season="rabi",
        root_depth_m=0.8,
        max_height_m=0.4,
        default_efficiency=0.65,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.40, 25, 0.50),
            ("development", 0.75, 35, 0.70),
            ("mid", 1.15, 45, 0.80),
            ("late", 0.60, 25, 0.40),
        ),
        sowing_start_doy=315,
        sowing_end_doy=335,
        harvest_doy=80,
        source_reference="FAO-56 Table 12 (Groundnut)",
    ),
    DefaultCropSpec(
        crop_code="MAIZE",
        name_en="Maize (Corn)",
        name_te="మొక్కజొన్న",
        name_hi="मक्का",
        name_ta="மக்காச்சோளம்",
        default_season="rabi",
        root_depth_m=1.2,
        max_height_m=2.0,
        default_efficiency=0.65,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.30, 20, 0.40),
            ("development", 0.75, 35, 0.70),
            ("mid", 1.20, 40, 1.25),
            ("late", 0.60, 30, 0.50),
        ),
        sowing_start_doy=305,
        sowing_end_doy=325,
        harvest_doy=65,
        source_reference="FAO-56 Table 12 (Maize Grain)",
    ),
    DefaultCropSpec(
        crop_code="SUGARCANE",
        name_en="Sugarcane",
        name_te="చెరకు",
        name_hi="गन्ना",
        name_ta="கரும்பு",
        default_season="kharif",
        root_depth_m=1.6,
        max_height_m=3.0,
        default_efficiency=0.60,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.40, 35, 0.75),
            ("development", 0.85, 60, 1.00),
            ("mid", 1.25, 190, 1.20),
            ("late", 0.75, 80, 0.60),
        ),
        sowing_start_doy=160,
        sowing_end_doy=185,
        harvest_doy=160,
        source_reference="FAO-56 Table 12 (Sugarcane Virgin)",
    ),
    DefaultCropSpec(
        crop_code="PULSES",
        name_en="Black / Green Gram (Pulses)",
        name_te="మినుము / పెసర",
        name_hi="दलहन",
        name_ta="பயறு வகைகள்",
        default_season="rabi",
        root_depth_m=0.7,
        max_height_m=0.5,
        default_efficiency=0.68,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.40, 20, 0.50),
            ("development", 0.75, 25, 0.80),
            ("mid", 1.05, 30, 1.15),
            ("late", 0.35, 20, 0.40),
        ),
        sowing_start_doy=320,
        sowing_end_doy=340,
        harvest_doy=50,
        source_reference="FAO-56 Table 12 (Dry Beans / Pulses)",
    ),
    DefaultCropSpec(
        crop_code="BANANA",
        name_en="Banana (1st Year)",
        name_te="అరటి",
        name_hi="केला",
        name_ta="வாழை",
        default_season="zaid",
        root_depth_m=0.75,
        max_height_m=3.0,
        default_efficiency=0.75,
        is_paddy=False,
        puddling_mm=0.0,
        percolation_mm_day=0.0,
        stages=(
            ("initial", 0.50, 120, 0.90),
            ("development", 0.80, 90, 1.10),
            ("mid", 1.10, 120, 1.25),
            ("late", 1.00, 35, 0.95),
        ),
        sowing_start_doy=45,
        sowing_end_doy=70,
        harvest_doy=45,
        source_reference="FAO-56 Table 12 (Banana 1st Year)",
    ),
]


async def ensure_default_crop_catalog(db: AsyncSession) -> dict[str, Crop]:
    """Ensure all standard Andhra Pradesh crops, FAO-56 Kc stages, and calendars exist idempotently."""
    existing: dict[str, Crop] = {
        c.crop_code: c for c in (await db.execute(select(Crop))).scalars().all()
    }
    for spec in DEFAULT_AP_CROPS:
        crop = existing.get(spec.crop_code)
        if crop is None:
            crop = Crop(
                crop_code=spec.crop_code,
                name_en=spec.name_en,
                name_te=spec.name_te,
                name_hi=spec.name_hi,
                name_ta=spec.name_ta,
                default_season=spec.default_season,
                root_depth_m=spec.root_depth_m,
                max_height_m=spec.max_height_m,
                default_efficiency=spec.default_efficiency,
                is_paddy=spec.is_paddy,
                puddling_mm=spec.puddling_mm,
                percolation_mm_day=spec.percolation_mm_day,
                source_reference=spec.source_reference,
                is_demo=True,
            )
            db.add(crop)
            await db.flush()
            existing[spec.crop_code] = crop
        else:
            crop.name_te = crop.name_te or spec.name_te
            crop.name_hi = crop.name_hi or spec.name_hi
            crop.name_ta = crop.name_ta or spec.name_ta
            if spec.is_paddy and not crop.is_paddy:
                crop.is_paddy = True
                if crop.puddling_mm == 0.0:
                    crop.puddling_mm = spec.puddling_mm
                if crop.percolation_mm_day == 0.0:
                    crop.percolation_mm_day = spec.percolation_mm_day
                if abs(crop.default_efficiency - 0.60) < 1e-6:
                    crop.default_efficiency = spec.default_efficiency

        existing_stages: dict[str, Any] = {
            row.stage: row
            for row in (await db.execute(select(CropCoefficient).where(CropCoefficient.crop_id == crop.id)))
            .scalars()
            .all()
        }
        for stage, kc_val, dur_days, ky in spec.stages:
            if stage not in existing_stages:
                db.add(
                    CropCoefficient(
                        crop_id=crop.id,
                        stage=stage,
                        kc_value=kc_val,
                        duration_days=dur_days,
                        ky_stress_factor=ky,
                    )
                )

        existing_cal = (
            await db.execute(
                select(CropCalendar).where(
                    CropCalendar.crop_id == crop.id,
                    CropCalendar.district_lgd_code.is_(None),
                    CropCalendar.season == spec.default_season,
                )
            )
        ).scalar_one_or_none()
        if existing_cal is None:
            db.add(
                CropCalendar(
                    crop_id=crop.id,
                    district_lgd_code=None,
                    season=spec.default_season,
                    sowing_start_doy=spec.sowing_start_doy,
                    sowing_end_doy=spec.sowing_end_doy,
                    harvest_doy=spec.harvest_doy,
                    is_override=False,
                )
            )
    await db.flush()
    return existing
