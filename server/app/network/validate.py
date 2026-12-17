"""NetworkX-backed physical water network validation engine, path analysis, and reach classification."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import networkx as nx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.network import Canal, CanalEdge, CanalNode, CommandArea, Outlet, Reservoir, VillageSourceLink
from app.models.regions import Village

SOURCE_NODE_TYPES = {"reservoir", "barrage", "headworks"}
DEMAND_NODE_TYPES = {"village_demand_point", "outlet"}


def haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Compute geodesic distance in meters between two WGS-84 coordinates."""
    r = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(1.0 - a, 0.0)))


def _extract_point_coords(geom: dict[str, Any] | None) -> tuple[float, float] | None:
    if not geom:
        return None
    coords = geom.get("coordinates")
    if geom.get("type") == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
        return float(coords[0]), float(coords[1])
    return None


@dataclass(frozen=True)
class ValidationIssue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    entity_type: str
    entity_id: str
    entity_code: str | None = None
    lon: float | None = None
    lat: float | None = None


@dataclass
class ValidationReport:
    is_valid: bool
    summary: dict[str, int]
    errors: list[ValidationIssue] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)
    unserved_villages: list[int] = field(default_factory=list)
    demo_entity_count: int = 0
    unverified_entity_count: int = 0


@dataclass(frozen=True)
class PathStep:
    edge_id: str
    edge_code: str | None
    from_node_id: str
    from_node_code: str
    to_node_id: str
    to_node_code: str
    edge_type: str
    capacity_m3s: float
    loss_coefficient: float
    travel_time_hours: float
    length_km: float


@dataclass(frozen=True)
class ComputedPath:
    from_node_id: str
    to_node_id: str
    node_ids: list[str]
    node_codes: list[str]
    edge_ids: list[str]
    steps: list[PathStep]
    cumulative_loss: float
    delivery_fraction: float
    bottleneck_capacity_m3s: float
    total_travel_time_hours: float
    total_length_km: float


@dataclass(frozen=True)
class ReachClassification:
    village_lgd_code: int
    village_name_en: str
    node_id: str
    canal_id: str | None
    canal_code: str | None
    canal_name: str | None
    source_code: str | None
    reach_position: str  # "head" | "middle" | "tail"
    distance_from_source_km: float
    cumulative_loss: float


def build_networkx_graph(
    nodes: list[CanalNode],
    edges: list[CanalEdge],
    *,
    active_only: bool = True,
) -> nx.DiGraph:
    """Construct a directed NetworkX graph from ORM CanalNode and CanalEdge rows."""
    graph: nx.DiGraph = nx.DiGraph()
    for n in nodes:
        pt = _extract_point_coords(n.location)
        graph.add_node(
            n.id,
            node_code=n.node_code,
            name_en=n.name_en or n.node_code,
            node_type=n.node_type,
            village_lgd_code=n.village_lgd_code,
            district_lgd_code=n.district_lgd_code,
            reach_position=n.reach_position,
            documented_cycle_allowed=n.documented_cycle_allowed,
            is_demo=n.is_demo,
            source_quality=n.source_quality,
            lon=pt[0] if pt else None,
            lat=pt[1] if pt else None,
        )

    for e in edges:
        if active_only and e.is_active is False:
            continue
        if e.from_node_id not in graph or e.to_node_id not in graph:
            continue
        loss = e.loss_coefficient if e.loss_coefficient is not None else 0.0
        loss_clamped = min(max(float(loss), 0.0), 0.999999)
        cap = float(e.capacity_cumecs) if e.capacity_cumecs is not None else 0.0
        graph.add_edge(
            e.from_node_id,
            e.to_node_id,
            edge_id=e.id,
            edge_code=e.edge_code or e.id,
            name_en=e.name_en or e.edge_code or e.id,
            edge_type=e.edge_type,
            canal_id=e.canal_id,
            capacity_cumecs=cap,
            raw_capacity=e.capacity_cumecs,
            loss_coefficient=loss,
            raw_loss=e.loss_coefficient,
            travel_time_hours=float(e.travel_time_hours or 0.0),
            length_km=float(e.length_km or 0.0),
            lining_status=e.lining_status,
            documented_cycle=e.documented_cycle,
            is_demo=e.is_demo,
            source_quality=e.source_quality,
            loss_weight=-math.log(max(1.0 - loss_clamped, 1e-6)),
        )
    return graph


