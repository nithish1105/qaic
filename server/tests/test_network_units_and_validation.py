"""Unit conversion, graph validation error/warning fixtures, and hand-checked path loss tests."""

from __future__ import annotations

import math

import pytest

from app.models.network import Canal, CanalEdge, CanalNode, Outlet
from app.network.units import (
    acre_feet_to_m3,
    acres_to_hectares,
    convert_flow_to_m3s,
    convert_volume_to_m3,
    cusecs_to_m3s,
    hectares_to_acres,
    m3_to_acre_feet,
    m3_to_mcm,
    m3_to_tmc,
    m3s_to_cusecs,
    mcm_to_m3,
    tmc_to_m3,
    tmc_to_mcm,
)
from app.network.validate import build_networkx_graph, compute_feasible_paths, validate_graph_entities


def test_si_unit_conversions_exact() -> None:
    # 1 TMC = 10^9 * 0.3048^3 m3 = 28,316,846.592 m3
    assert math.isclose(tmc_to_m3(1.0), 28_316_846.592, rel_tol=1e-9)
    assert math.isclose(m3_to_tmc(tmc_to_m3(12.5)), 12.5, rel_tol=1e-9)
    assert math.isclose(tmc_to_mcm(1.0), 28.316846592, rel_tol=1e-9)

    # 1000 cusecs = 28.316846592 m3/s
    assert math.isclose(cusecs_to_m3s(1000.0), 28.316846592, rel_tol=1e-9)
    assert math.isclose(m3s_to_cusecs(cusecs_to_m3s(750.0)), 750.0, rel_tol=1e-9)

    # 1 acre-foot = 43560 * 0.3048^3 = 1233.48183754752 m3
    assert math.isclose(acre_feet_to_m3(1.0), 1233.48183754752, rel_tol=1e-9)
    assert math.isclose(m3_to_acre_feet(acre_feet_to_m3(500.0)), 500.0, rel_tol=1e-9)

    assert math.isclose(m3_to_mcm(mcm_to_m3(42.0)), 42.0, rel_tol=1e-9)
    assert math.isclose(hectares_to_acres(acres_to_hectares(10.0)), 10.0, rel_tol=1e-9)
    assert math.isclose(convert_volume_to_m3(2.0, "TMC"), tmc_to_m3(2.0), rel_tol=1e-9)
    assert math.isclose(convert_flow_to_m3s(100.0, "cusecs"), cusecs_to_m3s(100.0), rel_tol=1e-9)


def test_validation_catches_broken_graph_patterns() -> None:
    # Build broken fixtures covering unserved village, disconnected component, illegal cycle,
    # missing capacity/loss, downstream > upstream warning, snap mismatch, and outlet mass balance exceedance.
    c_main = Canal(id="c1", code="MC-1", name_en="Main", hierarchy_type="main_canal", design_capacity_cumecs=20.0)
    n_res = CanalNode(id="n_res", node_code="RES", node_type="reservoir", location={"type": "Point", "coordinates": [80.0, 16.0]})
    n_j1 = CanalNode(id="n_j1", node_code="J1", node_type="canal_junction", location={"type": "Point", "coordinates": [80.1, 16.0]})
    n_j2 = CanalNode(id="n_j2", node_code="J2", node_type="canal_junction", location={"type": "Point", "coordinates": [80.2, 16.0]})
    n_unserved = CanalNode(
        id="n_unserved",
        node_code="V-UNSERVED",
        node_type="village_demand_point",
        village_lgd_code=999001,
        location={"type": "Point", "coordinates": [80.4, 16.2]},
    )

    edges = [
        CanalEdge(
            id="e1",
            edge_code="E1",
            from_node_id="n_res",
            to_node_id="n_j1",
            edge_type="main_canal",
            capacity_cumecs=10.0,
            loss_coefficient=0.05,
            # Deliberately unsnapped (> 250m from 80.0, 16.0)
            geometry={"type": "LineString", "coordinates": [[80.05, 16.0], [80.1, 16.0]]},
        ),
        CanalEdge(
            id="e2",
            edge_code="E2",
            from_node_id="n_j1",
            to_node_id="n_j2",
            edge_type="distributary",
            # Downstream capacity 15 > upstream 10 -> warning CAPACITY_CONTINUITY
            capacity_cumecs=15.0,
            # Missing loss_coefficient -> error MISSING_LOSS_COEFFICIENT
            loss_coefficient=None,
        ),
        CanalEdge(
            id="e_cycle",
            edge_code="E_CYCLE",
            from_node_id="n_j2",
            to_node_id="n_j1",
            edge_type="distributary",
            # Missing capacity -> error MISSING_CAPACITY + illegal cycle J1 -> J2 -> J1
            capacity_cumecs=None,
            loss_coefficient=0.05,
            documented_cycle=False,
        ),
    ]

    # Sum of outlets (25.0) > parent canal c1 capacity (20.0 * 1.10 = 22.0) -> mass balance warning
    outlets = [
        Outlet(id="o1", outlet_code="O1", canal_id="c1", design_discharge_cumecs=13.0),
        Outlet(id="o2", outlet_code="O2", canal_id="c1", design_discharge_cumecs=12.0),
    ]

    report = validate_graph_entities(
        nodes=[n_res, n_j1, n_j2, n_unserved],
        edges=edges,
        canals=[c_main],
        outlets=outlets,
    )
    assert report.is_valid is False
    error_codes = {e.code for e in report.errors}
    warning_codes = {w.code for w in report.warnings}

    assert "UNREACHABLE_VILLAGE" in error_codes
    assert "DEMAND_COMPONENT_NO_SOURCE" in error_codes
    assert "ILLEGAL_CYCLE" in error_codes
    assert "MISSING_CAPACITY" in error_codes
    assert "MISSING_LOSS_COEFFICIENT" in error_codes
    assert 999001 in report.unserved_villages

    assert "CAPACITY_CONTINUITY" in warning_codes
    assert "GEOMETRY_SNAP_MISMATCH" in warning_codes
    assert "OUTLET_MASS_BALANCE_EXCEEDANCE" in warning_codes


