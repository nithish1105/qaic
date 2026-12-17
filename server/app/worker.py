"""Arq async worker definitions for background allocation optimization and demand recomputation."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.base import get_session_factory
from app.demand.engine import recompute_season_demand
from app.demand.fao56 import EffectiveRainMethod
from app.ml.stress import recompute_village_stress_indices
from app.models.demand import DemandJob
from app.models.operations import AllocationRun
from app.models.optimizer import QuantumExperimentRun
from app.models.transfer import TransferScenarioSet
from app.optimizer.builder import build_problem_instance_from_db, persist_solved_allocation
from app.transfer.engine import run_transfer_scenario_set
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.qaoa_runner import run_qaoa_experiment
from app.optimizer.quantum_qubo import build_allocation_qubo, build_reduced_problem
from app.optimizer.types import FairnessMetric, ObjectiveMode, OptimizerConfig, OptimizerWeights, UncertaintyMode

logger = logging.getLogger("qwater.worker")


async def run_allocation_job(ctx: dict[str, Any], run_id: str) -> dict[str, str]:
    """Backwards-compatible Prompt 3/6 allocation entrypoint delegating to run_optimizer_job."""
    return await run_optimizer_job(ctx, run_id)


async def run_optimizer_job(
    ctx: dict[str, Any],
    run_id: str,
    *,
    settings: Settings | None = None,
) -> dict[str, str]:
    """Execute HiGHS MILP/LP and optional QAOA reduced experiment for an AllocationRun."""
    cfg = settings or get_settings()
    factory = get_session_factory(cfg)

    async with factory() as db:
        run = await db.get(AllocationRun, run_id)
        if run is None:
            return {"run_id": run_id, "status": "missing"}
        if run.status == "cancelled":
            return {"run_id": run_id, "status": "cancelled"}

        run.status = "running"
        run.progress_pct = 15
        await db.commit()

        try:
            raw_w = run.weights_json or {}
            weights = OptimizerWeights(
                deficit=float(raw_w.get("deficit", 1.0)),
                fairness=float(raw_w.get("fairness", 0.35)),
                loss=float(raw_w.get("loss", 0.08)),
                storage=float(raw_w.get("storage", 0.05)),
                transfer=float(raw_w.get("transfer", 0.04)),
            )
            r_cfg = run.config_json or {}
            fairness_val: FairnessMetric = run.fairness_metric  # type: ignore[assignment]
            obj_val: ObjectiveMode = run.objective_mode  # type: ignore[assignment]
            unc_val: UncertaintyMode = run.uncertainty_mode  # type: ignore[assignment]

            opt_config = OptimizerConfig(
                horizon_weeks=run.horizon_weeks,
                scenario=run.scenario,
                uncertainty_mode=unc_val,
                fairness_metric=fairness_val,
                objective_mode=obj_val,
                weights=weights,
                carry_over_fraction=float(r_cfg.get("carry_over_fraction", 0.15)),
                enable_warabandi_rotation=bool(r_cfg.get("enable_warabandi_rotation", False)),
                enable_transfer_binary=bool(r_cfg.get("enable_transfer_binary", False)),
                enforce_hard_drinking=bool(r_cfg.get("enforce_hard_drinking", False)),
                random_seed=run.random_seed,
            )

            instance = await build_problem_instance_from_db(
                db,
                district_lgd=run.scope_district_lgd,
                season=run.season,
                year=int(r_cfg.get("year", 2025)),
                config=opt_config,
            )
            run.input_snapshot_hash = instance.snapshot_hash()
            run.is_demo = instance.is_demo
            run.progress_pct = 45
            await db.commit()

            # Check cancellation checkpoint before solve
            await db.refresh(run)
            if run.status == "cancelled":
                return {"run_id": run_id, "status": "cancelled"}

            import time as _time

            t_opt_0 = _time.perf_counter()
            solved = HighsMilpSolver().solve(instance)
            if run.status == "cancelled":
                return {"run_id": run_id, "status": "cancelled"}

            await persist_solved_allocation(db, run=run, solved=solved, instance=instance)

            # Optional reduced QAOA simulator companion when solver_mode == "qaoa_sim"
            if run.solver_mode == "qaoa_sim" and solved.village_summaries:
                q_params = r_cfg.get("reduced_instance") or {}
                n_v = min(len(solved.village_summaries), int(q_params.get("n_villages", 4)))
                n_l = int(q_params.get("n_levels", 2))
                n_t = int(q_params.get("n_periods", 1))
                top_v = solved.village_summaries[:n_v]
                prob = build_reduced_problem(
                    village_codes=[v.village_lgd_code for v in top_v],
                    village_names=[v.village_name_en for v in top_v],
                    reach_positions=[v.reach_position for v in top_v],
                    demands_m3=[v.demand_m3 for v in top_v],
                    n_levels=n_l,
                    n_periods=n_t,
                    supply_ratio=0.72,
                )
                qubo = build_allocation_qubo(prob)
                q_out = run_qaoa_experiment(
                    qubo,
                    p_depth=int(q_params.get("p_depth", 2)),
                    optimizer_name=str(q_params.get("optimizer_name", "COBYLA")),
                    max_iter=int(q_params.get("max_iter", 35)),
                    n_restarts=int(q_params.get("n_restarts", 1)),
                    mode=str(q_params.get("mode", "statevector")),
                    shots=int(q_params.get("shots", 512)),
                    noise_enabled=bool(q_params.get("noise_enabled", False)),
                    seed=run.random_seed,
                    settings=cfg,
                )
                db.add(
                    QuantumExperimentRun(
                        allocation_run_id=run.id,
                        title=f"QAOA Companion ({run.run_code})",
                        n_villages=n_v,
                        n_levels=n_l,
                        n_periods=n_t,
                        n_qubits=q_out.n_qubits,
                        qubo_size=q_out.qubo_size,
                        qubo_density=q_out.qubo_density,
                        p_depth=q_out.p_depth,
                        optimizer_name=q_out.optimizer_name,
                        shots=q_out.shots,
                        seed=run.random_seed,
                        noise_enabled=q_out.noise_enabled,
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
                        is_demo=instance.is_demo,
                    )
                )

            await db.commit()
            try:
                from app.core.observability import METRICS

                METRICS.observe_optimizer(status=run.status, duration_sec=_time.perf_counter() - t_opt_0)
            except Exception:
                pass
            logger.info("Completed optimization run", extra={"extra_fields": {"run_id": run_id, "status": run.status}})
            return {"run_id": run_id, "status": run.status}
        except Exception as exc:
            await db.rollback()
            err_run = await db.get(AllocationRun, run_id)
            if err_run is not None and err_run.status != "cancelled":
                err_run.status = "failed"
                err_run.error_message = str(exc)
                err_run.completed_at = datetime.now(timezone.utc)
                await db.commit()
            logger.exception("Optimizer run failed", extra={"extra_fields": {"run_id": run_id}})
            return {"run_id": run_id, "status": "failed"}


async def run_demand_recompute_job(
    ctx: dict[str, Any],
    job_id: str,
    *,
    season: str = "kharif",
    year: int = 2025,
    district_lgd_code: int | None = None,
    eff_rain_method: EffectiveRainMethod = "usda_scs",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute FAO-56 physics demand + composite stress recomputation and update DemandJob status."""
    cfg = settings or get_settings()
    factory = get_session_factory(cfg)
    async with factory() as db:
        job = (await db.execute(select(DemandJob).where(DemandJob.id == job_id))).scalar_one_or_none()
        if job is not None:
            job.status = "running"
            job.progress_pct = 20
            await db.commit()

        try:
            summary = await recompute_season_demand(
                db,
                season=season,
                year=year,
                district_lgd_code=district_lgd_code,
                eff_rain_method=eff_rain_method,
            )
            stress_count = await recompute_village_stress_indices(
                db,
                season=season,
                year=year,
                district_lgd_code=district_lgd_code,
            )
            if job is not None:
                job.status = "completed"
                job.progress_pct = 100
                job.result_summary_json = {
                    "season": summary.season,
                    "year": summary.year,
                    "villages_processed": summary.villages_processed,
                    "periods_written": summary.periods_written,
                    "stress_indices_written": stress_count,
                    "eff_rain_method": eff_rain_method,
                }
                job.completed_at = datetime.now(timezone.utc)
            await db.commit()
            try:
                from app.services.read_cache import invalidate_cache_prefix
                from app.services.redis_client import get_redis

                await invalidate_cache_prefix(await get_redis(cfg), "demand:")
            except Exception:
                pass
            return {"job_id": job_id, "status": "completed", "villages": summary.villages_processed}
        except Exception as exc:
            await db.rollback()
            if job is not None:
                job_err = (await db.execute(select(DemandJob).where(DemandJob.id == job_id))).scalar_one_or_none()
                if job_err is not None:
                    job_err.status = "failed"
                    job_err.error_message = str(exc)
                    job_err.completed_at = datetime.now(timezone.utc)
                    await db.commit()
            logger.exception("Demand recompute job failed", extra={"extra_fields": {"job_id": job_id}})
            return {"job_id": job_id, "status": "failed", "error": str(exc)}


