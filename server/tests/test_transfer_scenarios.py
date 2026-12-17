"""Prompt 9 Godavari-Krishna Transfer Scenario Engine, Math, Constraints, Sensitivity, RBAC, Audit & PDF tests."""

from __future__ import annotations

import pytest
import re
import zlib
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.network import (
    CanalEdge,
    CanalNode,
    LegalConstraint,
    Reservoir,
    TransferLink,
)
from app.models.operations import AllocationRun, AuditLog
from app.models.regions import Basin, District, Mandal, Village
from app.network.demo_generator import seed_demo_network
from app.demand.demo_seed import seed_demo_demand
from app.network.units import cusecs_to_m3s, m3_to_tmc, mcm_to_m3, tmc_to_m3
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.types import (
    EdgeInput,
    LegalConstraintInput,
    OptimizationProblemInstance,
    OptimizerConfig,
    SECONDS_PER_WEEK,
    SourceInput,
    TransferLinkInput,
    VillageDemandInput,
)
from app.transfer.demo_seed import ensure_godavari_legal_constraints, seed_demo_transfer
from app.transfer.engine import evaluate_transfer_family_in_memory
from app.transfer.presets import resolve_preset_weights
from app.transfer.sensitivity import compute_transfer_sensitivity
from tests.conftest import (
    create_test_farmer,
    create_test_official,
    login_farmer,
    login_official,
)


