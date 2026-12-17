"""YAML-mapped multi-format real water network importer with validation, dry-run, diff, and rollback."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import shapefile
import yaml
from shapely import wkb as shapely_wkb
from shapely.geometry import MultiPolygon, Polygon, mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.network import Canal, CanalEdge, CanalNode, LegalConstraint, Outlet, Reservoir
from app.models.regions import DataSource
from app.network.units import convert_flow_to_m3s, convert_volume_to_m3
from app.network.validate import ValidationReport, run_validation


@dataclass
class ImportDiffSection:
    entity: str
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


@dataclass
class NetworkImportReport:
    dry_run: bool
    committed: bool
    rolled_back: bool
    source_name: str
    checksum_sha256: str
    diffs: list[ImportDiffSection] = field(default_factory=list)
    validation: ValidationReport | None = None
    notes: list[str] = field(default_factory=list)


def _decode_gpkg_geom(blob: bytes | None) -> dict[str, Any] | None:
    """Decode OGC GeoPackage binary header + WKB payload into GeoJSON dict."""
    if not blob or len(blob) < 8 or blob[:2] != b"GP":
        return None
    flags = blob[3]
    envelope_indicator = (flags >> 1) & 0x07
    envelope_bytes = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(envelope_indicator, 0)
    header_len = 8 + envelope_bytes
    if len(blob) <= header_len:
        return None
    geom = shapely_wkb.loads(blob[header_len:])
    return dict(mapping(geom))


def read_tabular_or_spatial_records(path: Path, layer: str | None = None) -> list[dict[str, Any]]:
    """Read GeoJSON, Shapefile (.shp), GeoPackage (.gpkg), or CSV into normalized record dicts."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            return [{"properties": dict(row), "geometry": None} for row in reader]

    if suffix in {".geojson", ".json"}:
        data = json.loads(path.read_text(encoding="utf-8"))
        out: list[dict[str, Any]] = []
        for feat in data.get("features", []):
            out.append({"properties": feat.get("properties") or {}, "geometry": feat.get("geometry")})
        return out

    if suffix == ".shp":
        sf = shapefile.Reader(str(path))
        field_names = [f[0] for f in sf.fields[1:]]
        records: list[dict[str, Any]] = []
        for sr in sf.shapeRecords():
            props = dict(zip(field_names, sr.record))
            geom = sr.shape.__geo_interface__ if sr.shape else None
            records.append({"properties": props, "geometry": geom})
        return records

    if suffix == ".gpkg":
        conn = sqlite3.connect(str(path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            if not layer:
                cur.execute("SELECT table_name, geometry_column FROM gpkg_geometry_columns LIMIT 1")
                meta = cur.fetchone()
                if meta is None:
                    cur.execute("SELECT table_name FROM gpkg_contents LIMIT 1")
                    meta2 = cur.fetchone()
                    if meta2 is None:
                        return []
                    table_name = str(meta2["table_name"])
                    geom_col = "geom"
                else:
                    table_name = str(meta["table_name"])
                    geom_col = str(meta["geometry_column"])
            else:
                table_name = layer
                cur.execute("SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?", (table_name,))
                meta = cur.fetchone()
                geom_col = str(meta[0]) if meta else "geom"

            cur.execute(f'SELECT * FROM "{table_name}"')
            out_gpkg: list[dict[str, Any]] = []
            for row in cur.fetchall():
                d = dict(row)
                raw_geom = d.pop(geom_col, None)
                geom = _decode_gpkg_geom(bytes(raw_geom)) if isinstance(raw_geom, (bytes, bytearray)) else None
                out_gpkg.append({"properties": d, "geometry": geom})
            return out_gpkg
        finally:
            conn.close()

    raise ValueError(f"Unsupported import file format: {path.suffix}")


def _map_fields(raw_props: dict[str, Any], field_map: dict[str, str]) -> dict[str, Any]:
    mapped: dict[str, Any] = {}
    for target_col, source_col in field_map.items():
        if source_col in raw_props:
            mapped[target_col] = raw_props[source_col]
    return mapped


def _parse_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    return float(val)


async def import_network_from_yaml(
    db: AsyncSession,
    *,
    config_path: Path,
    dry_run: bool = False,
    rollback_on_validation_error: bool = True,
) -> NetworkImportReport:
    """Import real network infrastructure mapped by YAML with dry-run, diff reporting, and rollback."""
    cfg_bytes = config_path.read_bytes()
    cfg = yaml.safe_load(cfg_bytes.decode("utf-8")) or {}
    base_dir = config_path.parent

    source_cfg = cfg.get("source") or {}
    source_name = str(source_cfg.get("name") or f"Real Import ({config_path.name})")
    source_quality = str(source_cfg.get("source_quality") or "verified")

    hasher = hashlib.sha256(cfg_bytes)
    notes: list[str] = []
    diffs: list[ImportDiffSection] = []

    def _resolve_dataset_path(section_cfg: dict[str, Any]) -> Path:
        raw_p = Path(str(section_cfg["file"]))
        return raw_p if raw_p.is_absolute() else (base_dir / raw_p).resolve()

    async with db.begin_nested() if db.in_transaction() else db.begin() as tx:
        # Provenance record
        src_row = (await db.execute(select(DataSource).where(DataSource.name == source_name))).scalar_one_or_none()
        if src_row is None:
            src_row = DataSource(
                name=source_name,
                provider=str(source_cfg.get("provider") or "Andhra Pradesh Water Resources Department"),
                license=str(source_cfg.get("license") or "Departmental / OGD India"),
                url=source_cfg.get("url"),
                notes=source_cfg.get("notes"),
            )
            db.add(src_row)
            await db.flush()

        # 1. Reservoirs
        if "reservoirs" in cfg:
            rcfg = cfg["reservoirs"]
            fpath = _resolve_dataset_path(rcfg)
            hasher.update(fpath.read_bytes())
            recs = read_tabular_or_spatial_records(fpath, rcfg.get("layer"))
            fmap = rcfg.get("columns") or {}
            vol_unit = str(rcfg.get("volume_unit") or "mcm")
            flow_unit = str(rcfg.get("flow_unit") or "m3/s")
            dsec = ImportDiffSection(entity="reservoirs")
            for rec in recs:
                m = _map_fields(rec["properties"], fmap)
                code = str(m.get("code") or rec["properties"].get("code") or "")
                if not code:
                    continue
                geom = rec["geometry"]
                if not geom and m.get("lon") is not None and m.get("lat") is not None:
                    geom = {"type": "Point", "coordinates": [float(m["lon"]), float(m["lat"])]}
                live_val = _parse_float(m.get("live_capacity"))
                live_m3 = convert_volume_to_m3(live_val, vol_unit) if live_val is not None else None
                dead_val = _parse_float(m.get("dead_storage"))
                dead_m3 = convert_volume_to_m3(dead_val, vol_unit) if dead_val is not None else None
                max_rel = _parse_float(m.get("max_release"))
                max_rel_m3s = convert_flow_to_m3s(max_rel, flow_unit) if max_rel is not None else None

                existing = (await db.execute(select(Reservoir).where(Reservoir.code == code))).scalar_one_or_none()
                if existing is None:
                    db.add(
                        Reservoir(
                            code=code,
                            name_en=str(m.get("name_en") or code),
                            name_te=m.get("name_te"),
                            full_reservoir_level_m=_parse_float(m.get("frl_m")),
                            dead_storage_m3=dead_m3,
                            live_storage_m3=live_m3,
                            dead_storage_mcm=dead_m3 / 1_000_000.0 if dead_m3 is not None else None,
                            live_capacity_mcm=live_m3 / 1_000_000.0 if live_m3 is not None else None,
                            max_release_rate_m3s=max_rel_m3s,
                            location=geom,
                            source_id=src_row.id,
                            source_quality=source_quality,
                            is_demo=False,
                        )
                    )
                    dsec.inserted += 1
                else:
                    existing.name_en = str(m.get("name_en") or existing.name_en)
                    if live_m3 is not None:
                        existing.live_storage_m3 = live_m3
                        existing.live_capacity_mcm = live_m3 / 1_000_000.0
                    if dead_m3 is not None:
                        existing.dead_storage_m3 = dead_m3
                        existing.dead_storage_mcm = dead_m3 / 1_000_000.0
                    existing.source_id = src_row.id
                    existing.source_quality = source_quality
                    existing.is_demo = False
                    dsec.updated += 1
            diffs.append(dsec)
            await db.flush()

        # 2. Canals
        if "canals" in cfg:
            ccfg = cfg["canals"]
            fpath = _resolve_dataset_path(ccfg)
            hasher.update(fpath.read_bytes())
            recs = read_tabular_or_spatial_records(fpath, ccfg.get("layer"))
            fmap = ccfg.get("columns") or {}
            flow_unit = str(ccfg.get("flow_unit") or "m3/s")
            dsec = ImportDiffSection(entity="canals")
            for rec in recs:
                m = _map_fields(rec["properties"], fmap)
                code = str(m.get("code") or "")
                if not code:
                    continue
                cap = _parse_float(m.get("capacity"))
                cap_m3s = convert_flow_to_m3s(cap, flow_unit) if cap is not None else None
                existing_c = (await db.execute(select(Canal).where(Canal.code == code))).scalar_one_or_none()
                if existing_c is None:
                    db.add(
                        Canal(
                            code=code,
                            name_en=str(m.get("name_en") or code),
                            name_te=m.get("name_te"),
                            hierarchy_type=str(m.get("hierarchy_type") or "distributary"),
                            design_capacity_cumecs=cap_m3s,
                            length_km=_parse_float(m.get("length_km")),
                            lining_status=str(m.get("lining_status") or "unknown"),
                            geometry=rec["geometry"],
                            source_id=src_row.id,
                            source_quality=source_quality,
                            is_demo=False,
                        )
                    )
                    dsec.inserted += 1
                else:
                    existing_c.name_en = str(m.get("name_en") or existing_c.name_en)
                    if cap_m3s is not None:
                        existing_c.design_capacity_cumecs = cap_m3s
                    existing_c.source_id = src_row.id
                    existing_c.source_quality = source_quality
                    existing_c.is_demo = False
                    dsec.updated += 1
            diffs.append(dsec)
            await db.flush()

        # 3. Nodes
        if "nodes" in cfg:
            ncfg = cfg["nodes"]
            fpath = _resolve_dataset_path(ncfg)
            hasher.update(fpath.read_bytes())
            recs = read_tabular_or_spatial_records(fpath, ncfg.get("layer"))
            fmap = ncfg.get("columns") or {}
            dsec = ImportDiffSection(entity="nodes")
            for rec in recs:
                m = _map_fields(rec["properties"], fmap)
                code = str(m.get("node_code") or "")
                if not code:
                    continue
                geom = rec["geometry"]
                if not geom and m.get("lon") is not None and m.get("lat") is not None:
                    geom = {"type": "Point", "coordinates": [float(m["lon"]), float(m["lat"])]}
                v_lgd = int(m["village_lgd_code"]) if m.get("village_lgd_code") not in {None, ""} else None
                d_lgd = int(m["district_lgd_code"]) if m.get("district_lgd_code") not in {None, ""} else None
                existing_n = (await db.execute(select(CanalNode).where(CanalNode.node_code == code))).scalar_one_or_none()
                if existing_n is None:
                    db.add(
                        CanalNode(
                            node_code=code,
                            name_en=str(m.get("name_en") or code),
                            node_type=str(m.get("node_type") or "canal_junction"),
                            elevation_m=_parse_float(m.get("elevation_m")),
                            village_lgd_code=v_lgd,
                            district_lgd_code=d_lgd,
                            location=geom,
                            source_id=src_row.id,
                            source_quality=source_quality,
                            is_demo=False,
                        )
                    )
                    dsec.inserted += 1
                else:
                    existing_n.name_en = str(m.get("name_en") or existing_n.name_en)
                    existing_n.source_id = src_row.id
                    existing_n.source_quality = source_quality
                    existing_n.is_demo = False
                    dsec.updated += 1
            diffs.append(dsec)
            await db.flush()

        # 4. Edges
        if "edges" in cfg:
            ecfg = cfg["edges"]
            fpath = _resolve_dataset_path(ecfg)
            hasher.update(fpath.read_bytes())
            recs = read_tabular_or_spatial_records(fpath, ecfg.get("layer"))
            fmap = ecfg.get("columns") or {}
            flow_unit = str(ecfg.get("flow_unit") or "m3/s")
            dsec = ImportDiffSection(entity="edges")
            node_map = {n.node_code: n.id for n in (await db.execute(select(CanalNode))).scalars().all()}
            canal_map = {c.code: c.id for c in (await db.execute(select(Canal))).scalars().all()}
            for rec in recs:
                m = _map_fields(rec["properties"], fmap)
                ecode = str(m.get("edge_code") or "")
                from_id = node_map.get(str(m.get("from_node_code") or ""))
                to_id = node_map.get(str(m.get("to_node_code") or ""))
                if not ecode or not from_id or not to_id:
                    notes.append(f"Skipped edge '{ecode}': unresolved endpoints.")
                    continue
                cap_raw = _parse_float(m.get("capacity"))
                cap_m3s = convert_flow_to_m3s(cap_raw, flow_unit) if cap_raw is not None else None
                existing_e = (await db.execute(select(CanalEdge).where(CanalEdge.edge_code == ecode))).scalar_one_or_none()
                if existing_e is None:
                    db.add(
                        CanalEdge(
                            edge_code=ecode,
                            name_en=str(m.get("name_en") or ecode),
                            canal_id=canal_map.get(str(m.get("canal_code") or "")),
                            from_node_id=from_id,
                            to_node_id=to_id,
                            edge_type=str(m.get("edge_type") or "distributary"),
                            capacity_cumecs=cap_m3s,
                            loss_coefficient=_parse_float(m.get("loss_coefficient")),
                            length_km=_parse_float(m.get("length_km")),
                            lining_status=str(m.get("lining_status") or "unknown"),
                            geometry=rec["geometry"],
                            source_id=src_row.id,
                            source_quality=source_quality,
                            is_demo=False,
                        )
                    )
                    dsec.inserted += 1
                else:
                    existing_e.capacity_cumecs = cap_m3s
                    existing_e.loss_coefficient = _parse_float(m.get("loss_coefficient"))
                    existing_e.source_id = src_row.id
                    existing_e.source_quality = source_quality
                    existing_e.is_demo = False
                    dsec.updated += 1
            diffs.append(dsec)
            await db.flush()

        # Validate imported topology inside staging transaction
        validation = await run_validation(db)
        checksum = hasher.hexdigest()
        src_row.checksum_sha256 = checksum

        should_rollback = dry_run or (rollback_on_validation_error and not validation.is_valid)
        if should_rollback:
            await tx.rollback()
            if dry_run:
                notes.append("Dry-run completed: all staged changes rolled back without modifying DB.")
            else:
                notes.append("Import aborted & rolled back due to graph validation errors.")
            return NetworkImportReport(
                dry_run=dry_run,
                committed=False,
                rolled_back=True,
                source_name=source_name,
                checksum_sha256=checksum,
                diffs=diffs,
                validation=validation,
                notes=notes,
            )

        await tx.commit()

    await db.commit()
    return NetworkImportReport(
        dry_run=False,
        committed=True,
        rolled_back=False,
        source_name=source_name,
        checksum_sha256=src_row.checksum_sha256 or "",
        diffs=diffs,
        validation=validation,
        notes=notes,
    )


# Avoid unused import warnings for Poly/MultiPoly helper reference if extended
_GEOM_TYPES = (Polygon, MultiPolygon, struct)
