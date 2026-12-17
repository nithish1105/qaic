"""Administrative boundary loader & spatial point-in-polygon service (PostGIS + Shapely)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shapely.geometry import MultiPolygon, Point, Polygon, mapping, shape
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.regions import DataSource, District, Mandal, Village


@dataclass(frozen=True)
class BoundaryLoadStats:
    districts_upserted: int
    mandals_upserted: int
    villages_upserted: int
    source_checksum: str


def _as_multipolygon_geojson(geom_dict: dict[str, Any] | None) -> dict[str, Any] | None:
    if not geom_dict:
        return None
    geom = shape(geom_dict)
    if isinstance(geom, Polygon):
        geom = MultiPolygon([geom])
    elif not isinstance(geom, MultiPolygon):
        return None
    return dict(mapping(geom))


def _load_geojson_map(path: Path) -> dict[int, dict[str, Any]]:
    """Index a GeoJSON FeatureCollection by integer lgdCode."""
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    result: dict[int, dict[str, Any]] = {}
    for feature in payload.get("features", []):
        props = feature.get("properties") or {}
        lgd = props.get("lgdCode")
        if lgd is None:
            continue
        result[int(lgd)] = {
            "geometry": feature.get("geometry"),
            "properties": props,
        }
    return result


async def load_boundaries_from_dir(
    db: AsyncSession,
    *,
    data_dir: Path,
    load_polygons: bool = True,
) -> BoundaryLoadStats:
    """Idempotently ingest Prompt 2 hierarchy.json and lookup GeoJSONs into districts/mandals/villages."""
    hierarchy_path = data_dir / "hierarchy.json"
    if not hierarchy_path.is_file():
        raise FileNotFoundError(f"Missing boundary hierarchy file: {hierarchy_path}")

    raw_bytes = hierarchy_path.read_bytes()
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    hierarchy = json.loads(raw_bytes.decode("utf-8"))

    # Upsert provenance data source
    src_name = "AP LGD + DataMeet/Bharatlas + India-WRIS Boundary Bundle"
    existing_src = (
        await db.execute(select(DataSource).where(DataSource.name == src_name))
    ).scalar_one_or_none()
    if existing_src is None:
        source_row = DataSource(
            name=src_name,
            provider="Local Government Directory (LGD) / Bharatlas / OpenStreetMap / India-WRIS",
            license="CC0-1.0 / CC-BY-4.0 / ODbL / Open Govt Data India",
            url="https://lgdirectory.gov.in",
            checksum_sha256=checksum,
            notes="Loaded via Q-WATER AP CLI from Prompt 2 data pipeline outputs.",
        )
        db.add(source_row)
        await db.flush()
    else:
        existing_src.checksum_sha256 = checksum
        source_row = existing_src

    dist_geoms = _load_geojson_map(data_dir / "lookup" / "districts.geojson") if load_polygons else {}

    districts_count = 0
    mandals_count = 0
    villages_count = 0

    state_node = hierarchy.get("state") or {}
    for d in state_node.get("districts", []):
        d_lgd = int(d["lgdCode"])
        d_name = d.get("name") or {}
        d_cent = d.get("centroid") or [None, None]
        d_geom = _as_multipolygon_geojson((dist_geoms.get(d_lgd) or {}).get("geometry"))
        d_cent_geom = (
            {"type": "Point", "coordinates": [float(d_cent[0]), float(d_cent[1])]}
            if len(d_cent) >= 2 and d_cent[0] is not None and d_cent[1] is not None
            else None
        )

        existing_d = await db.get(District, d_lgd)
        if existing_d is None:
            existing_d = District(
                lgd_code=d_lgd,
                name_en=str(d_name.get("en") or d_lgd),
                name_te=d_name.get("te"),
                name_hi=d_name.get("hi"),
                name_ta=d_name.get("ta"),
                centroid_lon=d_cent[0],
                centroid_lat=d_cent[1],
                centroid=d_cent_geom,
                bbox_json=d.get("bbox"),
                area_sq_km=d.get("areaSqKm"),
                geometry=d_geom,
                geometry_quality="polygon" if d_geom else "approximate_point",
                source_id=source_row.id,
            )
            db.add(existing_d)
        else:
            existing_d.name_en = str(d_name.get("en") or existing_d.name_en)
            existing_d.name_te = d_name.get("te")
            existing_d.name_hi = d_name.get("hi")
            existing_d.name_ta = d_name.get("ta")
            existing_d.centroid_lon = d_cent[0]
            existing_d.centroid_lat = d_cent[1]
            if d_cent_geom is not None:
                existing_d.centroid = d_cent_geom
            existing_d.bbox_json = d.get("bbox")
            existing_d.area_sq_km = d.get("areaSqKm")
            if d_geom is not None:
                existing_d.geometry = d_geom
                existing_d.geometry_quality = "polygon"
            existing_d.source_id = source_row.id
        districts_count += 1

        mandal_geoms = (
            _load_geojson_map(data_dir / "lookup" / "mandals" / f"{d_lgd}.geojson") if load_polygons else {}
        )
        village_geoms = (
            _load_geojson_map(data_dir / "lookup" / "villages" / f"{d_lgd}.geojson") if load_polygons else {}
        )

        for m in d.get("mandals", []):
            m_lgd = int(m["lgdCode"])
            m_name = m.get("name") or {}
            m_cent = m.get("centroid") or [None, None]
            m_geom = _as_multipolygon_geojson((mandal_geoms.get(m_lgd) or {}).get("geometry"))
            m_cent_geom = (
                {"type": "Point", "coordinates": [float(m_cent[0]), float(m_cent[1])]}
                if len(m_cent) >= 2 and m_cent[0] is not None and m_cent[1] is not None
                else None
            )

            existing_m = await db.get(Mandal, m_lgd)
            if existing_m is None:
                existing_m = Mandal(
                    lgd_code=m_lgd,
                    district_lgd_code=d_lgd,
                    name_en=str(m_name.get("en") or m_lgd),
                    name_te=m_name.get("te"),
                    name_hi=m_name.get("hi"),
                    name_ta=m_name.get("ta"),
                    centroid_lon=m_cent[0],
                    centroid_lat=m_cent[1],
                    centroid=m_cent_geom,
                    bbox_json=m.get("bbox"),
                    area_sq_km=m.get("areaSqKm"),
                    geometry=m_geom,
                    geometry_quality="polygon" if m_geom else "approximate_point",
                    source_id=source_row.id,
                )
                db.add(existing_m)
            else:
                existing_m.district_lgd_code = d_lgd
                existing_m.name_en = str(m_name.get("en") or existing_m.name_en)
                existing_m.name_te = m_name.get("te")
                existing_m.name_hi = m_name.get("hi")
                existing_m.name_ta = m_name.get("ta")
                existing_m.centroid_lon = m_cent[0]
                existing_m.centroid_lat = m_cent[1]
                if m_cent_geom is not None:
                    existing_m.centroid = m_cent_geom
                existing_m.bbox_json = m.get("bbox")
                existing_m.area_sq_km = m.get("areaSqKm")
                if m_geom is not None:
                    existing_m.geometry = m_geom
                    existing_m.geometry_quality = "polygon"
                existing_m.source_id = source_row.id
            mandals_count += 1

            for v in m.get("villages", []):
                v_lgd = int(v["lgdCode"])
                v_name = v.get("name") or {}
                v_cent = v.get("centroid") or [None, None]
                v_entry = village_geoms.get(v_lgd) or {}
                raw_v_geom = v_entry.get("geometry")
                v_poly = _as_multipolygon_geojson(raw_v_geom)
                is_approx = bool(v.get("approximate")) or v_poly is None
                v_cent_geom = (
                    {"type": "Point", "coordinates": [float(v_cent[0]), float(v_cent[1])]}
                    if len(v_cent) >= 2 and v_cent[0] is not None and v_cent[1] is not None
                    else None
                )

                existing_v = await db.get(Village, v_lgd)
                if existing_v is None:
                    existing_v = Village(
                        lgd_code=v_lgd,
                        mandal_lgd_code=m_lgd,
                        district_lgd_code=d_lgd,
                        name_en=str(v_name.get("en") or v_lgd),
                        name_te=v_name.get("te"),
                        name_hi=v_name.get("hi"),
                        name_ta=v_name.get("ta"),
                        centroid_lon=v_cent[0],
                        centroid_lat=v_cent[1],
                        centroid=v_cent_geom,
                        bbox_json=v.get("bbox"),
                        area_sq_km=v.get("areaSqKm"),
                        geometry=v_poly,
                        geometry_quality="approximate_point" if is_approx else "polygon",
                        source_id=source_row.id,
                    )
                    db.add(existing_v)
                else:
                    existing_v.mandal_lgd_code = m_lgd
                    existing_v.district_lgd_code = d_lgd
                    existing_v.name_en = str(v_name.get("en") or existing_v.name_en)
                    existing_v.name_te = v_name.get("te")
                    existing_v.name_hi = v_name.get("hi")
                    existing_v.name_ta = v_name.get("ta")
                    existing_v.centroid_lon = v_cent[0]
                    existing_v.centroid_lat = v_cent[1]
                    if v_cent_geom is not None:
                        existing_v.centroid = v_cent_geom
                    existing_v.bbox_json = v.get("bbox")
                    existing_v.area_sq_km = v.get("areaSqKm")
                    if v_poly is not None:
                        existing_v.geometry = v_poly
                    existing_v.geometry_quality = "approximate_point" if is_approx else "polygon"
                    existing_v.source_id = source_row.id
                villages_count += 1

    await db.flush()
    return BoundaryLoadStats(
        districts_upserted=districts_count,
        mandals_upserted=mandals_count,
        villages_upserted=villages_count,
        source_checksum=checksum,
    )


def _point_in_bbox(bbox: list[float] | None, lon: float, lat: float) -> bool:
    if not bbox or len(bbox) != 4:
        return True
    min_lon, min_lat, max_lon, max_lat = bbox
    return min_lon <= lon <= max_lon and min_lat <= lat <= max_lat


async def locate_point(
    db: AsyncSession,
    *,
    lat: float,
    lon: float,
    settings: Settings,
) -> dict[str, Any]:
    """Identify District, Mandal, and Village (if polygon/nearest available) for (lat, lon)."""
    district_row: District | None = None
    mandal_row: Mandal | None = None
    village_row: Village | None = None
    approximate_village = False

    if settings.is_postgres:
        dist_res = await db.execute(
            text(
                """
                SELECT lgd_code FROM districts
                WHERE geometry IS NOT NULL
                  AND ST_Contains(geometry, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
                LIMIT 1
                """
            ),
            {"lon": lon, "lat": lat},
        )
        d_code = dist_res.scalar_one_or_none()
        if d_code is not None:
            district_row = await db.get(District, int(d_code))
            mandal_res = await db.execute(
                text(
                    """
                    SELECT lgd_code FROM mandals
                    WHERE district_lgd_code = :d_code
                      AND geometry IS NOT NULL
                      AND ST_Contains(geometry, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
                    LIMIT 1
                    """
                ),
                {"d_code": d_code, "lon": lon, "lat": lat},
            )
            m_code = mandal_res.scalar_one_or_none()
            if m_code is not None:
                mandal_row = await db.get(Mandal, int(m_code))
                v_res = await db.execute(
                    text(
                        """
                        SELECT lgd_code FROM villages
                        WHERE mandal_lgd_code = :m_code
                          AND geometry IS NOT NULL
                          AND ST_Contains(geometry, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
                        LIMIT 1
                        """
                    ),
                    {"m_code": m_code, "lon": lon, "lat": lat},
                )
                v_code = v_res.scalar_one_or_none()
                if v_code is not None:
                    village_row = await db.get(Village, int(v_code))
                    approximate_village = village_row.geometry_quality != "polygon" if village_row else False
    else:
        pt = Point(lon, lat)
        districts = (await db.execute(select(District))).scalars().all()
        for d in districts:
            if not _point_in_bbox(d.bbox_json, lon, lat):
                continue
            if d.geometry and shape(d.geometry).covers(pt):
                district_row = d
                break

        if district_row is not None:
            mandals = (
                await db.execute(select(Mandal).where(Mandal.district_lgd_code == district_row.lgd_code))
            ).scalars().all()
            for m in mandals:
                if not _point_in_bbox(m.bbox_json, lon, lat):
                    continue
                if m.geometry and shape(m.geometry).covers(pt):
                    mandal_row = m
                    break

        if mandal_row is not None:
            villages = (
                await db.execute(select(Village).where(Village.mandal_lgd_code == mandal_row.lgd_code))
            ).scalars().all()
            for v in villages:
                if v.geometry and _point_in_bbox(v.bbox_json, lon, lat) and shape(v.geometry).covers(pt):
                    village_row = v
                    approximate_village = v.geometry_quality != "polygon"
                    break

    return {
        "matched": district_row is not None,
        "district": {
            "lgd_code": district_row.lgd_code,
            "name_en": district_row.name_en,
            "name_te": district_row.name_te,
        }
        if district_row
        else None,
        "mandal": {
            "lgd_code": mandal_row.lgd_code,
            "name_en": mandal_row.name_en,
            "name_te": mandal_row.name_te,
        }
        if mandal_row
        else None,
        "village": {
            "lgd_code": village_row.lgd_code,
            "name_en": village_row.name_en,
            "name_te": village_row.name_te,
            "approximate": approximate_village,
        }
        if village_row
        else None,
    }
