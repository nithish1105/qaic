"""Unit & integration tests for Prompt 6 MILP/LP optimizer, fairness metrics, RBAC & approval lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.demand.demo_seed import seed_demo_demand
from app.models.agriculture import Crop
from app.models.auth import User
from app.models.demand import VillageDemandPeriod
from app.models.network import Canal, CanalEdge, CanalNode, LegalConstraint, Reservoir, VillageSourceLink
from app.models.operations import AllocationApproval, AllocationRun, Notification
from app.models.regions import Village
from app.network.demo_generator import seed_demo_network
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.fairness import (
    compute_all_fairness_metrics,
    compute_gini_coefficient,
    compute_head_tail_disparity,
    compute_proportional_fair_utility,
)
from app.optimizer.types import (
    EdgeInput,
    LegalConstraintInput,
    OptimizationProblemInstance,
    OptimizerConfig,
    OptimizerWeights,
    SECONDS_PER_WEEK,
    SourceInput,
    VillageDemandInput,
)
from app.services.boundaries import load_boundaries_from_dir
from tests.conftest import (
    create_test_farmer,
    create_test_official,
    login_farmer,
    login_official,
)


def _hand_3_village_instance(
    *,
    bottleneck_m3s: float = 20.0,
    reservoir_init_m3: float = 12_000_000.0,
    reservoir_inflow_m3: float = 4_000_000.0,
    drinking_per_village_m3: float = 20_000.0,
    irrigation_per_village_m3: float = 400_000.0,
    fairness_metric: str = "max_min",
    objective_mode: str = "weighted",
    legal_constraints: list[LegalConstraintInput] | None = None,
    enforce_hard_drinking: bool = False,
) -> OptimizationProblemInstance:
    """Build deterministic 1-reservoir, 1-bottleneck-reach, 3-village (head/middle/tail) synthetic network."""
    src = SourceInput(
        reservoir_id="res-1",
        code="RES-HAND",
        name_en="Hand Check Reservoir",
        source_node_id="n_res",
        dead_storage_m3=1_000_000.0,
        live_storage_m3=20_000_000.0,
        initial_storage_m3=reservoir_init_m3,
        max_release_m3s=50.0,
        inflows_by_scenario={
            "dry": [reservoir_inflow_m3 * 0.6, reservoir_inflow_m3 * 0.6],
            "normal": [reservoir_inflow_m3, reservoir_inflow_m3],
            "wet": [reservoir_inflow_m3 * 1.4, reservoir_inflow_m3 * 1.4],
        },
        evap_m3_per_period=[10_000.0, 10_000.0],
    )
    edges = [
        EdgeInput(
            edge_id="e_main",
            edge_code="E-MAIN-BOTTLENECK",
            edge_type="main_canal",
            from_node_id="n_res",
            to_node_id="n_junc",
            from_node_code="N_RES",
            to_node_code="N_JUNC",
            capacity_m3s=bottleneck_m3s,
            min_flow_m3s=0.0,
            loss_coefficient=0.0,
        ),
        EdgeInput(
            edge_id="e_head",
            edge_code="E-HEAD",
            edge_type="distributary",
            from_node_id="n_junc",
            to_node_id="n_v_head",
            from_node_code="N_JUNC",
            to_node_code="N_VH",
            capacity_m3s=30.0,
            min_flow_m3s=0.0,
            loss_coefficient=0.0,
        ),
        EdgeInput(
            edge_id="e_mid",
            edge_code="E-MID",
            edge_type="distributary",
            from_node_id="n_junc",
            to_node_id="n_v_mid",
            from_node_code="N_JUNC",
            to_node_code="N_VM",
            capacity_m3s=30.0,
            min_flow_m3s=0.0,
            loss_coefficient=0.0,
        ),
        EdgeInput(
            edge_id="e_tail",
            edge_code="E-TAIL",
            edge_type="distributary",
            from_node_id="n_junc",
            to_node_id="n_v_tail",
            from_node_code="N_JUNC",
            to_node_code="N_VT",
            capacity_m3s=30.0,
            min_flow_m3s=0.0,
            loss_coefficient=0.0,
        ),
    ]
    villages = []
    for code, name, nid, reach in [
        (589001, "Head Village", "n_v_head", "head"),
        (589002, "Middle Village", "n_v_mid", "middle"),
        (589003, "Tail Village", "n_v_tail", "tail"),
    ]:
        sc_map = {
            (1, "drinking"): drinking_per_village_m3,
            (1, "livestock_ind"): 5_000.0,
            (1, "irrigation"): irrigation_per_village_m3,
            (1, "approved_request"): 0.0,
            (2, "drinking"): drinking_per_village_m3,
            (2, "livestock_ind"): 5_000.0,
            (2, "irrigation"): irrigation_per_village_m3,
            (2, "approved_request"): 0.0,
        }
        villages.append(
            VillageDemandInput(
                village_lgd_code=code,
                village_name_en=name,
                node_id=nid,
                reach_position=reach,
                demands_by_scenario={"dry": sc_map, "normal": sc_map, "wet": sc_map},
            )
        )
    cfg = OptimizerConfig(
        horizon_weeks=2,
        scenario="normal",
        uncertainty_mode="single",
        fairness_metric=fairness_metric,  # type: ignore[arg-type]
        objective_mode=objective_mode,  # type: ignore[arg-type]
        weights=OptimizerWeights(deficit=1.0, fairness=0.5, loss=0.05, storage=0.02, transfer=0.02),
        carry_over_fraction=0.10,
        enforce_hard_drinking=enforce_hard_drinking,
        random_seed=42,
    )
    return OptimizationProblemInstance(
        sources=[src],
        all_node_ids=["n_res", "n_junc", "n_v_head", "n_v_mid", "n_v_tail"],
        edges=edges,
        transfer_links=[],
        villages=villages,
        legal_constraints=legal_constraints or [],
        config=cfg,
        period_labels=["W01", "W02"],
        is_demo=True,
    )


def test_fairness_metrics_exact_hand_arithmetic() -> None:
    """Verify Gini, max_min, head-tail disparity, and proportional-fair utility match manual formulas."""
    # Ratios g = [1.0, 0.5, 0.5] -> sum=2.0, pairwise diffs = |1-0.5| + |1-0.5| + |0.5-0.5| = 1.0 -> G = 1 / (3 * 2) = 0.166667
    delivered = [100.0, 50.0, 50.0]
    demand = [100.0, 100.0, 100.0]
    reaches = ["head", "middle", "tail"]

    gini = compute_gini_coefficient(delivered, demand)
    assert abs(gini - (1.0 / 6.0)) < 1e-5

    ht = compute_head_tail_disparity(delivered, demand, reaches)
    assert abs(ht["head_avg_deficit_ratio"] - 0.0) < 1e-5
    assert abs(ht["tail_avg_deficit_ratio"] - 0.5) < 1e-5
    assert abs(ht["head_tail_gap"] - 0.5) < 1e-5

    summary = compute_all_fairness_metrics(delivered, demand, reaches)
    assert summary["min_satisfaction_pct"] == 50.0
    assert compute_proportional_fair_utility(delivered, demand, eps=0.05) < 0.0


def test_milp_normal_bottleneck_shadow_price_drinking_and_legal_constraints() -> None:
    """Verify hand-solvable normal, capacity bottleneck (with dual shadow price), drinking priority & legal limits."""
    solver = HighsMilpSolver()

    # 1. Ample capacity (20 m3/s -> 12.096M m3/wk >> 1.275M m3 demand) -> 100% satisfied
    ample = _hand_3_village_instance(bottleneck_m3s=20.0)
    res_ample = solver.solve(ample)
    assert res_ample.safety_checks["approval_ready"] is True
    assert all(v.satisfaction_pct >= 99.9 for v in res_ample.village_summaries)
    assert res_ample.fairness_metrics["gini"] == 0.0

    # 2. Tight bottleneck: cap = 1.0 m3/s => 604,800 m3/wk < 1,275,000 m3/wk total demand!
    tight = _hand_3_village_instance(bottleneck_m3s=1.0, drinking_per_village_m3=50_000.0, irrigation_per_village_m3=350_000.0)
    res_tight = solver.solve(tight)
    assert res_tight.safety_checks["no_capacity_violation"] is True
    assert res_tight.safety_checks["no_negative_storage"] is True
    assert res_tight.safety_checks["drinking_tier_met"] is True
    # Every village's drinking demand (100k m3 over 2 weeks) must be 100% met before any irrigation!
    drinking_rows = [d for d in res_tight.period_deliveries if d["demand_class"] == "drinking"]
    assert all(abs(d["deficit_m3"]) < 1e-2 for d in drinking_rows)

    # Binding bottleneck edge must appear in constraint shadows with positive shadow price
    main_shadows = [
        s for s in res_tight.constraint_shadows if s["entity_code"] == "E-MAIN-BOTTLENECK" and s["is_binding"]
    ]
    assert len(main_shadows) >= 1
    assert any(s["shadow_price"] > 0.0 for s in main_shadows)

    # Check head-tail fairness beats naive upstream-biased baseline
    assert abs(res_tight.fairness_metrics["head_tail_gap"]) < abs(res_tight.proportional_baseline["head_tail_gap"])

    # 3. Legal environmental minimum flow constraint & tribunal max diversion cap
    constraints = [
        LegalConstraintInput(
            code="ENV-MIN-MAIN",
            title="Minimum ecological flow 0.4 m3/s",
            constraint_type="environmental_flow",
            applies_to_type="edge",
            applies_to_id="e_main",
            limit_value_si=0.4,
            original_unit="cumecs",
            period="continuous",
            source_document="Test",
        ),
        LegalConstraintInput(
            code="TRIB-MAX-RES",
            title="Tribunal weekly diversion limit 0.9 m3/s",
            constraint_type="tribunal_award",
            applies_to_type="reservoir",
            applies_to_id="res-1",
            limit_value_si=0.9,
            original_unit="cumecs",
            period="weekly",
            source_document="Test",
        ),
    ]
    legal_inst = _hand_3_village_instance(bottleneck_m3s=5.0, legal_constraints=constraints)
    res_legal = solver.solve(legal_inst)
    min_req_m3 = 0.4 * SECONDS_PER_WEEK
    max_div_m3 = 0.9 * SECONDS_PER_WEEK
    for ef in res_legal.edge_flows:
        if ef["edge_code"] == "E-MAIN-BOTTLENECK":
            assert ef["flow_m3"] >= min_req_m3 - 1.0
    for rt in res_legal.reservoir_trajectories:
        assert rt["release_m3"] <= max_div_m3 + 5.0


def test_fairness_modes_and_reproducibility() -> None:
    """Verify all fairness metrics, lexicographic mode, and identical-seed reproducibility."""
    solver = HighsMilpSolver()
    for metric in ("max_min", "head_tail_gap", "gini", "proportional_fair"):
        inst = _hand_3_village_instance(bottleneck_m3s=1.2, fairness_metric=metric)
        r1 = solver.solve(inst)
        r2 = solver.solve(inst)
        assert inst.snapshot_hash() == inst.snapshot_hash()
        assert abs(r1.objective_value - r2.objective_value) < 1e-6
        assert [v.allocated_m3 for v in r1.village_summaries] == [v.allocated_m3 for v in r2.village_summaries]

    lex = _hand_3_village_instance(bottleneck_m3s=1.2, objective_mode="lexicographic")
    r_lex = solver.solve(lex)
    assert r_lex.safety_checks["drinking_tier_met"] is True
    assert r_lex.safety_checks["approval_ready"] is True


@pytest.mark.asyncio
async def test_optimizer_full_api_lifecycle_rbac_and_demo_network_speed(
    test_app: tuple[Any, Any, AsyncSession],
    client: AsyncClient,
    test_settings: Settings,
) -> None:
    """End-to-end API test on full 48-village seeded Krishna network: timing, safety, approval & farmer view."""
    _, session_maker, db = test_app

    # Load full sample boundaries + 48-village demo network + demo demand into test DB
    data_dir = Path(test_settings.boundary_data_dir)
    await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=False)
    await seed_demo_network(db, region_lgd=510, seed=42, village_count=48)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)

    # Create users across roles
    await create_test_official(db, test_settings, email="wa_k@ap.gov.in", role_id="water_admin", district_scopes=[510])
    _, wa_totp = await create_test_official(
        db, test_settings, email="wa510@ap.gov.in", role_id="water_admin", district_scopes=[510]
    )
    _, an_totp = await create_test_official(
        db, test_settings, email="an510@ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    _, sa_totp = await create_test_official(db, test_settings, email="sa@ap.gov.in", role_id="super_admin")
    _, au_totp = await create_test_official(db, test_settings, email="au@ap.gov.in", role_id="auditor")

    # Pick a village actually inside the seeded network!
    v_node = (
        await db.execute(select(CanalNode.village_lgd_code).where(CanalNode.village_lgd_code.isnot(None)).limit(1))
    ).scalar_one()
    farmer = await create_test_farmer(db, test_settings, mobile="9876543211", village_lgd_code=v_node)

    an_hdr = await login_official(client, email="an510@ap.gov.in", totp_secret=an_totp)

    # 1. Pre-run validation check
    pre = await client.get("/api/v1/optimizer/precheck?district_lgd=510&season=kharif&year=2025")
    assert pre.status_code == 200, pre.text
    assert pre.json()["can_run"] is True
    assert pre.json()["villages_with_demand"] >= 40

    # 2. Launch classical MILP run as analyst (48 villages, 4 weeks)
    r_create = await client.post(
        "/api/v1/optimizer/runs",
        headers=an_hdr,
        json={
            "title": "Krishna Kharif Max-Min Equity Test",
            "scope_district_lgd": 510,
            "season": "kharif",
            "year": 2025,
            "horizon_weeks": 4,
            "solver_mode": "milp_highs",
            "uncertainty_mode": "single",
            "scenario": "normal",
            "fairness_metric": "max_min",
            "objective_mode": "weighted",
            "random_seed": 42,
        },
    )
    assert r_create.status_code == 202, r_create.text
    run1_id = r_create.json()["id"]

    # BackgroundTasks executed before HTTP response finished in ASGI test client; fetch completed run
    r_get = await client.get(f"/api/v1/optimizer/runs/{run1_id}")
    assert r_get.status_code == 200
    run1_data = r_get.json()
    assert run1_data["status"] == "completed_pending_approval"
    assert run1_data["execution_time_ms"] < 5000.0
    assert run1_data["safety_checks"]["approval_ready"] is True
    assert run1_data["safety_checks"]["no_negative_storage"] is True
    assert run1_data["safety_checks"]["no_capacity_violation"] is True
    assert run1_data["safety_checks"]["drinking_tier_met"] is True
    assert "Recommendations only" in run1_data["recommendation_notice"]

    # 3. Verify Sankey DAG + Results + Fairness + Constraints
    r_res = await client.get(f"/api/v1/optimizer/runs/{run1_id}/results")
    assert r_res.status_code == 200
    assert len(r_res.json()["villages"]) >= 40

    r_flows = await client.get(f"/api/v1/optimizer/runs/{run1_id}/flows?period_index=1")
    assert r_flows.status_code == 200
    assert len(r_flows.json()["sankey_nodes"]) > 0
    assert len(r_flows.json()["sankey_links"]) > 0

    r_fair = await client.get(f"/api/v1/optimizer/runs/{run1_id}/fairness")
    assert r_fair.status_code == 200
    assert "by_reach" in r_fair.json()

    r_cons = await client.get(f"/api/v1/optimizer/runs/{run1_id}/constraints-binding")
    assert r_cons.status_code == 200
    assert len(r_cons.json()["reservoir_trajectories"]) >= 4

    # 4. RBAC Enforcement: super_admin can launch optimizer & preview QUBO, while analyst/super_admin/auditor MUST get 403 on approve!
    sa_hdr = await login_official(client, email="sa@ap.gov.in", totp_secret=sa_totp)
    r_sa_qubo = await client.post(
        "/api/v1/optimizer/qubo/preview",
        headers=sa_hdr,
        json={"district_lgd": 510, "n_villages": 3, "n_levels": 2, "n_periods": 1},
    )
    assert r_sa_qubo.status_code == 200, r_sa_qubo.text
    r_sa_run = await client.post(
        "/api/v1/optimizer/runs",
        headers=sa_hdr,
        json={
            "title": "Super Admin Dispatched Optimizer Run",
            "scope_district_lgd": 510,
            "season": "kharif",
            "year": 2025,
            "horizon_weeks": 2,
            "solver_mode": "milp_highs",
            "uncertainty_mode": "single",
            "scenario": "normal",
            "fairness_metric": "max_min",
            "objective_mode": "weighted",
            "random_seed": 42,
        },
    )
    assert r_sa_run.status_code == 202, r_sa_run.text

    for email_i, totp_i in [("an510@ap.gov.in", an_totp), ("sa@ap.gov.in", sa_totp), ("au@ap.gov.in", au_totp)]:
        hdr_i = await login_official(client, email=email_i, totp_secret=totp_i)
        r_forbid = await client.post(
            f"/api/v1/optimizer/runs/{run1_id}/approve",
            headers=hdr_i,
            json={"comment": "Unauthorized approval attempt should be rejected"},
        )
        assert r_forbid.status_code == 403, f"Expected 403 for {email_i}, got {r_forbid.status_code}"

    # 5. Farmer sees pending notice BEFORE approval, 403 on admin endpoints!
    f_hdr = await login_farmer(client, mobile="9876543211")
    assert (await client.get(f"/api/v1/optimizer/runs/{run1_id}/flows")).status_code == 403
    my_pending = await client.get("/api/v1/optimizer/farmer/my-allocation")
    assert my_pending.status_code == 200
    assert my_pending.json()["has_approved_plan"] is False
    assert my_pending.json()["has_pending_plan"] is True

    # 6. water_admin approves Run 1 -> Farmer gets notification + simplified approved allocation
    wa_hdr = await login_official(client, email="wa510@ap.gov.in", totp_secret=wa_totp)
    r_app1 = await client.post(
        f"/api/v1/optimizer/runs/{run1_id}/approve",
        headers=wa_hdr,
        json={"comment": "Approved Kharif W01-W04 schedule after reviewing head-tail equity."},
    )
    assert r_app1.status_code == 200, r_app1.text
    assert r_app1.json()["status"] == "approved"

    # Re-login farmer & verify approved plan + notification
    await login_farmer(client, mobile="9876543211")
    my_app = await client.get("/api/v1/optimizer/farmer/my-allocation")
    assert my_app.status_code == 200
    assert my_app.json()["has_approved_plan"] is True
    assert my_app.json()["weekly_planned_m3"] > 0.0

    # Verify immutable AllocationApproval and Notification exist in DB
    async with session_maker() as check_db:
        approvals = (await check_db.execute(select(AllocationApproval).where(AllocationApproval.run_id == run1_id))).scalars().all()
        assert len(approvals) == 1
        notifs = (await check_db.execute(select(Notification).where(Notification.recipient_user_id == farmer.id))).scalars().all()
        assert len(notifs) >= 1

    # 7. Launch Run 2 -> compare against Run 1 -> approve Run 2 -> Run 1 becomes 'superseded'
    wa_hdr = await login_official(client, email="wa510@ap.gov.in", totp_secret=wa_totp)
    r_create2 = await client.post(
        "/api/v1/optimizer/runs",
        headers=wa_hdr,
        json={
            "title": "Krishna Kharif Robust Plan",
            "scope_district_lgd": 510,
            "season": "kharif",
            "year": 2025,
            "horizon_weeks": 4,
            "solver_mode": "milp_highs",
            "uncertainty_mode": "robust",
            "fairness_metric": "head_tail_gap",
            "random_seed": 42,
        },
    )
    assert r_create2.status_code == 202
    run2_id = r_create2.json()["id"]

    r_cmp = await client.get(f"/api/v1/optimizer/compare?run_ids={run1_id}&run_ids={run2_id}")
    assert r_cmp.status_code == 200
    assert len(r_cmp.json()["runs"]) == 2
    assert len(r_cmp.json()["deltas"]) == 2

    r_app2 = await client.post(
        f"/api/v1/optimizer/runs/{run2_id}/approve",
        headers=wa_hdr,
        json={"comment": "Superseding Run 1 with drought-robust plan."},
    )
    assert r_app2.status_code == 200
    assert (await client.get(f"/api/v1/optimizer/runs/{run1_id}")).json()["status"] == "superseded"