def test_documented_cycle_is_not_blocking_error() -> None:
    n_res = CanalNode(id="res", node_code="RES", node_type="reservoir")
    n_a = CanalNode(id="a", node_code="A", node_type="canal_junction")
    n_b = CanalNode(id="b", node_code="B", node_type="canal_junction")
    n_v = CanalNode(id="v", node_code="V1", node_type="village_demand_point", village_lgd_code=589725)

    edges = [
        CanalEdge(id="e0", edge_code="E0", from_node_id="res", to_node_id="a", edge_type="main_canal", capacity_cumecs=50.0, loss_coefficient=0.02),
        CanalEdge(id="e1", edge_code="E1", from_node_id="a", to_node_id="b", edge_type="distributary", capacity_cumecs=20.0, loss_coefficient=0.05, documented_cycle=True),
        CanalEdge(id="e2", edge_code="E2", from_node_id="b", to_node_id="a", edge_type="link_canal", capacity_cumecs=10.0, loss_coefficient=0.05, documented_cycle=True),
        CanalEdge(id="e3", edge_code="E3", from_node_id="b", to_node_id="v", edge_type="outlet_supply", capacity_cumecs=5.0, loss_coefficient=0.04),
    ]
    report = validate_graph_entities(nodes=[n_res, n_a, n_b, n_v], edges=edges, canals=[], outlets=[])
    assert report.is_valid is True
    assert any(w.code == "DOCUMENTED_CYCLE" for w in report.warnings)


def test_hand_checked_path_loss_and_bottleneck_calculation() -> None:
    # Two paths from RES -> VILL:
    # Path 1 (direct canal): losses 0.10 then 0.20 => delivery = 0.90 * 0.80 = 0.72 => cum_loss = 0.28, bottleneck = min(50, 12) = 12 m3/s
    # Path 2 (link canal): losses 0.05 then 0.10 => delivery = 0.95 * 0.90 = 0.855 => cum_loss = 0.145, bottleneck = min(30, 8) = 8 m3/s
    n_res = CanalNode(id="res", node_code="RES", node_type="reservoir")
    n_a = CanalNode(id="a", node_code="A", node_type="canal_junction")
    n_b = CanalNode(id="b", node_code="B", node_type="transfer_pump_station")
    n_vil = CanalNode(id="vil", node_code="VIL", node_type="village_demand_point", village_lgd_code=1001)

    edges = [
        CanalEdge(id="e_ra", edge_code="ERA", from_node_id="res", to_node_id="a", edge_type="main_canal", capacity_cumecs=50.0, loss_coefficient=0.10, travel_time_hours=2.0, length_km=10.0),
        CanalEdge(id="e_av", edge_code="EAV", from_node_id="a", to_node_id="vil", edge_type="distributary", capacity_cumecs=12.0, loss_coefficient=0.20, travel_time_hours=3.0, length_km=15.0),
        CanalEdge(id="e_rb", edge_code="ERB", from_node_id="res", to_node_id="b", edge_type="link_canal", capacity_cumecs=30.0, loss_coefficient=0.05, travel_time_hours=1.5, length_km=12.0),
        CanalEdge(id="e_bv", edge_code="EBV", from_node_id="b", to_node_id="vil", edge_type="pipeline", capacity_cumecs=8.0, loss_coefficient=0.10, travel_time_hours=1.0, length_km=8.0),
    ]
    g = build_networkx_graph([n_res, n_a, n_b, n_vil], edges)
    paths = compute_feasible_paths(g, from_node_id="res", to_node_id="vil")
    assert len(paths) == 2

    # Sorted by lowest cumulative loss first
    best, second = paths[0], paths[1]
    assert best.node_codes == ["RES", "B", "VIL"]
    assert math.isclose(best.delivery_fraction, 0.855, abs_tol=1e-4)
    assert math.isclose(best.cumulative_loss, 0.145, abs_tol=1e-4)
    assert math.isclose(best.bottleneck_capacity_m3s, 8.0, abs_tol=1e-4)
    assert math.isclose(best.total_travel_time_hours, 2.5, abs_tol=1e-4)
    assert math.isclose(best.total_length_km, 20.0, abs_tol=1e-4)

    assert second.node_codes == ["RES", "A", "VIL"]
    assert math.isclose(second.delivery_fraction, 0.72, abs_tol=1e-4)
    assert math.isclose(second.cumulative_loss, 0.28, abs_tol=1e-4)
    assert math.isclose(second.bottleneck_capacity_m3s, 12.0, abs_tol=1e-4)