def _tiny_two_basin_fixture(
    *,
    godavari_inflow_mcm_wk: float,
    krishna_inflow_mcm_wk: float,
    godavari_init_mcm: float = 160.0,
    krishna_init_mcm: float = 30.0,
    link_cap_m3s: float = 50.0,
    link_loss: float = 0.20,
    donor_protection_frac: float = 0.20,
    carry_over_frac: float = 0.15,
    include_constraints: bool = True,
    weights_preset: str = "balanced",
    horizon_weeks: int = 2,
    annual_tribunal_tmc: float = 80.0,
) -> OptimizationProblemInstance:
    """Hand-solvable 2-basin, 2-week fixture with known analytical optimum and protection bounds."""
    weights, _ = resolve_preset_weights(weights_preset)
    dead_g = 20.0
    live_g = 200.0
    dead_k = 10.0
    live_k = 100.0

    src_g = SourceInput(
        reservoir_id="RES-GDV-TINY",
        code="DEMO-RES-GDV-TINY",
        name_en="Tiny Godavari Reservoir",
        source_node_id="n-g-res",
        dead_storage_m3=mcm_to_m3(dead_g),
        live_storage_m3=mcm_to_m3(live_g),
        initial_storage_m3=mcm_to_m3(godavari_init_mcm),
        max_release_m3s=300.0,
        inflows_by_scenario={
            "dry": [mcm_to_m3(godavari_inflow_mcm_wk * 0.5)] * horizon_weeks,
            "normal": [mcm_to_m3(godavari_inflow_mcm_wk)] * horizon_weeks,
            "wet": [mcm_to_m3(godavari_inflow_mcm_wk * 1.4)] * horizon_weeks,
        },
        evap_m3_per_period=[0.0] * horizon_weeks,
        basin_code="godavari",
        carry_over_fraction=carry_over_frac,
        env_flow_m3s=cusecs_to_m3s(300.0),
    )
    src_k = SourceInput(
        reservoir_id="RES-KRS-TINY",
        code="DEMO-RES-KRS-TINY",
        name_en="Tiny Krishna Reservoir",
        source_node_id="n-k-res",
        dead_storage_m3=mcm_to_m3(dead_k),
        live_storage_m3=mcm_to_m3(live_k),
        initial_storage_m3=mcm_to_m3(krishna_init_mcm),
        max_release_m3s=300.0,
        inflows_by_scenario={
            "dry": [mcm_to_m3(krishna_inflow_mcm_wk)] * horizon_weeks,
            "normal": [mcm_to_m3(krishna_inflow_mcm_wk * 1.5)] * horizon_weeks,
            "wet": [mcm_to_m3(krishna_inflow_mcm_wk * 2.0)] * horizon_weeks,
        },
        evap_m3_per_period=[0.0] * horizon_weeks,
        basin_code="krishna",
        carry_over_fraction=carry_over_frac,
        env_flow_m3s=0.0,
    )

    edges = [
        EdgeInput("e-g-1", "E-G-1", "main_canal", "n-g-res", "n-g-v", "NGR", "NGV", 250.0, 0.0, 0.0),
        EdgeInput("e-k-1", "E-K-1", "main_canal", "n-k-res", "n-k-v", "NKR", "NKV", 250.0, 0.0, 0.0),
    ]
    g_dmap: dict[str, dict[tuple[int, str], float]] = {}
    k_dmap: dict[str, dict[tuple[int, str], float]] = {}
    for sc in ("dry", "normal", "wet"):
        gm: dict[tuple[int, str], float] = {}
        km: dict[tuple[int, str], float] = {}
        for t in range(1, horizon_weeks + 1):
            gm[(t, "drinking")] = mcm_to_m3(5.0)
            gm[(t, "environmental_flow")] = mcm_to_m3(10.0)
            gm[(t, "delta")] = mcm_to_m3(5.0)
            gm[(t, "irrigation")] = mcm_to_m3(10.0)
            km[(t, "drinking")] = mcm_to_m3(5.0)
            km[(t, "irrigation")] = mcm_to_m3(35.0)
        g_dmap[sc] = gm
        k_dmap[sc] = km
    v_g = VillageDemandInput(990101, "Godavari Delta Tiny", "n-g-v", "tail", g_dmap, basin_code="godavari", is_virtual_basin_unit=True)
    v_k = VillageDemandInput(589999, "Krishna Command Tiny", "n-k-v", "tail", k_dmap, basin_code="krishna", is_virtual_basin_unit=True)

    lk = TransferLinkInput(
        link_id="LNK-TINY-1",
        code="DEMO-TRANS-TINY",
        name_en="Tiny Godavari->Krishna Link",
        from_reservoir_id="RES-GDV-TINY",
        to_reservoir_id="RES-KRS-TINY",
        from_node_id="n-g-res",
        to_node_id="n-k-res",
        max_transfer_m3s=link_cap_m3s,
        loss_fraction=link_loss,
        donor_protection_fraction=donor_protection_frac,
        energy_cost_kwh_mcm=400.0,
    )

    constraints: list[LegalConstraintInput] = []
    if include_constraints:
        constraints = [
            LegalConstraintInput("TINY-TRIB", "Tiny Annual Award Cap", "tribunal_award", "transfer_link", "LNK-TINY-1", tmc_to_m3(annual_tribunal_tmc), "TMC", "annual", "Tiny Tribunal Order §2"),
            LegalConstraintInput("TINY-EFLOW-G", "Godavari Env Flow", "environmental_flow", "reservoir", "RES-GDV-TINY", cusecs_to_m3s(300.0), "cusecs", "continuous", "Estuary Flow Norm §4"),
            LegalConstraintInput("TINY-DRINK-K", "Krishna Drinking Reserve", "drinking_water_reserve", "reservoir", "RES-KRS-TINY", mcm_to_m3(8.0), "MCM", "seasonal_kharif", "Municipal Order §1"),
        ]

    return OptimizationProblemInstance(
        sources=[src_g, src_k],
        all_node_ids=["n-g-res", "n-g-v", "n-k-res", "n-k-v"],
        edges=edges,
        transfer_links=[lk],
        villages=[v_g, v_k],
        legal_constraints=constraints,
        config=OptimizerConfig(
            horizon_weeks=horizon_weeks,
            scenario="normal",
            fairness_metric="max_min",
            objective_mode="weighted",
            weights=weights,
            carry_over_fraction=carry_over_frac,
            enable_transfer_binary=True,
            enable_source_protection_gate=True,
            run_type="transfer_scenario",
            scenario_pairs=(("normal", "dry"),),
            random_seed=42,
        ),
        period_labels=[f"W{t:02d}" for t in range(1, horizon_weeks + 1)],
        is_demo=True,
    )


