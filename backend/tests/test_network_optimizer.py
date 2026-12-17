from app.demo_data import VILLAGES
from app.network import path_for
from app.optimizer import build_linear_model, _budgets, _edge_coefficient, solve_classical


def test_connectivity_is_directed_and_transfer_is_opt_in():
    assert path_for("godavari-demo", "village-tail", allow_transfer=False) is None
    route = path_for("godavari-demo", "village-tail", allow_transfer=True)
    assert route is not None
    assert any(edge["kind"] == "inter-basin transfer" for edge in route["edges"])


def test_unconnected_village_receives_no_water_and_classical_result_is_feasible():
    result = solve_classical(include_transfer=True)
    unconnected = next(row for row in result["allocations"] if row["village_id"] == "village-unconnected")
    assert unconnected["allocated_mcm"] == 0
    assert result["feasible"]
    assert result["constraint_violations"] == []


def test_classical_solver_respects_shared_source_and_edge_capacities():
    routes, values, _, _, _ = build_linear_model(VILLAGES, True)
    source_use = {source_id: 0.0 for source_id in _budgets(True)}
    edge_use = {}
    for route, value in zip(routes, values):
        source_use[route["source_id"]] += value / route["efficiency"]
        for edge in route["edges"]:
            edge_use[edge["id"]] = edge_use.get(edge["id"], 0) + value * _edge_coefficient(route, edge["id"])
    for source, volume in source_use.items():
        assert volume <= _budgets(True)[source] + 1e-6
    from app.demo_data import EDGES
    for edge in EDGES:
        assert edge_use.get(edge["id"], 0) <= edge["capacity_mcm"] + 1e-6
    result = solve_classical(include_transfer=True)
    allocated = {row["village_id"]: row["allocated_mcm"] for row in result["allocations"]}
    for village in VILLAGES:
        assert allocated[village["id"]] <= village["demand_mcm"] + 1e-6


def test_severe_drought_preserves_minimum_reserves(monkeypatch):
    import app.optimizer as optimizer
    drought_sources = []
    for source in optimizer.SOURCES:
        drought_sources.append({**source, "storage_mcm": source["minimum_reserve_mcm"] + source["environmental_release_mcm"] + source["drinking_reserve_mcm"], "release_limit_mcm": 0})
    monkeypatch.setattr(optimizer, "SOURCES", drought_sources)
    result = optimizer.solve_classical(False)
    assert result["total_allocated_mcm"] == 0
    assert result["total_shortage_mcm"] == sum(v["demand_mcm"] for v in optimizer.VILLAGES)


def test_transfer_volume_is_bounded_by_infrastructure_and_source_budget():
    result = solve_classical(include_transfer=True)
    assert result["transfer_gross_mcm"] <= 6 + 1e-6
    assert result["feasible"]


def test_source_availability_factor_scales_only_releasable_budget():
    full = solve_classical(False, availability_factor=1.0)
    half = solve_classical(False, availability_factor=0.5)
    none = solve_classical(False, availability_factor=0.0)
    assert half["source_budgets_mcm"]["krishna-demo"] == full["source_budgets_mcm"]["krishna-demo"] / 2
    assert half["total_allocated_mcm"] <= full["total_allocated_mcm"]
    assert none["total_allocated_mcm"] == 0