async def run_transfer_job(
    ctx: dict[str, Any],
    scenario_set_id: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute inter-basin transfer scenario family sweep for a TransferScenarioSet."""
    cfg = settings or get_settings()
    factory = get_session_factory(cfg)
    async with factory() as db:
        try:
            sset = await run_transfer_scenario_set(db, scenario_set_id=scenario_set_id)
            await db.commit()
            return {"scenario_set_id": scenario_set_id, "status": sset.status}
        except Exception as exc:
            await db.rollback()
            err_set = await db.get(TransferScenarioSet, scenario_set_id)
            if err_set is not None:
                err_set.status = "failed"
                err_set.completed_at = datetime.now(timezone.utc)
                await db.commit()
            logger.exception("Transfer scenario run failed", extra={"extra_fields": {"scenario_set_id": scenario_set_id}})
            return {"scenario_set_id": scenario_set_id, "status": "failed", "error": str(exc)}


async def run_retention_cleanup_job(
    ctx: dict[str, Any],
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Scheduled worker job purging expired OTP challenges, sessions, and temporary voice audio."""
    from app.services.retention import run_data_retention_cleanup

    cfg = settings or get_settings()
    factory = get_session_factory(cfg)
    async with factory() as db:
        rep = await run_data_retention_cleanup(db, settings=cfg)
        await db.commit()
    return {
        "otp_purged": rep.otp_purged,
        "sessions_purged": rep.sessions_purged,
        "temp_audio_purged": rep.temp_audio_purged,
        "ran_at": rep.ran_at,
    }


class WorkerSettings:
    functions = [
        run_allocation_job,
        run_optimizer_job,
        run_demand_recompute_job,
        run_transfer_job,
        run_retention_cleanup_job,
    ]

    @staticmethod
    def redis_settings() -> RedisSettings:
        settings = get_settings()
        if settings.redis_url:
            return RedisSettings.from_dsn(settings.redis_url)
        return RedisSettings()