def test_tiny_fixture_known_optimum_and_zero_transfer_protection() -> None:
    """Verify positive optimal transfer case vs zero-transfer source-protection case & exact mass balance."""
    # Case 1: Godavari surplus (inflow 60 MCM/wk, init 160 MCM, essential+ag=30 MCM/wk)
    # Krishna severely dry (inflow 10 MCM/wk, init 30 MCM, demand=40 MCM/wk -> net short without transfer)
    inst_surplus = _tiny_two_basin_fixture(
        godavari_inflow_mcm_wk=60.0,
        krishna_inflow_mcm_wk=10.0,
        godavari_init_mcm=160.0,
        krishna_init_mcm=30.0,
    )
    fams = {r["family_type"]: r for r in evaluate_transfer_family_in_memory(inst_surplus, godavari_inflow="normal", krishna_inflow="dry")}

    no_tr = fams["no_transfer"]
    rec = fams["recommended"]
    assert no_tr["feasibility_status"] == "feasible"
    assert no_tr["total_transfer_mcm"] == 0.0
    assert rec["feasibility_status"] == "feasible"
    assert rec["total_transfer_mcm"] > 10.0
    # Godavari essential demand stays 100% protected, while Krishna deficit drops significantly
    assert rec["godavari_impact"]["essential_satisfaction_pct"] == pytest.approx(100.0, abs=0.1)
    assert rec["krishna_impact"]["deficit_mcm"] < no_tr["krishna_impact"]["deficit_mcm"]
    assert rec["value_of_transfer"]["krishna_deficit_delta_mcm"] < -5.0

    # Verify exact reservoir & link mass balance across both weeks on Recommended
    solved_rec = rec["solved"]
    for rt in solved_rec.reservoir_trajectories:
        calc_end = rt["start_storage_m3"] + rt["inflow_m3"] - rt["release_m3"] - rt["evap_m3"] + rt["net_transfer_m3"]
        assert rt["end_storage_m3"] == pytest.approx(calc_end, abs=250.0)  # < 0.00025 MCM tolerance
        assert rt["end_storage_m3"] >= rt["dead_storage_m3"] - 1.0

    # Verify delivered_to_krishna = (1 - 0.20) * transferred
    assert rec["total_loss_mcm"] == pytest.approx(rec["total_transfer_mcm"] * 0.20, abs=0.05)

    # Case 2: Zero optimal transfer when Godavari only meets its own essential demand & carry-over floor (55 MCM init, 25 MCM/wk inflow)
    inst_scarce = _tiny_two_basin_fixture(
        godavari_inflow_mcm_wk=25.0,
        krishna_inflow_mcm_wk=10.0,
        godavari_init_mcm=60.0,
        krishna_init_mcm=30.0,
        horizon_weeks=2,
    )
    fams_scarce = {
        r["family_type"]: r
        for r in evaluate_transfer_family_in_memory(
            inst_scarce,
            godavari_inflow="normal",
            krishna_inflow="dry",
            user_defined_profile_mcm=[25.0, 25.0],
        )
    }
    assert fams_scarce["no_transfer"]["feasibility_status"] == "feasible"
    assert fams_scarce["recommended"]["feasibility_status"] == "feasible"
    # Donor protection floor (20 + 0.20*200 = 60 MCM) + essential demand forbids any diversion:
    assert fams_scarce["recommended"]["total_transfer_mcm"] == pytest.approx(0.0, abs=1e-4)
    # Forcing manual diversion [25, 25] must fail feasibility and diagnose the blocking constraint cleanly:
    assert fams_scarce["user_defined"]["feasibility_status"] == "infeasible"
    assert len(fams_scarce["user_defined"]["explanations"]["what_would_need_to_change"]) >= 1