def validate_graph_entities(
    *,
    nodes: list[CanalNode],
    edges: list[CanalEdge],
    canals: list[Canal],
    outlets: list[Outlet],
    snap_tolerance_m: float = 250.0,
) -> ValidationReport:
    """Validate physical graph integrity, hydrology continuity, geometry snapping, and mass balance."""
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    unserved_villages: list[int] = []

    node_by_id: dict[str, CanalNode] = {n.id: n for n in nodes}
    canal_by_id: dict[str, Canal] = {c.id: c for c in canals}

    demo_count = (
        sum(1 for n in nodes if n.is_demo)
        + sum(1 for e in edges if e.is_demo)
        + sum(1 for c in canals if c.is_demo)
        + sum(1 for o in outlets if o.is_demo)
    )
    unverified_count = (
        sum(1 for n in nodes if n.source_quality == "digitized_unverified")
        + sum(1 for e in edges if e.source_quality == "digitized_unverified")
        + sum(1 for c in canals if c.source_quality == "digitized_unverified")
        + sum(1 for o in outlets if o.source_quality == "digitized_unverified")
    )

    # 1. Edge attribute & endpoint integrity
    for e in edges:
        if e.from_node_id not in node_by_id or e.to_node_id not in node_by_id or e.from_node_id == e.to_node_id:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="BROKEN_DIRECTION",
                    message=f"Edge '{e.edge_code or e.id}' has missing or invalid endpoints.",
                    entity_type="edge",
                    entity_id=e.id,
                    entity_code=e.edge_code,
                )
            )
            continue

        u_node = node_by_id[e.from_node_id]
        u_pt = _extract_point_coords(u_node.location)
        v_node = node_by_id[e.to_node_id]
        v_pt = _extract_point_coords(v_node.location)

        if e.capacity_cumecs is None or e.capacity_cumecs <= 0:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_CAPACITY",
                    message=f"Edge '{e.edge_code or e.id}' is missing a positive design capacity (m3/s).",
                    entity_type="edge",
                    entity_id=e.id,
                    entity_code=e.edge_code,
                    lon=u_pt[0] if u_pt else None,
                    lat=u_pt[1] if u_pt else None,
                )
            )

        if e.loss_coefficient is None or not (0.0 <= e.loss_coefficient <= 1.0):
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_LOSS_COEFFICIENT",
                    message=f"Edge '{e.edge_code or e.id}' is missing a valid loss_coefficient in [0, 1].",
                    entity_type="edge",
                    entity_id=e.id,
                    entity_code=e.edge_code,
                    lon=u_pt[0] if u_pt else None,
                    lat=u_pt[1] if u_pt else None,
                )
            )

        # Geometry endpoint snapping check
        if e.geometry and e.geometry.get("type") == "LineString":
            line_coords = e.geometry.get("coordinates") or []
            if len(line_coords) >= 2:
                start_pt = line_coords[0]
                end_pt = line_coords[-1]
                if u_pt is not None:
                    d_start = haversine_meters(u_pt[0], u_pt[1], float(start_pt[0]), float(start_pt[1]))
                    if d_start > snap_tolerance_m:
                        warnings.append(
                            ValidationIssue(
                                severity="warning",
                                code="GEOMETRY_SNAP_MISMATCH",
                                message=(
                                    f"Edge '{e.edge_code or e.id}' start vertex is {d_start:.0f}m away from "
                                    f"node '{u_node.node_code}' (tolerance {snap_tolerance_m:.0f}m)."
                                ),
                                entity_type="edge",
                                entity_id=e.id,
                                entity_code=e.edge_code,
                                lon=u_pt[0],
                                lat=u_pt[1],
                            )
                        )
                if v_pt is not None:
                    d_end = haversine_meters(v_pt[0], v_pt[1], float(end_pt[0]), float(end_pt[1]))
                    if d_end > snap_tolerance_m:
                        warnings.append(
                            ValidationIssue(
                                severity="warning",
                                code="GEOMETRY_SNAP_MISMATCH",
                                message=(
                                    f"Edge '{e.edge_code or e.id}' end vertex is {d_end:.0f}m away from "
                                    f"node '{v_node.node_code}' (tolerance {snap_tolerance_m:.0f}m)."
                                ),
                                entity_type="edge",
                                entity_id=e.id,
                                entity_code=e.edge_code,
                                lon=v_pt[0],
                                lat=v_pt[1],
                            )
                        )

    graph = build_networkx_graph(nodes, edges, active_only=True)
    source_ids = {n.id for n in nodes if n.node_type in SOURCE_NODE_TYPES}

    # 2. Reachability from at least one active source for every village demand point
    reachable_from_any_source: set[str] = set()
    for s_id in source_ids:
        if s_id in graph:
            reachable_from_any_source.add(s_id)
            reachable_from_any_source.update(nx.descendants(graph, s_id))

    for n in nodes:
        if n.node_type == "village_demand_point" and n.id not in reachable_from_any_source:
            pt = _extract_point_coords(n.location)
            if n.village_lgd_code is not None:
                unserved_villages.append(n.village_lgd_code)
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="UNREACHABLE_VILLAGE",
                    message=(
                        f"Village demand node '{n.name_en or n.node_code}' "
                        f"(LGD {n.village_lgd_code}) is unserved — not reachable from any reservoir or barrage."
                    ),
                    entity_type="node",
                    entity_id=n.id,
                    entity_code=n.node_code,
                    lon=pt[0] if pt else None,
                    lat=pt[1] if pt else None,
                )
            )

    # 3. Disconnected weakly-connected components containing demand with zero sources
    for comp in nx.weakly_connected_components(graph):
        comp_has_source = any(node_by_id[nid].node_type in SOURCE_NODE_TYPES for nid in comp)
        demand_nodes = [node_by_id[nid] for nid in comp if node_by_id[nid].node_type in DEMAND_NODE_TYPES]
        if demand_nodes and not comp_has_source:
            rep = demand_nodes[0]
            pt = _extract_point_coords(rep.location)
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DEMAND_COMPONENT_NO_SOURCE",
                    message=(
                        f"Disconnected component containing {len(demand_nodes)} demand node(s) "
                        f"(e.g. '{rep.node_code}') has no source reservoir or barrage."
                    ),
                    entity_type="node",
                    entity_id=rep.id,
                    entity_code=rep.node_code,
                    lon=pt[0] if pt else None,
                    lat=pt[1] if pt else None,
                )
            )

    # 4. Illegal cycle detection (allow only cycles explicitly documented)
    for cycle in nx.simple_cycles(graph):
        cycle_edges: list[CanalEdge] = []
        edge_lookup = {(e.from_node_id, e.to_node_id): e for e in edges if e.is_active is not False}
        for i, uid in enumerate(cycle):
            vid = cycle[(i + 1) % len(cycle)]
            if (uid, vid) in edge_lookup:
                cycle_edges.append(edge_lookup[(uid, vid)])
        is_documented = bool(cycle_edges) and all(ce.documented_cycle for ce in cycle_edges)
        first_node = node_by_id[cycle[0]]
        pt = _extract_point_coords(first_node.location)
        codes = " -> ".join(node_by_id[nid].node_code for nid in cycle)
        if is_documented:
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="DOCUMENTED_CYCLE",
                    message=f"Documented return/conjunctive-use cycle observed: {codes}.",
                    entity_type="node",
                    entity_id=first_node.id,
                    entity_code=first_node.node_code,
                    lon=pt[0] if pt else None,
                    lat=pt[1] if pt else None,
                )
            )
        else:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="ILLEGAL_CYCLE",
                    message=f"Illegal directed cycle detected in hydraulic graph: {codes}.",
                    entity_type="node",
                    entity_id=first_node.id,
                    entity_code=first_node.node_code,
                    lon=pt[0] if pt else None,
                    lat=pt[1] if pt else None,
                )
            )

    # 5. Capacity continuity at intermediate nodes (downstream > upstream)
    for nid, n in node_by_id.items():
        if n.node_type in SOURCE_NODE_TYPES or nid not in graph:
            continue
        in_edges = list(graph.in_edges(nid, data=True))
        out_edges = list(graph.out_edges(nid, data=True))
        if not in_edges or not out_edges:
            continue
        upstream_total = sum(float(d.get("capacity_cumecs") or 0.0) for _, _, d in in_edges)
        downstream_max = max(float(d.get("capacity_cumecs") or 0.0) for _, _, d in out_edges)
        if upstream_total > 0 and downstream_max > upstream_total * 1.05:
            pt = _extract_point_coords(n.location)
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="CAPACITY_CONTINUITY",
                    message=(
                        f"Downstream capacity ({downstream_max:.2f} m3/s) exceeds upstream inflow capacity "
                        f"({upstream_total:.2f} m3/s) at node '{n.node_code}'."
                    ),
                    entity_type="node",
                    entity_id=n.id,
                    entity_code=n.node_code,
                    lon=pt[0] if pt else None,
                    lat=pt[1] if pt else None,
                )
            )

    # 6. Mass balance sanity: sum of outlet design discharges vs parent canal design capacity
    outlets_by_canal: dict[str, float] = {}
    for o in outlets:
        if o.design_discharge_cumecs is not None and o.design_discharge_cumecs > 0:
            outlets_by_canal[o.canal_id] = outlets_by_canal.get(o.canal_id, 0.0) + float(o.design_discharge_cumecs)

    for canal_id, outlet_sum in outlets_by_canal.items():
        canal = canal_by_id.get(canal_id)
        if canal and canal.design_capacity_cumecs and canal.design_capacity_cumecs > 0:
            if outlet_sum > canal.design_capacity_cumecs * 1.10:
                warnings.append(
                    ValidationIssue(
                        severity="warning",
                        code="OUTLET_MASS_BALANCE_EXCEEDANCE",
                        message=(
                            f"Canal '{canal.code}' sum of outlet capacities ({outlet_sum:.2f} m3/s) exceeds "
                            f"parent canal capacity ({canal.design_capacity_cumecs:.2f} m3/s)."
                        ),
                        entity_type="canal",
                        entity_id=canal.id,
                        entity_code=canal.code,
                    )
                )

    summary = {
        "nodes": len(nodes),
        "edges": len(edges),
        "canals": len(canals),
        "outlets": len(outlets),
        "errors": len(errors),
        "warnings": len(warnings),
        "unserved_villages": len(unserved_villages),
    }

    return ValidationReport(
        is_valid=len(errors) == 0,
        summary=summary,
        errors=errors,
        warnings=warnings,
        unserved_villages=unserved_villages,
        demo_entity_count=demo_count,
        unverified_entity_count=unverified_count,
    )


