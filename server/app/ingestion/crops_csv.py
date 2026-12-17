"""CSV importer and downloadable template for village crop sown/irrigated acreage."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demand.crops_catalog import ensure_default_crop_catalog
from app.ingestion.base import ConnectorResult, log_ingestion_run, sha256_text, upsert_data_source
from app.models.agriculture import Crop, VillageCropArea
from app.models.regions import Village

CROP_CSV_TEMPLATE = (
    "village_lgd_code,season,crop_code,year,area_ha,irrigated_area_ha,source\n"
    "589262,kharif,PADDY_KHARIF,2025,210.5,205.0,AP Agriculture Dept Kharif Register\n"
    "589262,kharif,COTTON,2025,45.0,38.0,AP Agriculture Dept Kharif Register\n"
)


@dataclass
class CropCsvImportReport:
    inserted: int = 0
    updated: int = 0
    errors: list[str] = field(default_factory=list)
    checksum_sha256: str = ""


async def import_village_crop_areas_csv(
    db: AsyncSession,
    *,
    csv_text: str,
    is_demo: bool = False,
) -> CropCsvImportReport:
    """Validate and upsert village_crop_areas rows from CSV text."""
    await ensure_default_crop_catalog(db)
    report = CropCsvImportReport(checksum_sha256=sha256_text(csv_text))

    crops = {c.crop_code.upper(): c for c in (await db.execute(select(Crop))).scalars().all()}
    villages = {v.lgd_code for v in (await db.execute(select(Village))).scalars().all()}

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    required_cols = {"village_lgd_code", "season", "crop_code", "year", "area_ha"}
    if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
        missing = sorted(required_cols - set(reader.fieldnames or []))
        report.errors.append(f"CSV missing required columns: {', '.join(missing)}")
        return report

    src_name = "Uploaded Village Crop Area CSV"
    src = await upsert_data_source(
        db,
        name=src_name,
        provider="User / State Agriculture Department CSV",
        license_str="Departmental / Uploaded",
        checksum_sha256=report.checksum_sha256,
    )

    for idx, row in enumerate(reader, start=2):
        try:
            v_lgd = int(str(row["village_lgd_code"]).strip())
            season = str(row["season"]).strip().lower()
            crop_code = str(row["crop_code"]).strip().upper()
            year = int(str(row["year"]).strip())
            area_ha = float(str(row["area_ha"]).strip())
            irr_raw = str(row.get("irrigated_area_ha") or "").strip()
            irr_ha = float(irr_raw) if irr_raw else area_ha
        except Exception as exc:
            report.errors.append(f"Row {idx}: invalid numeric format ({exc})")
            continue

        if v_lgd not in villages:
            report.errors.append(f"Row {idx}: unknown village_lgd_code={v_lgd}")
            continue
        if season not in {"kharif", "rabi", "zaid"}:
            report.errors.append(f"Row {idx}: invalid season='{season}' (expected kharif/rabi/zaid)")
            continue
        crop = crops.get(crop_code)
        if crop is None:
            report.errors.append(f"Row {idx}: unknown crop_code='{crop_code}'")
            continue
        if area_ha < 0 or irr_ha < 0 or irr_ha > area_ha * 1.0001:
            report.errors.append(f"Row {idx}: irrigated_area_ha must satisfy 0 <= irrigated <= area_ha")
            continue

        existing = (
            await db.execute(
                select(VillageCropArea).where(
                    VillageCropArea.village_lgd_code == v_lgd,
                    VillageCropArea.crop_id == crop.id,
                    VillageCropArea.season == season,
                    VillageCropArea.year == year,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                VillageCropArea(
                    village_lgd_code=v_lgd,
                    crop_id=crop.id,
                    season=season,
                    year=year,
                    area_ha=area_ha,
                    irrigated_area_ha=irr_ha,
                    source_id=src.id,
                    is_demo=is_demo,
                )
            )
            report.inserted += 1
        else:
            existing.area_ha = area_ha
            existing.irrigated_area_ha = irr_ha
            existing.source_id = src.id
            existing.is_demo = is_demo
            report.updated += 1

    await db.flush()
    await log_ingestion_run(
        db,
        ConnectorResult(
            connector_key="crop_csv",
            source_name=src_name,
            status="success" if not report.errors else "partial_with_errors",
            records_ingested=report.inserted + report.updated,
            missing_fields_count=len(report.errors),
            quality_badge="demo_synthetic" if is_demo else "measured",
            is_demo=is_demo,
            checksum_sha256=report.checksum_sha256,
            notes="; ".join(report.errors[:5]) if report.errors else "Validated CSV import cleanly.",
        ),
        source_id=src.id,
    )
    return report