def test_missing_legal_constraints_blocks_feasible_status() -> None:
    """Missing tribunal / environmental / drinking constraint must flag 'constraint_not_defined' and block feasible."""
    inst_no_c = _tiny_two_basin_fixture(
        godavari_inflow_mcm_wk=60.0,
        krishna_inflow_mcm_wk=10.0,
        include_constraints=False,
    )
    fams = {r["family_type"]: r for r in evaluate_transfer_family_in_memory(inst_no_c)}
    for k in ("no_transfer", "conservative", "moderate", "recommended"):
        assert fams[k]["feasibility_status"] == "constraint_not_defined"
        assert fams[k]["legal_compliance"]["overall_status"] == "constraint_not_defined"
        assert fams[k]["legal_compliance"]["feasible_allowed"] is False
        assert len(fams[k]["legal_compliance"]["missing_constraints"]) == 3


def test_sensitivity_tipping_points_and_reproducibility() -> None:
    """Verify inflow sensitivity monotonic response + tipping point detection + deterministic snapshot hashes."""
    inst = _tiny_two_basin_fixture(
        godavari_inflow_mcm_wk=48.0,
        krishna_inflow_mcm_wk=10.0,
        godavari_init_mcm=85.0,
        krishna_init_mcm=25.0,
        horizon_weeks=2,
    )
    res1 = evaluate_transfer_family_in_memory(inst, godavari_inflow="normal", krishna_inflow="dry")
    res2 = evaluate_transfer_family_in_memory(inst, godavari_inflow="normal", krishna_inflow="dry")
    rec1 = next(r for r in res1 if r["family_type"] == "recommended")
    rec2 = next(r for r in res2 if r["family_type"] == "recommended")

    assert rec1["snapshot_hash"] == rec2["snapshot_hash"]
    assert rec1["total_transfer_mcm"] == rec2["total_transfer_mcm"]
    assert rec1["krishna_impact"] == rec2["krishna_impact"]

    sens = compute_transfer_sensitivity(
        rec1["instance"],
        baseline_transfer_mcm=rec1["total_transfer_mcm"],
        baseline_krishna_deficit_mcm=rec1["krishna_impact"]["deficit_mcm"],
    )
    inflow_pts = sens["godavari_inflow_curve"]
    transfers_by_delta = [pt["transfer_mcm"] for pt in inflow_pts]
    # Transfer should be monotonically non-increasing as Godavari inflow declines (-10%, -20%, -30%, -45%)
    for i in range(len(transfers_by_delta) - 1):
        assert transfers_by_delta[i] >= transfers_by_delta[i + 1] - 0.1
    assert len(sens["tipping_points"]) >= 1