async def run_validation(db: AsyncSession, *, district_lgd: int | None = None) -> ValidationReport:
    """Load network entities from database and execute full validation."""
    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    if district_lgd is not None:
        filtered_nodes = [
            n
            for n in nodes
            if n.district_lgd_code == district_lgd or n.district_lgd_code is None
        ]
        node_ids = {n.id for n in filtered_nodes}
        edges = [
            e
            for e in (await db.execute(select(CanalEdge))).scalars().all()
            if e.from_node_id in node_ids and e.to_node_id in node_ids
        ]
        nodes = filtered_nodes
    else:
        edges = list((await db.execute(select(CanalEdge))).scalars().all())
    canals = list((await db.execute(select(Canal))).scalars().all())
    outlets = list((await db.execute(select(Outlet))).scalars().all())
    return validate_graph_entities(nodes=nodes, edges=edges, canals=canals, outlets=outlets)


def compute_feasible_paths(
    graph: nx.DiGraph,
    *,
    from_node_id: str,
    to_node_id: str,
    max_paths: int = 10,
) -> list[ComputedPath]:
    """Compute simple paths from `from_node_id` to `to_node_id` sorted by lowest cumulative loss."""
    if from_node_id not in graph or to_node_id not in graph:
        return []
    if not nx.has_path(graph, from_node_id, to_node_id):
        return []

    raw_paths = list(nx.all_simple_paths(graph, source=from_node_id, target=to_node_id, cutoff=24))
    computed: list[ComputedPath] = []
    for node_path in raw_paths[: max_paths * 3]:
        delivery = 1.0
        bottleneck = float("inf")
        total_time = 0.0
        total_km = 0.0
        steps: list[PathStep] = []
        edge_ids: list[str] = []

        for u, v in zip(node_path, node_path[1:]):
            edata = graph.get_edge_data(u, v)
            loss = float(edata.get("loss_coefficient") or 0.0)
            cap = float(edata.get("capacity_cumecs") or 0.0)
            tt = float(edata.get("travel_time_hours") or 0.0)
            length = float(edata.get("length_km") or 0.0)

            delivery *= max(0.0, 1.0 - loss)
            if cap > 0:
                bottleneck = min(bottleneck, cap)
            else:
                bottleneck = 0.0
            total_time += tt
            total_km += length
            edge_id = str(edata.get("edge_id") or "")
            edge_ids.append(edge_id)

            steps.append(
                PathStep(
                    edge_id=edge_id,
                    edge_code=edata.get("edge_code"),
                    from_node_id=u,
                    from_node_code=str(graph.nodes[u].get("node_code") or u),
                    to_node_id=v,
                    to_node_code=str(graph.nodes[v].get("node_code") or v),
                    edge_type=str(edata.get("edge_type") or "distributary"),
                    capacity_m3s=round(cap, 4),
                    loss_coefficient=round(loss, 4),
                    travel_time_hours=round(tt, 2),
                    length_km=round(length, 3),
                )
            )

        cumulative_loss = max(0.0, min(1.0, 1.0 - delivery))
        computed.append(
            ComputedPath(
                from_node_id=from_node_id,
                to_node_id=to_node_id,
                node_ids=list(node_path),
                node_codes=[str(graph.nodes[nid].get("node_code") or nid) for nid in node_path],
                edge_ids=edge_ids,
                steps=steps,
                cumulative_loss=round(cumulative_loss, 4),
                delivery_fraction=round(delivery, 4),
                bottleneck_capacity_m3s=round(0.0 if bottleneck == float("inf") else bottleneck, 4),
                total_travel_time_hours=round(total_time, 2),
                total_length_km=round(total_km, 3),
            )
        )

    computed.sort(key=lambda p: (p.cumulative_loss, len(p.steps), -p.bottleneck_capacity_m3s))
    return computed[:max_paths]


