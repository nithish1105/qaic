"""Deterministic demo optimization seeder (1 completed HiGHS MILP run + 1 QAOA simulator benchmark)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models.auth import User
from app.models.operations import AllocationRun
from app.models.optimizer import QuantumExperimentRun
from app.optimizer.benchmark import run_benchmark_suite
from app.optimizer.builder import build_problem_instance_from_db, persist_solved_allocation
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.qaoa_runner import run_qaoa_experiment
from app.optimizer.quantum_qubo import build_allocation_qubo, build_reduced_problem
from app.optimizer.types import OptimizerConfig, OptimizerWeights


@dataclass(frozen=True)
class DemoOptimizerSeedResult:
    milp_run_id: str
    milp_run_code: str
    milp_objective: float
    quantum_exp_id: str
    qaoa_gap_pct: float
    benchmark_suite_id: str
    is_demo: bool = True


async def seed_demo_optimizer(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    season: str = "kharif",
    year: int = 2025,
    seed: int = 42,
    settings: Settings | None = None,
) -> DemoOptimizerSeedResult:
    """Seed one completed MILP run and one reduced QAOA benchmark run on the demo network & demand."""
    cfg = settings or get_settings()

    # Find an existing official user to own created_by FK
    creator = (
        await db.execute(select(User).where(User.role_id.in_(["water_admin", "analyst", "super_admin"])))
    ).scalars().first()
    if creator is None:
        raise RuntimeError("No official user found in DB. Run seed-demo before seed-demo-optimizer.")

    opt_cfg = OptimizerConfig(
        horizon_weeks=4,
        scenario="normal",
        uncertainty_mode="single",
        fairness_metric="max_min",
        objective_mode="weighted",
        weights=OptimizerWeights(),
        random_seed=seed,
    )
    instance = await build_problem_instance_from_db(
        db,
        district_lgd=region_lgd,
        season=season,
        year=year,
        config=opt_cfg,
    )
    solved = HighsMilpSolver().solve(instance)

    now = datetime.now(timezone.utc)
    run_code = f"OPT-DEMO-{now.strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}"
    run = AllocationRun(
        run_code=run_code,
        title=f"Krishna Demo {season.title()} Classical MILP Recommendation",
        scope_district_lgd=region_lgd,
        season=season,
        solver_mode="milp_highs",
        uncertainty_mode="single",
        scenario="normal",
        fairness_metric="max_min",
        objective_mode="weighted",
        horizon_weeks=4,
        status=solved.status,
        weights_json=opt_cfg.weights.__dict__,
        config_json={"year": year, "carry_over_fraction": opt_cfg.carry_over_fraction},
        input_snapshot_hash=instance.snapshot_hash(),
        random_seed=seed,
        is_demo=True,
        created_by=creator.id,
        created_at=now,
    )
    db.add(run)
    await db.flush()
    await persist_solved_allocation(db, run=run, solved=solved, instance=instance)

    # Reduced 4-village QAOA simulator experiment benchmarked against MILP
    top_v = solved.village_summaries[:4]
    prob = build_reduced_problem(
        village_codes=[v.village_lgd_code for v in top_v],
        village_names=[v.village_name_en for v in top_v],
        reach_positions=[v.reach_position for v in top_v],
        demands_m3=[v.demand_m3 for v in top_v],
        n_levels=2,
        n_periods=1,
        supply_ratio=0.72,
    )
    qubo = build_allocation_qubo(prob)
    q_out = run_qaoa_experiment(
        qubo,
        p_depth=2,
        optimizer_name="COBYLA",
        max_iter=35,
        mode="statevector",
        shots=512,
        seed=seed,
        settings=cfg,
    )
    q_row = QuantumExperimentRun(
        allocation_run_id=run.id,
        title="Demo Reduced Krishna QAOA vs HiGHS MILP",
        n_villages=4,
        n_levels=2,
        n_periods=1,
        n_qubits=q_out.n_qubits,
        qubo_size=q_out.qubo_size,
        qubo_density=q_out.qubo_density,
        p_depth=q_out.p_depth,
        optimizer_name=q_out.optimizer_name,
        shots=q_out.shots,
        seed=seed,
        noise_enabled=False,
        qubo_matrix_json=qubo.q_matrix.round(4).tolist(),
        convergence_history_json=q_out.convergence_history,
        bitstring_histogram_json=q_out.bitstring_histogram,
        raw_feasibility_rate=q_out.raw_feasibility_rate,
        repaired_feasibility_rate=q_out.repaired_feasibility_rate,
        milp_objective=q_out.milp_objective,
        qaoa_best_objective=q_out.qaoa_best_objective,
        optimality_gap_pct=q_out.optimality_gap_pct,
        sa_objective=q_out.sa_objective,
        greedy_objective=q_out.greedy_objective,
        brute_force_objective=q_out.brute_force_objective,
        summary_json={
            "honest_conclusion": q_out.honest_conclusion,
            "circuit_depth": q_out.circuit_depth,
            "qaoa_runtime_ms": q_out.qaoa_runtime_ms,
            "milp_runtime_ms": q_out.milp_runtime_ms,
        },
        is_demo=True,
    )
    db.add(q_row)
    await db.flush()

    bench = await run_benchmark_suite(
        db,
        sizes=[(3, 2, 1), (4, 2, 1)],
        seeds=[seed],
        p_depth=1,
        settings=cfg,
    )
    await db.commit()

    return DemoOptimizerSeedResult(
        milp_run_id=run.id,
        milp_run_code=run.run_code,
        milp_objective=round(solved.objective_value, 6),
        quantum_exp_id=q_row.id,
        qaoa_gap_pct=q_out.optimality_gap_pct,
        benchmark_suite_id=bench.suite_id,
    )
