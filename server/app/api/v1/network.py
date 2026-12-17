"""Water network API: physical graph, spatial overlays, paths, validation, head-tail reach, constraints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.models.network import (
    Canal,
    CanalEdge,
    CanalNode,
    CommandArea,
    LegalConstraint,
    Outlet,
    Reservoir,
    TransferLink,
    VillageSourceLink,
)
from app.models.regions import Basin, Village
from app.network.units import (
    convert_flow_to_m3s,
    convert_volume_to_m3,
    m3s_to_cusecs,
)
from app.network.validate import (
    SOURCE_NODE_TYPES,
    build_networkx_graph,
    classify_head_tail,
    compute_feasible_paths,
    run_validation,
)
from app.policy.rbac import (
    Permission,
    Principal,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.domain import BasinItem, CanalItem, ReservoirCreateRequest, ReservoirItem
from app.schemas.network import (
    CanalDetailItem,
    CommandAreaItem,
    HeadTailResponse,
    LegalConstraintCreate,
    LegalConstraintItem,
    LegalConstraintUpdate,
    NetworkEdgeCreate,
    NetworkEdgeItem,
    NetworkEdgeUpdate,
    NetworkGraphResponse,
    NetworkNodeCreate,
    NetworkNodeItem,
    NetworkNodeUpdate,
    NetworkPathsResponse,
    OutletDetailItem,
    PathOptionResponse,
    PathStepResponse,
    ReachClassificationItem,
    ReservoirDetailItem,
    StorageCurvePoint,
    TransferLinkItem,
    ValidationIssueResponse,
    ValidationReportResponse,
    VillageSourceSummaryItem,
    VillageSourceSummaryResponse,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/network", tags=["network"])


def _to_node_item(n: CanalNode) -> NetworkNodeItem:
    return NetworkNodeItem(
        id=n.id,
        node_code=n.node_code,
        name_en=n.name_en,
        name_te=n.name_te,
        node_type=n.node_type,
        canal_id=n.canal_id,
        elevation_m=n.elevation_m,
        chainage_km=n.chainage_km,
        max_release_m3s=n.max_release_m3s,
        reach_position=n.reach_position,
        reservoir_id=n.reservoir_id,
        outlet_id=n.outlet_id,
        village_lgd_code=n.village_lgd_code,
        basin_id=n.basin_id,
        district_lgd_code=n.district_lgd_code,
        location=n.location,
        source_quality=n.source_quality,
        is_demo=n.is_demo,
    )


def _to_edge_item(e: CanalEdge) -> NetworkEdgeItem:
    return NetworkEdgeItem(
        id=e.id,
        edge_code=e.edge_code,
        name_en=e.name_en,
        canal_id=e.canal_id,
        from_node_id=e.from_node_id,
        to_node_id=e.to_node_id,
        edge_type=e.edge_type,
        capacity_cumecs=e.capacity_cumecs,
        capacity_cusecs=round(m3s_to_cusecs(e.capacity_cumecs), 2) if e.capacity_cumecs is not None else None,
        minimum_flow_m3s=e.minimum_flow_m3s,
        length_km=e.length_km,
        lining_status=e.lining_status,
        loss_coefficient=e.loss_coefficient,
        loss_source=e.loss_source,
        loss_confidence=e.loss_confidence,
        travel_time_hours=e.travel_time_hours,
        is_active=e.is_active,
        seasonal_availability=e.seasonal_availability,
        documented_cycle=e.documented_cycle,
        geometry=e.geometry,
        source_quality=e.source_quality,
        is_demo=e.is_demo,
    )


def _to_reservoir_detail(r: Reservoir) -> ReservoirDetailItem:
    curve = [StorageCurvePoint(**pt) for pt in r.storage_curve] if r.storage_curve else None
    return ReservoirDetailItem(
        id=r.id,
        code=r.code,
        name_en=r.name_en,
        name_te=r.name_te,
        basin_id=r.basin_id,
        district_lgd_code=r.district_lgd_code,
        elevation_m=r.elevation_m,
        full_reservoir_level_m=r.full_reservoir_level_m,
        dead_storage_mcm=r.dead_storage_mcm,
        live_capacity_mcm=r.live_capacity_mcm,
        dead_storage_m3=r.dead_storage_m3 if r.dead_storage_m3 is not None else (r.dead_storage_mcm * 1e6 if r.dead_storage_mcm is not None else None),
        live_storage_m3=r.live_storage_m3 if r.live_storage_m3 is not None else (r.live_capacity_mcm * 1e6 if r.live_capacity_mcm is not None else None),
        max_release_rate_m3s=r.max_release_rate_m3s,
        storage_curve=curve,
        location=r.location,
        source_quality=r.source_quality,
        is_demo=r.is_demo,
    )


def _to_constraint_item(c: LegalConstraint) -> LegalConstraintItem:
    return LegalConstraintItem(
        id=c.id,
        code=c.code,
        title=c.title,
        constraint_type=c.constraint_type,
        applies_to_type=c.applies_to_type,
        applies_to_id=c.applies_to_id,
        limit_value_si=c.limit_value_si,
        original_limit_value=c.original_limit_value,
        original_unit=c.original_unit,
        period=c.period,
        source_document=c.source_document,
        notes=c.notes,
        source_quality=c.source_quality,
        is_demo=c.is_demo,
        updated_at=c.updated_at,
    )


def _convert_constraint_to_si(value: float, unit: str) -> float:
    norm = unit.strip().lower()
    if norm in {"m3", "mcm", "tmc", "acre_feet", "acre-feet", "af"}:
        return convert_volume_to_m3(value, norm)
    if norm in {"m3/s", "m3s", "cumecs", "cusecs", "cfs"}:
        return convert_flow_to_m3s(value, norm)
    return value


@router.get("/basins", response_model=list[BasinItem])
async def list_basins(
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[BasinItem]:
    rows = (await db.execute(select(Basin).order_by(Basin.name_en.asc()))).scalars().all()
    return [
        BasinItem(
            id=b.id,
            basin_code=b.basin_code,
            name_en=b.name_en,
            name_te=b.name_te,
            area_sq_km=b.area_sq_km,
        )
        for b in rows
    ]


@router.get("/reservoirs", response_model=list[ReservoirDetailItem])
async def list_reservoirs(
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ReservoirDetailItem]:
    rows = (await db.execute(select(Reservoir).order_by(Reservoir.name_en.asc()))).scalars().all()
    items: list[ReservoirDetailItem] = []
    for r in rows:
        if r.district_lgd_code is not None and not principal_has_district_scope(principal, r.district_lgd_code):
            continue
        items.append(_to_reservoir_detail(r))
    return items


@router.post("/reservoirs", response_model=ReservoirItem, status_code=status.HTTP_201_CREATED)
async def create_reservoir(
    payload: ReservoirCreateRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> ReservoirItem:
    if payload.district_lgd_code is not None or principal.is_scoped:
        assert_district_in_scope(principal, payload.district_lgd_code)

    existing = (await db.execute(select(Reservoir).where(Reservoir.code == payload.code))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Reservoir code '{payload.code}' already exists.")

    point_geom = (
        {"type": "Point", "coordinates": [payload.longitude, payload.latitude]}
        if payload.longitude is not None and payload.latitude is not None
        else None
    )
    row = Reservoir(
        code=payload.code,
        name_en=payload.name_en,
        name_te=payload.name_te,
        basin_id=payload.basin_id,
        district_lgd_code=payload.district_lgd_code,
        full_reservoir_level_m=payload.full_reservoir_level_m,
        dead_storage_mcm=payload.dead_storage_mcm,
        live_capacity_mcm=payload.live_capacity_mcm,
        dead_storage_m3=payload.dead_storage_mcm * 1e6 if payload.dead_storage_mcm is not None else None,
        live_storage_m3=payload.live_capacity_mcm * 1e6 if payload.live_capacity_mcm is not None else None,
        location=point_geom,
        source_quality="demo_synthetic" if payload.is_demo else "verified",
        is_demo=payload.is_demo,
    )
    db.add(row)
    await db.flush()

    await record_audit_event(
        db,
        action="network.reservoir_created",
        resource_type="reservoir",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=row.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": None, "after": {"code": row.code, "live_capacity_mcm": row.live_capacity_mcm}},
    )
    await db.commit()
    return ReservoirItem(
        id=row.id,
        code=row.code,
        name_en=row.name_en,
        name_te=row.name_te,
        district_lgd_code=row.district_lgd_code,
        full_reservoir_level_m=row.full_reservoir_level_m,
        dead_storage_mcm=row.dead_storage_mcm,
        live_capacity_mcm=row.live_capacity_mcm,
        is_demo=row.is_demo,
    )


@router.get("/canals", response_model=list[CanalDetailItem])
async def list_canals(
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[CanalDetailItem]:
    rows = (await db.execute(select(Canal).order_by(Canal.name_en.asc()))).scalars().all()
    return [
        CanalDetailItem(
            id=c.id,
            code=c.code,
            name_en=c.name_en,
            name_te=c.name_te,
            hierarchy_type=c.hierarchy_type,
            parent_canal_id=c.parent_canal_id,
            reservoir_id=c.reservoir_id,
            design_capacity_cumecs=c.design_capacity_cumecs,
            minimum_flow_m3s=c.minimum_flow_m3s,
            length_km=c.length_km,
            lining_status=c.lining_status,
            geometry=c.geometry,
            source_quality=c.source_quality,
            is_demo=c.is_demo,
        )
        for c in rows
    ]


@router.get("/command-areas", response_model=list[CommandAreaItem])
async def list_command_areas(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[CommandAreaItem]:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    rows = (await db.execute(select(CommandArea).order_by(CommandArea.name_en.asc()))).scalars().all()
    items: list[CommandAreaItem] = []
    for ca in rows:
        if district_lgd is not None and ca.district_lgd_code != district_lgd:
            continue
        if ca.district_lgd_code is not None and not principal_has_district_scope(principal, ca.district_lgd_code):
            continue
        items.append(
            CommandAreaItem(
                id=ca.id,
                code=ca.code,
                name_en=ca.name_en,
                outlet_id=ca.outlet_id,
                canal_id=ca.canal_id,
                district_lgd_code=ca.district_lgd_code,
                ayacut_ha=ca.ayacut_ha,
                gross_command_area_ha=ca.gross_command_area_ha,
                culturable_command_area_ha=ca.culturable_command_area_ha,
                geometry=ca.geometry,
                source_quality=ca.source_quality,
                is_demo=ca.is_demo,
            )
        )
    return items


@router.get("/outlets", response_model=list[OutletDetailItem])
async def list_outlets(
    canal_id: str | None = Query(default=None),
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[OutletDetailItem]:
    stmt = select(Outlet).order_by(Outlet.outlet_code.asc())
    if canal_id:
        stmt = stmt.where(Outlet.canal_id == canal_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        OutletDetailItem(
            id=o.id,
            outlet_code=o.outlet_code,
            name_en=o.name_en,
            canal_id=o.canal_id,
            node_id=o.node_id,
            design_discharge_cumecs=o.design_discharge_cumecs,
            command_area_ha=o.command_area_ha,
            location=o.location,
            source_quality=o.source_quality,
            is_demo=o.is_demo,
        )
        for o in rows
    ]


@router.get("/graph", response_model=NetworkGraphResponse)
async def get_network_graph(
    district_lgd: int | None = Query(default=None),
    basin_id: str | None = Query(default=None),
    command_area_id: str | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkGraphResponse:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)

    nodes_raw = list((await db.execute(select(CanalNode))).scalars().all())
    edges_raw = list((await db.execute(select(CanalEdge))).scalars().all())
    reservoirs_raw = list((await db.execute(select(Reservoir))).scalars().all())
    canals_raw = list((await db.execute(select(Canal))).scalars().all())
    outlets_raw = list((await db.execute(select(Outlet))).scalars().all())
    cas_raw = list((await db.execute(select(CommandArea))).scalars().all())
    transfers_raw = list((await db.execute(select(TransferLink))).scalars().all())
    constraints_raw = list((await db.execute(select(LegalConstraint).order_by(LegalConstraint.code.asc()))).scalars().all())

    filtered_nodes: list[CanalNode] = []
    for n in nodes_raw:
        if n.district_lgd_code is not None and not principal_has_district_scope(principal, n.district_lgd_code):
            continue
        if district_lgd is not None and n.district_lgd_code not in {None, district_lgd}:
            continue
        if basin_id is not None and n.basin_id != basin_id:
            continue
        filtered_nodes.append(n)

    if command_area_id:
        target_ca = next((c for c in cas_raw if c.id == command_area_id), None)
        if target_ca and target_ca.canal_id:
            ca_canal_id = target_ca.canal_id
            filtered_nodes = [
                n for n in filtered_nodes if n.canal_id == ca_canal_id or n.node_type in SOURCE_NODE_TYPES
            ]

    node_id_set = {n.id for n in filtered_nodes}
    filtered_edges = [e for e in edges_raw if e.from_node_id in node_id_set and e.to_node_id in node_id_set]

    filtered_res = [
        r for r in reservoirs_raw
        if r.district_lgd_code is None or principal_has_district_scope(principal, r.district_lgd_code)
    ]
    filtered_cas = [
        ca for ca in cas_raw
        if (ca.district_lgd_code is None or principal_has_district_scope(principal, ca.district_lgd_code))
        and (district_lgd is None or ca.district_lgd_code == district_lgd)
    ]

    features: list[dict[str, Any]] = []
    for e in filtered_edges:
        if e.geometry:
            features.append(
                {
                    "type": "Feature",
                    "geometry": e.geometry,
                    "properties": {
                        "entityType": "edge",
                        "id": e.id,
                        "code": e.edge_code or e.id,
                        "nameEn": e.name_en or e.edge_code or e.id,
                        "edgeType": e.edge_type,
                        "capacity": float(e.capacity_cumecs or 0.0),
                        "liningStatus": e.lining_status,
                        "lossCoefficient": float(e.loss_coefficient or 0.0),
                        "isDemo": e.is_demo,
                        "sourceQuality": e.source_quality,
                    },
                }
            )
    for n in filtered_nodes:
        if n.location:
            features.append(
                {
                    "type": "Feature",
                    "geometry": n.location,
                    "properties": {
                        "entityType": "node",
                        "id": n.id,
                        "code": n.node_code,
                        "nameEn": n.name_en or n.node_code,
                        "nodeType": n.node_type,
                        "reachPosition": n.reach_position,
                        "villageLgd": n.village_lgd_code,
                        "isDemo": n.is_demo,
                        "sourceQuality": n.source_quality,
                    },
                }
            )
    for ca in filtered_cas:
        if ca.geometry:
            features.append(
                {
                    "type": "Feature",
                    "geometry": ca.geometry,
                    "properties": {
                        "entityType": "command_area",
                        "id": ca.id,
                        "code": ca.code,
                        "nameEn": ca.name_en,
                        "ayacutHa": float(ca.ayacut_ha or 0.0),
                        "isDemo": ca.is_demo,
                    },
                }
            )

    has_demo = any(n.is_demo for n in filtered_nodes) or any(e.is_demo for e in filtered_edges)
    has_unverified = (
        any(n.source_quality == "digitized_unverified" for n in filtered_nodes)
        or any(e.source_quality == "digitized_unverified" for e in filtered_edges)
    )

    return NetworkGraphResponse(
        nodes=[_to_node_item(n) for n in filtered_nodes],
        edges=[_to_edge_item(e) for e in filtered_edges],
        reservoirs=[_to_reservoir_detail(r) for r in filtered_res],
        canals=[
            CanalDetailItem(
                id=c.id,
                code=c.code,
                name_en=c.name_en,
                name_te=c.name_te,
                hierarchy_type=c.hierarchy_type,
                parent_canal_id=c.parent_canal_id,
                reservoir_id=c.reservoir_id,
                design_capacity_cumecs=c.design_capacity_cumecs,
                minimum_flow_m3s=c.minimum_flow_m3s,
                length_km=c.length_km,
                lining_status=c.lining_status,
                geometry=c.geometry,
                source_quality=c.source_quality,
                is_demo=c.is_demo,
            )
            for c in canals_raw
        ],
        outlets=[
            OutletDetailItem(
                id=o.id,
                outlet_code=o.outlet_code,
                name_en=o.name_en,
                canal_id=o.canal_id,
                node_id=o.node_id,
                design_discharge_cumecs=o.design_discharge_cumecs,
                command_area_ha=o.command_area_ha,
                location=o.location,
                source_quality=o.source_quality,
                is_demo=o.is_demo,
            )
            for o in outlets_raw
        ],
        command_areas=[
            CommandAreaItem(
                id=ca.id,
                code=ca.code,
                name_en=ca.name_en,
                outlet_id=ca.outlet_id,
                canal_id=ca.canal_id,
                district_lgd_code=ca.district_lgd_code,
                ayacut_ha=ca.ayacut_ha,
                gross_command_area_ha=ca.gross_command_area_ha,
                culturable_command_area_ha=ca.culturable_command_area_ha,
                geometry=ca.geometry,
                source_quality=ca.source_quality,
                is_demo=ca.is_demo,
            )
            for ca in filtered_cas
        ],
        transfer_links=[
            TransferLinkItem(
                id=t.id,
                code=t.code,
                name_en=t.name_en,
                from_reservoir_id=t.from_reservoir_id,
                to_reservoir_id=t.to_reservoir_id,
                to_canal_id=t.to_canal_id,
                from_node_id=t.from_node_id,
                to_node_id=t.to_node_id,
                max_transfer_mcm_day=t.max_transfer_mcm_day,
                max_transfer_m3s=t.max_transfer_m3s,
                energy_cost_kwh_mcm=t.energy_cost_kwh_mcm,
                loss_fraction=t.loss_fraction,
                source_quality=t.source_quality,
                is_demo=t.is_demo,
            )
            for t in transfers_raw
        ],
        constraints=[_to_constraint_item(c) for c in constraints_raw],
        geojson={"type": "FeatureCollection", "features": features},
        has_demo_data=has_demo,
        has_unverified_data=has_unverified,
    )


@router.get("/paths", response_model=NetworkPathsResponse)
async def get_network_paths(
    from_node: str = Query(alias="from"),
    to_node: str = Query(alias="to"),
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkPathsResponse:
    """Compute shortest & feasible paths from `from` node to `to` node (accepts ID or node_code)."""
    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    edges = list((await db.execute(select(CanalEdge))).scalars().all())
    by_code = {n.node_code: n.id for n in nodes}
    by_id = {n.id: n for n in nodes}

    src_id = from_node if from_node in by_id else by_code.get(from_node)
    dst_id = to_node if to_node in by_id else by_code.get(to_node)
    if not src_id or not dst_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source or destination node not found.")

    graph = build_networkx_graph(nodes, edges, active_only=True)
    paths = compute_feasible_paths(graph, from_node_id=src_id, to_node_id=dst_id)
    return NetworkPathsResponse(
        from_node=from_node,
        to_node=to_node,
        paths=[
            PathOptionResponse(
                from_node_id=p.from_node_id,
                to_node_id=p.to_node_id,
                node_ids=p.node_ids,
                node_codes=p.node_codes,
                edge_ids=p.edge_ids,
                steps=[PathStepResponse(**s.__dict__) for s in p.steps],
                cumulative_loss=p.cumulative_loss,
                delivery_fraction=p.delivery_fraction,
                bottleneck_capacity_m3s=p.bottleneck_capacity_m3s,
                bottleneck_capacity_cusecs=round(m3s_to_cusecs(p.bottleneck_capacity_m3s), 2),
                total_travel_time_hours=p.total_travel_time_hours,
                total_length_km=p.total_length_km,
            )
            for p in paths
        ],
    )


@router.get("/validation", response_model=ValidationReportResponse)
async def validate_network_endpoint(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> ValidationReportResponse:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    report = await run_validation(db, district_lgd=district_lgd)
    return ValidationReportResponse(
        is_valid=report.is_valid,
        summary=report.summary,
        errors=[ValidationIssueResponse(**e.__dict__) for e in report.errors],
        warnings=[ValidationIssueResponse(**w.__dict__) for w in report.warnings],
        unserved_villages=report.unserved_villages,
        demo_entity_count=report.demo_entity_count,
        unverified_entity_count=report.unverified_entity_count,
    )


@router.get("/head-tail-classification", response_model=HeadTailResponse)
async def get_head_tail_classification(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> HeadTailResponse:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    edges = list((await db.execute(select(CanalEdge))).scalars().all())
    canals = list((await db.execute(select(Canal))).scalars().all())
    v_rows = list((await db.execute(select(Village))).scalars().all())
    vsl_rows = list((await db.execute(select(VillageSourceLink))).scalars().all())
    villages_by_lgd = {v.lgd_code: v for v in v_rows}

    classified = classify_head_tail(
        nodes=nodes,
        edges=edges,
        canals=canals,
        villages_by_lgd=villages_by_lgd,
        vsl_rows=vsl_rows,
    )
    filtered = [
        item
        for item in classified
        if district_lgd is None or (villages_by_lgd.get(item.village_lgd_code) and villages_by_lgd[item.village_lgd_code].district_lgd_code == district_lgd)
    ]
    counts = {"head": 0, "middle": 0, "tail": 0}
    for item in filtered:
        counts[item.reach_position] = counts.get(item.reach_position, 0) + 1

    return HeadTailResponse(
        items=[ReachClassificationItem(**item.__dict__) for item in filtered],
        counts_by_reach=counts,
    )


@router.get("/villages/{lgd_code}/sources", response_model=VillageSourceSummaryResponse)
async def get_village_sources(
    lgd_code: int,
    principal: Principal = Depends(require_permission(Permission.VILLAGE_SOURCE_SUMMARY)),
    db: AsyncSession = Depends(get_db_session),
) -> VillageSourceSummaryResponse:
    """Simplified village source trace usable by farmers (own village only) and officials."""
    village = await db.get(Village, lgd_code)
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {lgd_code} not found.")

    assert_village_access(principal, village_lgd_code=lgd_code, district_lgd_code=village.district_lgd_code)

    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    edges = list((await db.execute(select(CanalEdge))).scalars().all())
    canals = {c.id: c for c in (await db.execute(select(Canal))).scalars().all()}
    reservoirs = {r.id: r for r in (await db.execute(select(Reservoir))).scalars().all()}
    outlets = {o.id: o for o in (await db.execute(select(Outlet))).scalars().all()}
    vsl_rows = list((await db.execute(select(VillageSourceLink).where(VillageSourceLink.village_lgd_code == lgd_code))).scalars().all())

    v_node = next((n for n in nodes if n.village_lgd_code == lgd_code and n.node_type == "village_demand_point"), None)
    sources_out: list[VillageSourceSummaryItem] = []

    if v_node is not None:
        graph = build_networkx_graph(nodes, edges, active_only=True)
        src_nodes = [n for n in nodes if n.node_type in SOURCE_NODE_TYPES]
        for src in src_nodes:
            paths = compute_feasible_paths(graph, from_node_id=src.id, to_node_id=v_node.id, max_paths=2)
            for p in paths:
                res_obj = reservoirs.get(src.reservoir_id) if src.reservoir_id else None
                src_name = res_obj.name_en if res_obj else (src.name_en or src.node_code)
                last_step = p.steps[-1] if p.steps else None
                first_vsl = vsl_rows[0] if vsl_rows else None
                canal_obj = canals.get(first_vsl.canal_id) if (first_vsl and first_vsl.canal_id) else (canals.get(v_node.canal_id) if v_node.canal_id else None)
                outlet_obj = outlets.get(first_vsl.outlet_id) if (first_vsl and first_vsl.outlet_id) else (outlets.get(v_node.outlet_id) if v_node.outlet_id else None)
                reach = v_node.reach_position or (first_vsl.reach_position if first_vsl and first_vsl.reach_position else "middle")

                sources_out.append(
                    VillageSourceSummaryItem(
                        source_name=src_name,
                        source_code=res_obj.code if res_obj else src.node_code,
                        canal_name=canal_obj.name_en if canal_obj else (last_step.edge_type if last_step else "Direct Canal"),
                        canal_code=canal_obj.code if canal_obj else (last_step.edge_code or "CANAL" if last_step else "CANAL"),
                        outlet_code=outlet_obj.outlet_code if outlet_obj else None,
                        reach_position=reach,
                        cumulative_loss=p.cumulative_loss,
                        bottleneck_capacity_m3s=p.bottleneck_capacity_m3s,
                        node_ids_along_path=p.node_ids,
                        edge_ids_along_path=p.edge_ids,
                        is_demo=src.is_demo or v_node.is_demo,
                        source_quality=v_node.source_quality,
                    )
                )

    sources_out.sort(key=lambda s: s.cumulative_loss)
    if sources_out:
        top = sources_out[0]
        summary_text = (
            f"Your water comes from {top.source_name} via {top.canal_name}, "
            f"located in the {top.reach_position} reach."
        )
    else:
        summary_text = f"No verified active canal source is linked yet for {village.name_en} (LGD {lgd_code})."

    return VillageSourceSummaryResponse(
        village_lgd_code=lgd_code,
        village_name_en=village.name_en,
        village_node_id=v_node.id if v_node else None,
        summary_text=summary_text,
        sources=sources_out,
        has_demo_data=any(s.is_demo for s in sources_out),
    )


@router.get("/constraints", response_model=list[LegalConstraintItem])
async def list_constraints(
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[LegalConstraintItem]:
    rows = (await db.execute(select(LegalConstraint).order_by(LegalConstraint.code.asc()))).scalars().all()
    return [_to_constraint_item(c) for c in rows]


@router.post("/nodes", response_model=NetworkNodeItem, status_code=status.HTTP_201_CREATED)
async def create_network_node(
    payload: NetworkNodeCreate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkNodeItem:
    if payload.district_lgd_code is not None or principal.is_scoped:
        assert_district_in_scope(principal, payload.district_lgd_code)

    existing = (await db.execute(select(CanalNode).where(CanalNode.node_code == payload.node_code))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Node code '{payload.node_code}' exists.")

    loc = (
        {"type": "Point", "coordinates": [payload.longitude, payload.latitude]}
        if payload.longitude is not None and payload.latitude is not None
        else None
    )
    node = CanalNode(
        node_code=payload.node_code,
        name_en=payload.name_en,
        name_te=payload.name_te,
        node_type=payload.node_type,
        canal_id=payload.canal_id,
        elevation_m=payload.elevation_m,
        max_release_m3s=payload.max_release_m3s,
        reach_position=payload.reach_position,
        village_lgd_code=payload.village_lgd_code,
        district_lgd_code=payload.district_lgd_code,
        location=loc,
        source_quality=payload.source_quality,
        is_demo=payload.is_demo,
    )
    db.add(node)
    await db.flush()

    await record_audit_event(
        db,
        action="network.node_created",
        resource_type="canal_node",
        resource_id=node.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=node.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": None, "after": {"node_code": node.node_code, "node_type": node.node_type}},
    )
    await db.commit()
    return _to_node_item(node)


@router.patch("/nodes/{node_id}", response_model=NetworkNodeItem)
async def update_network_node(
    node_id: str,
    payload: NetworkNodeUpdate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkNodeItem:
    node = await db.get(CanalNode, node_id)
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")
    if node.district_lgd_code is not None or principal.is_scoped:
        assert_district_in_scope(principal, node.district_lgd_code)

    before = {
        "name_en": node.name_en,
        "elevation_m": node.elevation_m,
        "max_release_m3s": node.max_release_m3s,
        "reach_position": node.reach_position,
    }
    if payload.name_en is not None:
        node.name_en = payload.name_en
    if payload.elevation_m is not None:
        node.elevation_m = payload.elevation_m
    if payload.max_release_m3s is not None:
        node.max_release_m3s = payload.max_release_m3s
    if payload.reach_position is not None:
        node.reach_position = payload.reach_position
    if payload.documented_cycle_allowed is not None:
        node.documented_cycle_allowed = payload.documented_cycle_allowed
    if payload.source_quality is not None:
        node.source_quality = payload.source_quality

    after = {
        "name_en": node.name_en,
        "elevation_m": node.elevation_m,
        "max_release_m3s": node.max_release_m3s,
        "reach_position": node.reach_position,
    }
    await record_audit_event(
        db,
        action="network.node_updated",
        resource_type="canal_node",
        resource_id=node.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=node.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": after},
    )
    await db.commit()
    return _to_node_item(node)


@router.post("/edges", response_model=NetworkEdgeItem, status_code=status.HTTP_201_CREATED)
async def create_network_edge(
    payload: NetworkEdgeCreate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkEdgeItem:
    from_node = await db.get(CanalNode, payload.from_node_id)
    to_node = await db.get(CanalNode, payload.to_node_id)
    if from_node is None or to_node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint node not found.")
    if payload.from_node_id == payload.to_node_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Self-loop edge is not allowed.")
    if from_node.district_lgd_code is not None or principal.is_scoped:
        assert_district_in_scope(principal, from_node.district_lgd_code)

    geom = None
    if from_node.location and to_node.location:
        u_c = from_node.location.get("coordinates")
        v_c = to_node.location.get("coordinates")
        if u_c and v_c:
            geom = {"type": "LineString", "coordinates": [u_c, v_c]}

    edge = CanalEdge(
        edge_code=payload.edge_code,
        name_en=payload.name_en,
        canal_id=payload.canal_id,
        from_node_id=payload.from_node_id,
        to_node_id=payload.to_node_id,
        edge_type=payload.edge_type,
        capacity_cumecs=payload.capacity_cumecs,
        minimum_flow_m3s=payload.minimum_flow_m3s,
        length_km=payload.length_km,
        lining_status=payload.lining_status,
        loss_coefficient=payload.loss_coefficient,
        loss_source=payload.loss_source,
        loss_confidence=payload.loss_confidence,
        travel_time_hours=payload.travel_time_hours,
        is_active=payload.is_active,
        documented_cycle=payload.documented_cycle,
        geometry=geom,
        source_quality=payload.source_quality,
        is_demo=payload.is_demo,
    )
    db.add(edge)
    await db.flush()

    await record_audit_event(
        db,
        action="network.edge_created",
        resource_type="canal_edge",
        resource_id=edge.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=from_node.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": None, "after": {"edge_code": edge.edge_code, "capacity_cumecs": edge.capacity_cumecs}},
    )
    await db.commit()
    return _to_edge_item(edge)


@router.patch("/edges/{edge_id}", response_model=NetworkEdgeItem)
async def update_network_edge(
    edge_id: str,
    payload: NetworkEdgeUpdate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> NetworkEdgeItem:
    edge = await db.get(CanalEdge, edge_id)
    if edge is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Edge not found.")
    from_node = await db.get(CanalNode, edge.from_node_id)
    dist_lgd = from_node.district_lgd_code if from_node else None
    if dist_lgd is not None or principal.is_scoped:
        assert_district_in_scope(principal, dist_lgd)

    before = {
        "capacity_cumecs": edge.capacity_cumecs,
        "loss_coefficient": edge.loss_coefficient,
        "lining_status": edge.lining_status,
        "is_active": edge.is_active,
    }
    if payload.capacity_cumecs is not None:
        edge.capacity_cumecs = payload.capacity_cumecs
    if payload.minimum_flow_m3s is not None:
        edge.minimum_flow_m3s = payload.minimum_flow_m3s
    if payload.loss_coefficient is not None:
        edge.loss_coefficient = payload.loss_coefficient
    if payload.loss_source is not None:
        edge.loss_source = payload.loss_source
    if payload.lining_status is not None:
        edge.lining_status = payload.lining_status
    if payload.travel_time_hours is not None:
        edge.travel_time_hours = payload.travel_time_hours
    if payload.is_active is not None:
        edge.is_active = payload.is_active
    if payload.documented_cycle is not None:
        edge.documented_cycle = payload.documented_cycle

    after = {
        "capacity_cumecs": edge.capacity_cumecs,
        "loss_coefficient": edge.loss_coefficient,
        "lining_status": edge.lining_status,
        "is_active": edge.is_active,
    }
    await record_audit_event(
        db,
        action="network.edge_updated",
        resource_type="canal_edge",
        resource_id=edge.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=dist_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": after},
    )
    await db.commit()
    return _to_edge_item(edge)


@router.post("/constraints", response_model=LegalConstraintItem, status_code=status.HTTP_201_CREATED)
async def create_constraint(
    payload: LegalConstraintCreate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> LegalConstraintItem:
    existing = (await db.execute(select(LegalConstraint).where(LegalConstraint.code == payload.code))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Constraint code '{payload.code}' exists.")

    limit_si = _convert_constraint_to_si(payload.limit_value, payload.unit)
    row = LegalConstraint(
        code=payload.code,
        title=payload.title,
        constraint_type=payload.constraint_type,
        applies_to_type=payload.applies_to_type,
        applies_to_id=payload.applies_to_id,
        limit_value_si=limit_si,
        original_limit_value=payload.limit_value,
        original_unit=payload.unit,
        period=payload.period,
        source_document=payload.source_document,
        notes=payload.notes,
        source_quality=payload.source_quality,
        is_demo=payload.is_demo,
    )
    db.add(row)
    await db.flush()

    await record_audit_event(
        db,
        action="network.constraint_created",
        resource_type="legal_constraint",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": None, "after": {"code": row.code, "limit_value_si": row.limit_value_si}},
    )
    await db.commit()
    return _to_constraint_item(row)


@router.patch("/constraints/{constraint_id}", response_model=LegalConstraintItem)
async def update_constraint(
    constraint_id: str,
    payload: LegalConstraintUpdate,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> LegalConstraintItem:
    row = await db.get(LegalConstraint, constraint_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Constraint not found.")

    before = {
        "title": row.title,
        "limit_value_si": row.limit_value_si,
        "original_limit_value": row.original_limit_value,
        "original_unit": row.original_unit,
        "period": row.period,
        "source_document": row.source_document,
    }
    if payload.title is not None:
        row.title = payload.title
    eff_val = payload.limit_value if payload.limit_value is not None else row.original_limit_value
    eff_unit = payload.unit if payload.unit is not None else row.original_unit
    row.original_limit_value = eff_val
    row.original_unit = eff_unit
    row.limit_value_si = _convert_constraint_to_si(eff_val, eff_unit)
    if payload.period is not None:
        row.period = payload.period
    if payload.source_document is not None:
        row.source_document = payload.source_document
    if payload.notes is not None:
        row.notes = payload.notes

    after = {
        "title": row.title,
        "limit_value_si": row.limit_value_si,
        "original_limit_value": row.original_limit_value,
        "original_unit": row.original_unit,
        "period": row.period,
        "source_document": row.source_document,
    }
    await record_audit_event(
        db,
        action="network.constraint_updated",
        resource_type="legal_constraint",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": after},
    )
    await db.commit()
    return _to_constraint_item(row)


@router.delete("/constraints/{constraint_id}", response_model=dict[str, str])
async def delete_constraint(
    constraint_id: str,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    row = await db.get(LegalConstraint, constraint_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Constraint not found.")

    before = {"code": row.code, "title": row.title, "limit_value_si": row.limit_value_si}
    await db.delete(row)
    await record_audit_event(
        db,
        action="network.constraint_deleted",
        resource_type="legal_constraint",
        resource_id=constraint_id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": None},
    )
    await db.commit()
    return {"status": "deleted", "id": constraint_id}