def classify_head_tail(
    *,
    nodes: list[CanalNode],
    edges: list[CanalEdge],
    canals: list[Canal],
    villages_by_lgd: dict[int, Village],
    vsl_rows: list[VillageSourceLink],
) -> list[ReachClassification]:
    """Compute head / middle / tail reach classification per village along feeder canals."""
    graph = build_networkx_graph(nodes, edges, active_only=True)
    canal_by_id = {c.id: c for c in canals}
    vsl_by_village: dict[int, VillageSourceLink] = {r.village_lgd_code: r for r in vsl_rows}
    source_nodes = [n for n in nodes if n.node_type in SOURCE_NODE_TYPES]

    raw_entries: list[tuple[CanalNode, str | None, str | None, float, float]] = []
    for n in nodes:
        if n.node_type != "village_demand_point" or n.village_lgd_code is None:
            continue
        best_path: ComputedPath | None = None
        best_source: CanalNode | None = None
        for src in source_nodes:
            paths = compute_feasible_paths(graph, from_node_id=src.id, to_node_id=n.id, max_paths=1)
            if paths and (best_path is None or paths[0].cumulative_loss < best_path.cumulative_loss):
                best_path = paths[0]
                best_source = src
        dist_km = best_path.total_length_km if best_path else 0.0
        loss = best_path.cumulative_loss if best_path else 1.0
        src_code = best_source.node_code if best_source else None
        in_edges = list(graph.in_edges(n.id, data=True))
        canal_id = str(in_edges[0][2].get("canal_id")) if in_edges and in_edges[0][2].get("canal_id") else None
        raw_entries.append((n, canal_id, src_code, dist_km, loss))

    max_dist = max((e[3] for e in raw_entries), default=1.0) or 1.0
    min_dist = min((e[3] for e in raw_entries), default=0.0)
    span = max(max_dist - min_dist, 1e-6)

    classifications: list[ReachClassification] = []
    for n, canal_id, src_code, dist_km, loss in raw_entries:
        assert n.village_lgd_code is not None
        vsl = vsl_by_village.get(n.village_lgd_code)
        eff_canal_id = vsl.canal_id if (vsl and vsl.canal_id) else canal_id
        canal = canal_by_id.get(eff_canal_id) if eff_canal_id else None

        pos = n.reach_position or (vsl.reach_position if vsl else None)
        if not pos:
            ratio = (dist_km - min_dist) / span
            pos = "head" if ratio <= 0.333 else ("middle" if ratio <= 0.667 else "tail")

        v_row = villages_by_lgd.get(n.village_lgd_code)
        classifications.append(
            ReachClassification(
                village_lgd_code=n.village_lgd_code,
                village_name_en=v_row.name_en if v_row else (n.name_en or str(n.village_lgd_code)),
                node_id=n.id,
                canal_id=canal.id if canal else None,
                canal_code=canal.code if canal else None,
                canal_name=canal.name_en if canal else None,
                source_code=src_code,
                reach_position=pos,
                distance_from_source_km=round(dist_km, 2),
                cumulative_loss=round(loss, 4),
            )
        )
    classifications.sort(key=lambda c: (c.distance_from_source_km, c.village_lgd_code))
    return classifications
