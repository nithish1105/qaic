"""Deterministic synthetic demo water network builder anchored on real LGD villages."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.models.regions import Basin, DataSource, District, Village
from app.network.units import cusecs_to_m3s, tmc_to_m3
from app.network.validate import ValidationReport, run_validation


@dataclass(frozen=True)
class DemoNetworkSeedResult:
    region_district_lgd: int
    reservoirs: int
    river_gauges: int
    canals: int
    nodes: int
    edges: int
    outlets: int
    command_areas: int
    villages_linked: int
    transfer_links: int
    constraints: int
    validation: ValidationReport


def _line_geom(p1: tuple[float, float], p2: tuple[float, float]) -> dict[str, Any]:
    return {"type": "LineString", "coordinates": [[p1[0], p1[1]], [p2[0], p2[1]]]}


def _point_geom(pt: tuple[float, float]) -> dict[str, Any]:
    return {"type": "Point", "coordinates": [pt[0], pt[1]]}


def _box_multipolygon(lon: float, lat: float, radius_deg: float = 0.015) -> dict[str, Any]:
    return {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [
                    [lon - radius_deg, lat - radius_deg],
                    [lon + radius_deg, lat - radius_deg],
                    [lon + radius_deg, lat + radius_deg],
                    [lon - radius_deg, lat + radius_deg],
                    [lon - radius_deg, lat - radius_deg],
                ]
            ]
        ],
    }


def _approx_km(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    dlon = (p2[0] - p1[0]) * 111.32 * math.cos(math.radians((p1[1] + p2[1]) / 2.0))
    dlat = (p2[1] - p1[1]) * 110.57
    return max(0.5, round(math.hypot(dlon, dlat), 2))


async def seed_demo_network(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    seed: int = 42,
    village_count: int = 48,
) -> DemoNetworkSeedResult:
    """Deterministically generate a plausible, validated is_demo=true network on top of real villages."""
    rng = random.Random(seed)
    target_villages_count = max(40, min(80, village_count))

    district = await db.get(District, region_lgd)
    if district is None:
        # Fallback to first district having villages
        first_v = (await db.execute(select(Village).limit(1))).scalar_one_or_none()
        if first_v is None:
            raise ValueError("No villages loaded in database. Run `python -m app.cli load-boundaries` first.")
        region_lgd = first_v.district_lgd_code
        district = await db.get(District, region_lgd)

    villages = list(
        (
            await db.execute(
                select(Village)
                .where(Village.district_lgd_code == region_lgd)
                .order_by(Village.lgd_code.asc())
            )
        ).scalars().all()
    )
    if len(villages) < 40:
        # Top up with any available villages if selected district lacks >=40 rows
        villages = list((await db.execute(select(Village).order_by(Village.lgd_code.asc()).limit(target_villages_count))).scalars().all())
    if not villages:
        raise ValueError("Cannot generate demo network without village records.")

    # Pick deterministic subset sorted west-to-east (head to tail along delta slope)
    villages_sorted = sorted(
        villages,
        key=lambda v: (v.centroid_lon if v.centroid_lon is not None else 80.5, -(v.centroid_lat or 16.2), v.lgd_code),
    )
    if len(villages_sorted) > target_villages_count:
        step = len(villages_sorted) / target_villages_count
        chosen_villages = [villages_sorted[int(i * step)] for i in range(target_villages_count)]
    else:
        chosen_villages = villages_sorted

    # Idempotently clear prior is_demo network rows
    for model in (
        LegalConstraint,
        TransferLink,
        VillageSourceLink,
        CommandArea,
        Outlet,
        CanalEdge,
        CanalNode,
        Canal,
        Reservoir,
    ):
        await db.execute(delete(model).where(model.is_demo.is_(True)))
    await db.flush()

    # Provenance row
    src_name = f"Q-WATER AP Synthetic Demo Network (seed={seed})"
    src_row = (await db.execute(select(DataSource).where(DataSource.name == src_name))).scalar_one_or_none()
    if src_row is None:
        src_row = DataSource(
            name=src_name,
            provider="Q-WATER AP Synthetic Hydrology Generator",
            license="Internal Synthetic Demonstration Data (Not Official Survey)",
            notes=f"Generated deterministically with seed={seed} on real LGD district {region_lgd}.",
        )
        db.add(src_row)
        await db.flush()

    krishna_basin = (await db.execute(select(Basin).where(Basin.basin_code == "KRISHNA"))).scalar_one_or_none()
    if krishna_basin is None:
        krishna_basin = Basin(basin_code="KRISHNA", name_en="Krishna Basin", name_te="కృష్ణా బేసిన్", area_sq_km=258948.0)
        db.add(krishna_basin)
    godavari_basin = (await db.execute(select(Basin).where(Basin.basin_code == "GODAVARI"))).scalar_one_or_none()
    if godavari_basin is None:
        godavari_basin = Basin(basin_code="GODAVARI", name_en="Godavari Basin", name_te="గోదావరి బేసిన్", area_sq_km=312812.0)
        db.add(godavari_basin)
    await db.flush()

    # Coordinates anchor around district headworks / barrage & upstream Godavari link
    k_res_pt = (80.58, 16.51)
    k_barrage_pt = (80.605, 16.506)
    g_res_pt = (81.65, 17.24)
    g_pump_pt = (80.85, 16.82)
    gauge_up_pt = (80.22, 16.64)
    gauge_down_pt = (80.42, 16.56)

    # 2 Reservoirs (Krishna Barrage/Storage + Godavari Polavaram-side Headworks)
    res_krishna = Reservoir(
        code="DEMO-RES-KRS-01",
        name_en="Prakasam / Pulichintala Headworks (Demo)",
        name_te="ప్రకాశం / పులిచింతల (డెమో)",
        basin_id=krishna_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=28.5,
        full_reservoir_level_m=53.34,
        dead_storage_mcm=145.0,
        live_capacity_mcm=1150.0,
        dead_storage_m3=145_000_000.0,
        live_storage_m3=1_150_000_000.0,
        max_release_rate_m3s=450.0,
        storage_curve=[
            {"level_m": 40.0, "area_ha": 4200.0, "volume_mcm": 145.0},
            {"level_m": 45.0, "area_ha": 11500.0, "volume_mcm": 480.0},
            {"level_m": 50.0, "area_ha": 21200.0, "volume_mcm": 890.0},
            {"level_m": 53.34, "area_ha": 27600.0, "volume_mcm": 1295.0},
        ],
        location=_point_geom(k_res_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    res_godavari = Reservoir(
        code="DEMO-RES-GDV-02",
        name_en="Godavari Pattiseema Headworks (Demo)",
        name_te="గోదావరి పట్టిసీమ (డెమో)",
        basin_id=godavari_basin.id,
        district_lgd_code=None,
        elevation_m=41.0,
        full_reservoir_level_m=45.72,
        dead_storage_mcm=420.0,
        live_capacity_mcm=2130.0,
        dead_storage_m3=420_000_000.0,
        live_storage_m3=2_130_000_000.0,
        max_release_rate_m3s=650.0,
        storage_curve=[
            {"level_m": 28.0, "area_ha": 9000.0, "volume_mcm": 420.0},
            {"level_m": 36.0, "area_ha": 24000.0, "volume_mcm": 1120.0},
            {"level_m": 42.0, "area_ha": 39500.0, "volume_mcm": 1950.0},
            {"level_m": 45.72, "area_ha": 48000.0, "volume_mcm": 2550.0},
        ],
        location=_point_geom(g_res_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    db.add_all([res_krishna, res_godavari])
    await db.flush()

    # Canals: 1 river grouping + 1 main canal + 3 branches + 8 distributaries + 1 link canal
    river_group = Canal(
        code="DEMO-RIV-KRS",
        name_en="Lower Krishna River Reach (Demo)",
        name_te="దిగువ కృష్ణా నది",
        hierarchy_type="river_reach",
        reservoir_id=res_krishna.id,
        design_capacity_cumecs=450.0,
        minimum_flow_m3s=18.0,
        length_km=52.0,
        lining_status="unlined",
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    main_canal = Canal(
        code="DEMO-MC-KEB",
        name_en="Krishna Eastern Main Canal (Demo)",
        name_te="కృష్ణా తూర్పు ప్రధాన కాలువ",
        hierarchy_type="main_canal",
        reservoir_id=res_krishna.id,
        design_capacity_cumecs=120.0,
        minimum_flow_m3s=4.0,
        length_km=58.0,
        lining_status="lined",
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    link_canal = Canal(
        code="DEMO-LINK-GDV-KRS",
        name_en="Polavaram–Vijayawada Demo Link",
        name_te="పోలవరం-విజయవాడ అనుసంధాన కాలువ",
        hierarchy_type="link_canal",
        reservoir_id=res_godavari.id,
        design_capacity_cumecs=85.0,
        minimum_flow_m3s=0.0,
        length_km=112.0,
        lining_status="lined",
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    db.add_all([river_group, main_canal, link_canal])
    await db.flush()

    branch_canals: list[Canal] = []
    branch_specs = [
        ("DEMO-BR-NORTH", "Nuzvid Northern Branch (Demo)", 42.0, "partially_lined"),
        ("DEMO-BR-CENT", "Gudivada Central Branch (Demo)", 44.0, "partially_lined"),
        ("DEMO-BR-SOUTH", "Avanigadda Coastal Tail Branch (Demo)", 34.0, "unlined"),
    ]
    for b_code, b_name, b_cap, b_lining in branch_specs:
        bc = Canal(
            code=b_code,
            name_en=b_name,
            hierarchy_type="branch_canal",
            parent_canal_id=main_canal.id,
            reservoir_id=res_krishna.id,
            design_capacity_cumecs=b_cap,
            length_km=28.0,
            lining_status=b_lining,
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        )
        branch_canals.append(bc)
        db.add(bc)
    await db.flush()

    # 8 Distributaries mapped across the 3 branches (3 + 3 + 2)
    dist_canals: list[tuple[Canal, int, float, str]] = []
    dist_assignments = [
        (0, 14.0, "lined"),
        (0, 13.5, "partially_lined"),
        (0, 12.5, "partially_lined"),
        (1, 15.0, "partially_lined"),
        (1, 14.0, "unlined"),
        (1, 13.0, "unlined"),
        (2, 16.5, "unlined"),
        (2, 15.5, "unlined"),
    ]
    for idx, (br_idx, d_cap, d_lin) in enumerate(dist_assignments, start=1):
        dc = Canal(
            code=f"DEMO-DIST-0{idx}",
            name_en=f"Distributary Channel D-{idx} (Demo)",
            hierarchy_type="distributary",
            parent_canal_id=branch_canals[br_idx].id,
            design_capacity_cumecs=d_cap,
            length_km=16.0,
            lining_status=d_lin,
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        )
        dist_canals.append((dc, br_idx, d_cap, d_lin))
        db.add(dc)
    await db.flush()

    # Nodes
    n_k_res = CanalNode(
        node_code="N-RES-KRS-01",
        name_en=res_krishna.name_en,
        node_type="reservoir",
        reservoir_id=res_krishna.id,
        basin_id=krishna_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=28.5,
        max_release_m3s=450.0,
        location=_point_geom(k_res_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_k_barrage = CanalNode(
        node_code="N-BAR-KRS-01",
        name_en="Prakasam Barrage Offtake (Demo)",
        node_type="barrage",
        basin_id=krishna_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=17.4,
        max_release_m3s=120.0,
        reach_position="head",
        location=_point_geom(k_barrage_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_g_res = CanalNode(
        node_code="N-RES-GDV-02",
        name_en=res_godavari.name_en,
        node_type="reservoir",
        reservoir_id=res_godavari.id,
        basin_id=godavari_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=41.0,
        max_release_m3s=650.0,
        location=_point_geom(g_res_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_g_pump = CanalNode(
        node_code="N-PUMP-GDV-KRS",
        name_en="Pattiseema Inter-Basin Lift Pump (Demo)",
        node_type="transfer_pump_station",
        basin_id=godavari_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=32.0,
        max_release_m3s=85.0,
        location=_point_geom(g_pump_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_gauge_1 = CanalNode(
        node_code="N-GAUGE-KRS-UP",
        name_en="Upstream Krishna Gauge Station (Demo)",
        node_type="river_gauge",
        canal_id=river_group.id,
        basin_id=krishna_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=34.0,
        location=_point_geom(gauge_up_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_gauge_2 = CanalNode(
        node_code="N-GAUGE-KRS-MID",
        name_en="Midstream Barrage Approach Gauge (Demo)",
        node_type="river_gauge",
        canal_id=river_group.id,
        basin_id=krishna_basin.id,
        district_lgd_code=region_lgd,
        elevation_m=24.0,
        location=_point_geom(gauge_down_pt),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_reg_head = CanalNode(
        node_code="N-REG-KEB-HEAD",
        name_en="KEB Head Regulator (Demo)",
        node_type="regulator",
        canal_id=main_canal.id,
        district_lgd_code=region_lgd,
        elevation_m=15.8,
        chainage_km=2.0,
        reach_position="head",
        location=_point_geom((80.66, 16.49)),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    n_junc_main = CanalNode(
        node_code="N-JUNC-KEB-SPLIT",
        name_en="Central Bifurcation Junction (Demo)",
        node_type="canal_junction",
        canal_id=main_canal.id,
        district_lgd_code=region_lgd,
        elevation_m=12.4,
        chainage_km=18.5,
        reach_position="head",
        location=_point_geom((80.84, 16.43)),
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    all_nodes = [n_k_res, n_k_barrage, n_g_res, n_g_pump, n_gauge_1, n_gauge_2, n_reg_head, n_junc_main]
    db.add_all(all_nodes)
    await db.flush()

    edges: list[CanalEdge] = []

    def _add_edge(
        code: str,
        name: str,
        u: CanalNode,
        v: CanalNode,
        edge_type: str,
        cap_m3s: float,
        loss: float,
        lining: str,
        canal: Canal | None,
        min_flow: float = 0.0,
    ) -> None:
        u_coords = tuple(u.location["coordinates"])  # type: ignore[index]
        v_coords = tuple(v.location["coordinates"])  # type: ignore[index]
        dist_km = _approx_km((float(u_coords[0]), float(u_coords[1])), (float(v_coords[0]), float(v_coords[1])))
        ed = CanalEdge(
            edge_code=code,
            name_en=name,
            canal_id=canal.id if canal else None,
            from_node_id=u.id,
            to_node_id=v.id,
            edge_type=edge_type,
            capacity_cumecs=round(cap_m3s, 3),
            minimum_flow_m3s=round(min_flow, 3),
            length_km=dist_km,
            lining_status=lining,
            loss_coefficient=round(loss, 4),
            loss_source="CWC Seepage Guideline (Demo Synthetic)",
            loss_confidence="assumed",
            travel_time_hours=round(max(0.5, dist_km / 4.2), 2),
            is_active=True,
            seasonal_availability="kharif_rabi",
            geometry=_line_geom((float(u_coords[0]), float(u_coords[1])), (float(v_coords[0]), float(v_coords[1]))),
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        )
        edges.append(ed)
        db.add(ed)

    # River & main spine
    _add_edge("E-RIV-01", "Krishna River -> Upstream Gauge", n_k_res, n_gauge_1, "river_reach", 420.0, 0.02, "unlined", river_group, min_flow=18.0)
    _add_edge("E-RIV-02", "Upstream Gauge -> Approach Gauge", n_gauge_1, n_gauge_2, "river_reach", 410.0, 0.02, "unlined", river_group, min_flow=18.0)
    _add_edge("E-RIV-03", "Approach Gauge -> Prakasam Barrage", n_gauge_2, n_k_barrage, "river_reach", 395.0, 0.02, "unlined", river_group, min_flow=15.0)
    _add_edge("E-MC-01", "Barrage -> KEB Head Regulator", n_k_barrage, n_reg_head, "main_canal", 120.0, 0.03, "lined", main_canal)
    _add_edge("E-MC-02", "KEB Head Regulator -> Central Bifurcation", n_reg_head, n_junc_main, "main_canal", 118.0, 0.04, "lined", main_canal)

    # Inter-basin Godavari -> Krishna Link
    _add_edge("E-LNK-01", "Godavari Headworks -> Pattiseema Pump", n_g_res, n_g_pump, "link_canal", 85.0, 0.02, "lined", link_canal)
    _add_edge("E-LNK-02", "Pattiseema Lift -> KEB Head Regulator", n_g_pump, n_reg_head, "link_canal", 82.0, 0.05, "lined", link_canal)

    # Branch nodes anchored across realistic Krishna command span
    branch_coords = [(80.96, 16.48), (81.08, 16.34), (80.95, 16.12)]
    branch_nodes: list[CanalNode] = []
    for idx, (bc, coords) in enumerate(zip(branch_canals, branch_coords)):
        bn = CanalNode(
            node_code=f"N-BR-0{idx + 1}",
            name_en=f"{bc.name_en} Head",
            node_type="regulator",
            canal_id=bc.id,
            district_lgd_code=region_lgd,
            elevation_m=10.5 - idx * 1.1,
            reach_position="head" if idx == 0 else ("middle" if idx == 1 else "tail"),
            location=_point_geom(coords),
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        )
        branch_nodes.append(bn)
        db.add(bn)
    await db.flush()

    for idx, (bc, bn) in enumerate(zip(branch_canals, branch_nodes)):
        cap = float(bc.design_capacity_cumecs or 36.0)
        loss = 0.05 if idx == 0 else (0.08 if idx == 1 else 0.12)
        _add_edge(f"E-BR-0{idx + 1}", f"Split -> {bc.name_en}", n_junc_main, bn, "branch_canal", cap, loss, bc.lining_status, bc)

    # Distributaries (8) -> 24 Outlets (3 each) -> 48 real villages (2 per outlet)
    dist_nodes: list[CanalNode] = []
    dist_offsets = [
        (81.02, 16.52),
        (81.14, 16.49),
        (81.25, 16.45),
        (81.16, 16.37),
        (81.28, 16.31),
        (81.36, 16.25),
        (81.02, 16.06),
        (81.09, 15.96),
    ]
    for idx, ((dc, br_idx, d_cap, d_lin), coords) in enumerate(zip(dist_canals, dist_offsets), start=1):
        dn = CanalNode(
            node_code=f"N-DIST-0{idx}",
            name_en=f"{dc.name_en} Intake",
            node_type="canal_junction",
            canal_id=dc.id,
            district_lgd_code=region_lgd,
            elevation_m=8.0 - idx * 0.5,
            reach_position="head" if idx <= 3 else ("middle" if idx <= 6 else "tail"),
            location=_point_geom(coords),
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        )
        dist_nodes.append(dn)
        db.add(dn)
    await db.flush()

    for idx, ((dc, br_idx, d_cap, d_lin), dn) in enumerate(zip(dist_canals, dist_nodes), start=1):
        loss = 0.06 + idx * 0.015  # Deliberately steeper tail-end losses (0.075 .. 0.18)
        _add_edge(f"E-DIST-0{idx}", f"Branch -> {dc.name_en}", branch_nodes[br_idx], dn, "distributary", d_cap, loss, d_lin, dc)

    # Create 24 outlets (3 per distributary) & bind real villages cleanly
    outlets: list[Outlet] = []
    outlet_nodes: list[CanalNode] = []
    command_areas: list[CommandArea] = []
    village_idx = 0
    village_links_created = 0

    for d_idx, ((dc, _br_idx, d_cap, d_lin), dn) in enumerate(zip(dist_canals, dist_nodes)):
        d_pt = tuple(dn.location["coordinates"])  # type: ignore[index]
        reach_band = "head" if d_idx < 3 else ("middle" if d_idx < 6 else "tail")
        per_outlet_cap = round((d_cap * 0.90) / 3.0, 3)

        for slot in range(3):
            out_num = d_idx * 3 + slot + 1
            o_pt = (
                round(float(d_pt[0]) + (slot - 1) * 0.03 + rng.uniform(-0.008, 0.008), 5),
                round(float(d_pt[1]) + (slot - 1) * 0.02 + rng.uniform(-0.008, 0.008), 5),
            )
            onode = CanalNode(
                node_code=f"N-OUT-{out_num:02d}",
                name_en=f"Outlet Sluice #{out_num:02d} (Demo)",
                node_type="outlet",
                canal_id=dc.id,
                district_lgd_code=region_lgd,
                elevation_m=5.5 - (out_num * 0.12),
                reach_position=reach_band,
                location=_point_geom(o_pt),
                source_id=src_row.id,
                source_quality="demo_synthetic",
                is_demo=True,
            )
            db.add(onode)
            await db.flush()
            outlet_nodes.append(onode)

            outlet = Outlet(
                outlet_code=f"DEMO-OUT-{out_num:02d}",
                name_en=f"Sluice Outlet #{out_num:02d} ({reach_band.title()} Reach)",
                canal_id=dc.id,
                node_id=onode.id,
                design_discharge_cumecs=per_outlet_cap,
                command_area_ha=round(420.0 + rng.uniform(40.0, 260.0), 1),
                location=_point_geom(o_pt),
                source_id=src_row.id,
                source_quality="demo_synthetic",
                is_demo=True,
            )
            db.add(outlet)
            await db.flush()
            onode.outlet_id = outlet.id
            outlets.append(outlet)

            edge_loss = 0.04 if reach_band == "head" else (0.09 if reach_band == "middle" else 0.16)
            _add_edge(
                f"E-OUT-{out_num:02d}",
                f"{dc.code} -> {outlet.outlet_code}",
                dn,
                onode,
                "minor",
                per_outlet_cap,
                edge_loss,
                "partially_lined" if reach_band == "head" else "unlined",
                dc,
            )

            ca = CommandArea(
                code=f"DEMO-CA-{out_num:02d}",
                name_en=f"Command Block #{out_num:02d} ({dc.code})",
                outlet_id=outlet.id,
                canal_id=dc.id,
                district_lgd_code=region_lgd,
                ayacut_ha=outlet.command_area_ha,
                gross_command_area_ha=round(float(outlet.command_area_ha or 400.0) * 1.12, 1),
                culturable_command_area_ha=outlet.command_area_ha,
                geometry=_box_multipolygon(o_pt[0], o_pt[1], 0.012),
                source_id=src_row.id,
                source_quality="demo_synthetic",
                is_demo=True,
            )
            command_areas.append(ca)
            db.add(ca)

            # Link up to 2 real villages to each outlet (48 villages total across 24 outlets)
            for _ in range(2):
                if village_idx >= len(chosen_villages):
                    break
                v = chosen_villages[village_idx]
                village_idx += 1
                v_lon = float(v.centroid_lon if v.centroid_lon is not None else o_pt[0] + 0.01)
                v_lat = float(v.centroid_lat if v.centroid_lat is not None else o_pt[1] + 0.01)

                v_node = CanalNode(
                    node_code=f"N-VIL-{v.lgd_code}",
                    name_en=v.name_en,
                    name_te=v.name_te,
                    node_type="village_demand_point",
                    canal_id=dc.id,
                    village_lgd_code=v.lgd_code,
                    district_lgd_code=v.district_lgd_code,
                    outlet_id=outlet.id,
                    reach_position=reach_band,
                    location=_point_geom((v_lon, v_lat)),
                    source_id=src_row.id,
                    source_quality="demo_synthetic",
                    is_demo=True,
                )
                db.add(v_node)
                await db.flush()

                v_edge_loss = 0.03 if reach_band == "head" else (0.07 if reach_band == "middle" else 0.14)
                _add_edge(
                    f"E-VIL-{v.lgd_code}",
                    f"{outlet.outlet_code} -> {v.name_en}",
                    onode,
                    v_node,
                    "outlet_supply",
                    round(per_outlet_cap * 0.55, 3),
                    v_edge_loss,
                    "unlined",
                    dc,
                )
                db.add(
                    VillageSourceLink(
                        village_lgd_code=v.lgd_code,
                        outlet_id=outlet.id,
                        canal_id=dc.id,
                        reservoir_id=res_krishna.id,
                        priority_order=1,
                        share_fraction=1.0,
                        reach_position=reach_band,
                        source_id=src_row.id,
                        source_quality="demo_synthetic",
                        is_demo=True,
                    )
                )
                village_links_created += 1

    # TransferLink row + 3 Legal & Environmental Constraints
    t_link = TransferLink(
        code="DEMO-TRANS-GDV-KRS-01",
        name_en="Polavaram / Pattiseema -> Krishna Delta Transfer (Demo)",
        from_reservoir_id=res_godavari.id,
        to_reservoir_id=res_krishna.id,
        to_canal_id=main_canal.id,
        from_node_id=n_g_pump.id,
        to_node_id=n_reg_head.id,
        max_transfer_mcm_day=7.344,
        max_transfer_m3s=85.0,
        energy_cost_kwh_mcm=480.0,
        loss_fraction=0.05,
        source_id=src_row.id,
        source_quality="demo_synthetic",
        is_demo=True,
    )
    db.add(t_link)
    await db.flush()

    constraints = [
        LegalConstraint(
            code="DEMO-LEGAL-GDV-KRS-80TMC",
            title="Godavari-Krishna Inter-Basin Diversion Ceiling (Demo Award Cap)",
            constraint_type="tribunal_award",
            applies_to_type="transfer_link",
            applies_to_id=t_link.id,
            limit_value_si=tmc_to_m3(80.0),
            original_limit_value=80.0,
            original_unit="TMC",
            period="annual",
            source_document="GWDT / KWDT Inter-Basin Diversion Agreement (Demo Reference)",
            notes="Capped annual transfer budget from Godavari headworks to Krishna Delta command.",
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        ),
        LegalConstraint(
            code="DEMO-EFLOW-KRS-BARRAGE",
            title="Lower Krishna Estuary Minimum Environmental Flow (Demo)",
            constraint_type="environmental_flow",
            applies_to_type="reservoir",
            applies_to_id=res_krishna.id,
            limit_value_si=round(cusecs_to_m3s(530.0), 4),
            original_limit_value=530.0,
            original_unit="cusecs",
            period="continuous",
            source_document="Delta Ecological Maintenance Norm (Demo Synthetic)",
            notes="Must maintain estuarine salinity barrier downstream of Prakasam Barrage.",
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        ),
        LegalConstraint(
            code="DEMO-DRINK-VIJAYAWADA-RESERVE",
            title="Vijayawada & Delta Municipal Drinking Water Reserve (Demo)",
            constraint_type="drinking_water_reserve",
            applies_to_type="reservoir",
            applies_to_id=res_krishna.id,
            limit_value_si=tmc_to_m3(5.2),
            original_limit_value=5.2,
            original_unit="TMC",
            period="seasonal_kharif",
            source_document="AP Municipal Water Allocation Priority G.O. (Demo)",
            notes="Protected municipal intake volume prioritized ahead of agricultural releases.",
            source_id=src_row.id,
            source_quality="demo_synthetic",
            is_demo=True,
        ),
    ]
    db.add_all(constraints)
    await db.flush()

    validation = await run_validation(db)
    await db.commit()

    return DemoNetworkSeedResult(
        region_district_lgd=region_lgd,
        reservoirs=2,
        river_gauges=2,
        canals=len(branch_canals) + len(dist_canals) + 3,
        nodes=len(all_nodes) + len(branch_nodes) + len(dist_nodes) + len(outlet_nodes) + village_links_created,
        edges=len(edges),
        outlets=len(outlets),
        command_areas=len(command_areas),
        villages_linked=village_links_created,
        transfer_links=1,
        constraints=len(constraints),
        validation=validation,
    )