@pytest.mark.asyncio
async def test_transfer_api_rbac_audit_brief_and_demo_loop(
    test_app: tuple[object, object, AsyncSession],
    client: AsyncClient,
    test_settings: Settings,
) -> None:
    """End-to-end API workflow: demo seeding, RBAC checks, 3x3 matrix run, audit trail & PDF Decision Brief."""
    _, _, db = test_app

    # Seed prompt 4/5/9 baseline on test DB
    await seed_demo_network(db, region_lgd=510, village_count=16, seed=42)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42)
    await ensure_godavari_legal_constraints(db)
    await db.commit()

    _, sec_analyst = await create_test_official(db, test_settings, email="an_tr@qwater-ap.org", role_id="analyst", district_scopes=[510])
    _, sec_wa = await create_test_official(db, test_settings, email="wa_tr@qwater-ap.org", role_id="water_admin", district_scopes=[510])
    _, sec_aud = await create_test_official(db, test_settings, email="aud_tr@qwater-ap.org", role_id="auditor", district_scopes=[510])
    _, sec_other = await create_test_official(db, test_settings, email="wa_other@qwater-ap.org", role_id="water_admin", district_scopes=[506])
    await create_test_farmer(db, test_settings, mobile="+919988776655", village_lgd_code=589725, verification_status="verified")

    # Seed demo transfer set cleanly
    demo_res = await seed_demo_transfer(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)
    assert demo_res.scenarios_count == 5

    # 1. Farmer is blocked with 403 Forbidden across transfer endpoints
    h_f = await login_farmer(client, mobile="+919988776655")
    r_f = await client.get("/api/v1/transfer/scenario-sets")
    assert r_f.status_code == 403

    # 2. Auditor is strictly read-only
    h_aud = await login_official(client, email="aud_tr@qwater-ap.org", totp_secret=sec_aud)
    r_aud_list = await client.get("/api/v1/transfer/scenario-sets")
    assert r_aud_list.status_code == 200
    sets_list = r_aud_list.json()
    assert len(sets_list) >= 1
    seeded_set = sets_list[0]
    seeded_fams = {s["family_type"]: s for s in seeded_set["scenarios"]}
    assert seeded_fams["no_transfer"]["feasibility_status"] == "feasible"
    assert seeded_fams["recommended"]["feasibility_status"] == "feasible"
    assert seeded_fams["user_defined"]["feasibility_status"] == "infeasible"

    r_aud_create = await client.post(
        "/api/v1/transfer/scenario-sets",
        headers=h_aud,
        json={"title": "Auditor Unauthorized Create", "scope_district_lgd": 510},
    )
    assert r_aud_create.status_code == 403

    # 3. Other district (506) water_admin is scope-blocked (403)
    h_other = await login_official(client, email="wa_other@qwater-ap.org", totp_secret=sec_other)
    assert (await client.get(f"/api/v1/transfer/scenario-sets/{seeded_set['id']}")).status_code == 403

    # 4. Analyst creates and runs a scenario set, checks impact/sensitivity/compliance, but cannot mark-recommended or brief
    h_an = await login_official(client, email="an_tr@qwater-ap.org", totp_secret=sec_analyst)
    r_create = await client.post(
        "/api/v1/transfer/scenario-sets",
        headers=h_an,
        json={
            "title": "Analyst Kharif Dual-Basin Matrix Test",
            "scope_district_lgd": 510,
            "season": "kharif",
            "year": 2025,
            "horizon_weeks": 6,
            "inflow_mode": "matrix_3x3",
            "godavari_inflow_scenario": "normal",
            "krishna_inflow_scenario": "dry",
            "objective_preset": "protect_source_basin",
            "user_defined_profile_mcm": [55.0] * 6,
            "random_seed": 77,
        },
    )
    assert r_create.status_code == 201, r_create.text
    set_id = r_create.json()["id"]

    r_run = await client.post(f"/api/v1/transfer/scenario-sets/{set_id}/run?sync=true", headers=h_an)
    assert r_run.status_code == 202, r_run.text
    run_body = r_run.json()
    assert run_body["status"] == "completed"
    assert run_body["scenarios_total"] == 5

    # Verify allocation_runs stored rows with run_type='transfer_scenario'
    alloc_runs = list((await db.execute(select(AllocationRun).where(AllocationRun.run_type == "transfer_scenario"))).scalars().all())
    assert len(alloc_runs) >= 5
    # Verify normal /api/v1/optimizer/runs excludes transfer policy scenarios by default
    r_opt_list = await client.get("/api/v1/optimizer/runs")
    assert r_opt_list.status_code == 200
    assert all(r["run_type"] == "basin_allocation" for r in r_opt_list.json() if "run_type" in r)

    rec_sc = next(s for s in run_body["scenarios"] if s["family_type"] == "recommended")
    r_imp = await client.get(f"/api/v1/transfer/scenarios/{rec_sc['id']}/impact?basin=godavari")
    assert r_imp.status_code == 200
    assert r_imp.json()["basin"] == "godavari"

    r_sens = await client.get(f"/api/v1/transfer/scenarios/{rec_sc['id']}/sensitivity")
    assert r_sens.status_code == 200
    assert len(r_sens.json()["godavari_inflow_curve"]) == 5

    r_leg = await client.get(f"/api/v1/transfer/scenarios/{rec_sc['id']}/legal-compliance")
    assert r_leg.status_code == 200
    assert r_leg.json()["legal_compliance"]["overall_status"] == "pass"

    # Analyst cannot mark recommended or generate official Decision Brief PDF
    assert (
        await client.post(
            f"/api/v1/transfer/scenarios/{rec_sc['id']}/mark-recommended",
            headers=h_an,
            json={"rationale": "Analyst trying to approve recommendation."},
        )
    ).status_code == 403
    assert (await client.post(f"/api/v1/transfer/scenario-sets/{set_id}/brief", headers=h_an)).status_code == 403

    # 5. Water Admin marks recommended (rationale required), presents to authority, and exports PDF brief
    h_wa = await login_official(client, email="wa_tr@qwater-ap.org", totp_secret=sec_wa)
    assert (
        await client.post(
            f"/api/v1/transfer/scenarios/{rec_sc['id']}/mark-recommended",
            headers=h_wa,
            json={"rationale": "abc"},  # too short (<5 chars)
        )
    ).status_code == 422

    r_mark = await client.post(
        f"/api/v1/transfer/scenarios/{rec_sc['id']}/mark-recommended",
        headers=h_wa,
        json={"rationale": "Maintains >=20% Godavari donor reserve while cutting Krishna drought deficit."},
    )
    assert r_mark.status_code == 200
    assert r_mark.json()["governance_status"] == "recommended_for_discussion"

    r_pres = await client.post(
        f"/api/v1/transfer/scenarios/{rec_sc['id']}/present-to-authority",
        headers=h_wa,
        json={"authority_name": "AP Water Resources Review Committee", "notes": "Tabled for Kharif seasonal review."},
    )
    assert r_pres.status_code == 200
    assert r_pres.json()["governance_status"] == "presented_to_authority"

    r_brief = await client.post(f"/api/v1/transfer/scenario-sets/{set_id}/brief", headers=h_wa)
    assert r_brief.status_code == 200
    assert r_brief.headers["content-type"].startswith("application/pdf")
    assert r_brief.content.startswith(b"%PDF-")
    # Decompress FlateDecode page streams to verify disclaimers & governance notices appear
    pdf_raw = b""
    for m in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", r_brief.content, re.DOTALL):
        try:
            pdf_raw += zlib.decompress(m.group(1))
        except Exception:
            pdf_raw += m.group(1)
    assert b"Scenario analysis only" in pdf_raw
    assert b"DEMO" in pdf_raw

    # 6. Audit logs verify actions recorded
    audit_actions = set(
        (await db.execute(select(AuditLog.action))).scalars().all()
    )
    assert "transfer.scenario_set_created" in audit_actions
    assert "transfer.scenario_set_run" in audit_actions
    assert "transfer.scenario_marked_recommended" in audit_actions
    assert "transfer.scenario_presented" in audit_actions
    assert "transfer.brief_generated" in audit_actions

    # 7. Missing-constraint API test: create scenario set with empty constraint selection -> blocked from 'feasible'
    r_miss = await client.post(
        "/api/v1/transfer/scenario-sets",
        headers=h_wa,
        json={
            "title": "Missing Constraints Blocking Test",
            "scope_district_lgd": 510,
            "horizon_weeks": 4,
            "legal_constraint_ids": [],
        },
    )
    assert r_miss.status_code == 201
    miss_id = r_miss.json()["id"]
    assert r_miss.json()["precheck"]["constraints_defined"] is False

    r_miss_run = await client.post(f"/api/v1/transfer/scenario-sets/{miss_id}/run?sync=true", headers=h_wa)
    assert r_miss_run.status_code == 202
    assert r_miss_run.json()["status"] == "completed_with_warnings"
    assert r_miss_run.json()["blocked_count"] == 5  # All 5 scenarios blocked with constraint_not_defined
    for sc in r_miss_run.json()["scenarios"]:
        assert sc["feasibility_status"] == "constraint_not_defined"
