"""Unit & integration tests for self-written QUBO builder, brute-force MILP equivalence, QAOA simulator & benchmarks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.demand.demo_seed import seed_demo_demand
from app.network.demo_generator import seed_demo_network
from app.optimizer.qaoa_runner import QuantumHardwareProvider, run_qaoa_experiment
from app.optimizer.quantum_qubo import (
    build_allocation_qubo,
    build_reduced_problem,
    decode_and_repair_bitstring,
    evaluate_qubo_energy,
    solve_discrete_milp_exact,
    solve_qubo_brute_force,
)
from app.services.boundaries import load_boundaries_from_dir
from tests.conftest import create_test_official, login_official


def test_qubo_ground_state_matches_exact_discrete_milp() -> None:
    """Self-written QUBO brute-force minimum must match exact global discrete MILP solution."""
    prob = build_reduced_problem(
        village_codes=[589701, 589702, 589703],
        village_names=["V-Head", "V-Mid", "V-Tail"],
        reach_positions=["head", "middle", "tail"],
        demands_m3=[120_000.0, 140_000.0, 160_000.0],
        supply_ratio=0.72,
        n_levels=2,
        n_periods=1,
    )
    qubo = build_allocation_qubo(prob, fairness_weight=0.45, loss_weight=0.08)
    assert qubo.total_qubits <= 16  # fast exact 2^N verification

    milp_obj, _ = solve_discrete_milp_exact(qubo, fairness_weight=0.45, loss_weight=0.08)
    bf = solve_qubo_brute_force(qubo)
    assert bf is not None
    best_msb, best_energy = bf

    decoded = decode_and_repair_bitstring(qubo, best_msb, fairness_weight=0.45, loss_weight=0.08)
    assert decoded.raw_feasible is True
    assert decoded.repaired_feasible is True
    assert abs(decoded.objective_value - milp_obj) < 1e-5
    assert abs(best_energy - milp_obj) < 1e-3  # penalty terms must equal zero at ground state


def test_quantum_feasibility_repair_fixes_onehot_and_supply_violations() -> None:
    """Verify invalid raw bitstrings (00, 11, supply over-allocation) are repaired cleanly."""
    prob = build_reduced_problem(
        village_codes=[589701, 589702, 589703, 589704],
        village_names=["V1", "V2", "V3", "V4"],
        reach_positions=["head", "middle", "middle", "tail"],
        demands_m3=[120_000.0, 120_000.0, 120_000.0, 120_000.0],
        supply_ratio=0.70,
        n_levels=2,
        n_periods=1,
    )
    qubo = build_allocation_qubo(prob)

    # All 1s bitstring violates BOTH one-hot (1,1 per village) AND supply!
    all_ones = "1" * qubo.total_qubits
    out_all_1 = decode_and_repair_bitstring(qubo, all_ones)
    assert out_all_1.raw_feasible is False
    assert len(out_all_1.raw_violation_reasons) >= 4
    assert out_all_1.repaired_feasible is True
    assert out_all_1.repaired_bitstring != all_ones

    # All 0s bitstring violates one-hot (0 active bits per village)
    all_zeros = "0" * qubo.total_qubits
    out_all_0 = decode_and_repair_bitstring(qubo, all_zeros)
    assert out_all_0.raw_feasible is False
    assert out_all_0.repaired_feasible is True

    # Ensure energy function evaluates array consistency cleanly
    e0 = evaluate_qubo_energy(qubo, np.zeros(qubo.total_qubits, dtype=int))
    assert e0 == pytest.approx(qubo.offset, rel=1e-4)


def test_qaoa_statevector_and_noisy_shots_deterministic_and_honest(test_settings: Settings) -> None:
    """Verify fixed-seed determinism for Qiskit QAOA statevector + noisy Aer sampler + disabled hardware stub."""
    avail, msg = QuantumHardwareProvider.check_available(test_settings)
    assert avail is False
    assert "disabled" in msg.lower()

    prob = build_reduced_problem(
        village_codes=[589701, 589702, 589703],
        village_names=["V1", "V2", "V3"],
        reach_positions=["head", "middle", "tail"],
        demands_m3=[100_000.0, 120_000.0, 140_000.0],
        n_levels=2,
        n_periods=1,
        supply_ratio=0.72,
    )
    qubo = build_allocation_qubo(prob)

    q1 = run_qaoa_experiment(
        qubo, p_depth=1, optimizer_name="COBYLA", max_iter=20, mode="statevector", seed=42, settings=test_settings
    )
    q2 = run_qaoa_experiment(
        qubo, p_depth=1, optimizer_name="COBYLA", max_iter=20, mode="statevector", seed=42, settings=test_settings
    )
    assert q1.qaoa_best_objective == q2.qaoa_best_objective
    assert q1.bitstring_histogram == q2.bitstring_histogram
    assert q1.repaired_feasibility_rate == 1.0
    assert q1.optimality_gap_pct >= -1e-4
    assert "simulator" in q1.honest_conclusion.lower()
    assert "no quantum" in q1.honest_conclusion.lower()
    assert q1.single_qubit_gates > 0
    assert q1.two_qubit_gates > 0
    assert q1.total_gates == q1.single_qubit_gates + q1.two_qubit_gates
    assert q1.routed_coupling_depth >= 1
    assert q1.routed_two_qubit_gates >= q1.two_qubit_gates
    assert "cx" in q1.gate_counts

    q_cmp = run_qaoa_experiment(
        qubo,
        p_depth=1,
        optimizer_name="COBYLA",
        max_iter=15,
        mode="statevector",
        shots=256,
        noise_enabled=False,
        compare_noisy=True,
        seed=42,
        settings=test_settings,
    )
    assert q_cmp.ideal_vs_noisy is not None
    assert q_cmp.ideal_vs_noisy["noisy_mode"] == "aer_depolarizing"
    assert "mean_energy_shift" in q_cmp.ideal_vs_noisy
    assert q_cmp.ideal_vs_noisy["noisy_repaired_feasibility_rate"] == 1.0

    q_shots = run_qaoa_experiment(
        qubo,
        p_depth=1,
        optimizer_name="COBYLA",
        max_iter=15,
        mode="shots",
        shots=256,
        noise_enabled=True,
        seed=42,
        settings=test_settings,
    )
    assert q_shots.shots == 256
    assert q_shots.noise_enabled is True
    assert q_shots.repaired_feasibility_rate == 1.0


@pytest.mark.asyncio
async def test_quantum_api_qubit_guard_benchmarks_and_csv_export(
    test_app: tuple[Any, Any, AsyncSession],
    client: AsyncClient,
    test_settings: Settings,
) -> None:
    """Integration tests for /qubo/preview, /qubo/run, qubit limit guard, and /benchmarks CSV export."""
    _, _, db = test_app
    data_dir = Path(test_settings.boundary_data_dir)
    await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=False)
    await seed_demo_network(db, region_lgd=510, seed=42, village_count=48)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)
    _, an_totp = await create_test_official(
        db, test_settings, email="q_an@ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    hdr = await login_official(client, email="q_an@ap.gov.in", totp_secret=an_totp)

    # 0. Hardware status & fail-fast QPU guard when disabled
    hw_st = await client.get("/api/v1/optimizer/qubo/hardware-status", headers=hdr)
    assert hw_st.status_code == 200
    assert hw_st.json()["enabled"] is False
    hw_blocked = await client.post(
        "/api/v1/optimizer/qubo/run",
        headers=hdr,
        json={"district_lgd": 510, "n_villages": 3, "n_levels": 2, "n_periods": 1, "mode": "ibm_qpu"},
    )
    assert hw_blocked.status_code == 400
    assert "disabled" in hw_blocked.json()["detail"].lower()

    # 1. QUBO Preview endpoint (with custom parameters + circuit gate estimation)
    prev = await client.post(
        "/api/v1/optimizer/qubo/preview",
        headers=hdr,
        json={
            "district_lgd": 510,
            "n_villages": 4,
            "n_levels": 2,
            "n_periods": 1,
            "p_depth": 2,
            "supply_ratio": 0.68,
            "fairness_weight": 0.65,
        },
    )
    assert prev.status_code == 200, prev.text
    pj = prev.json()
    assert pj["within_simulator_limit"] is True
    assert pj["hardware_provider_enabled"] is False
    assert len(pj["qubo_matrix"]) == pj["total_qubits"]
    assert pj["estimated_single_qubit_gates"] > 0
    assert pj["estimated_two_qubit_gates"] > 0
    assert pj["estimated_routed_coupling_depth"] >= pj["estimated_circuit_depth"]

    # 2. Enforce max_qaoa_qubits limit (400 Bad Request) on oversized QAOA job
    over_run = await client.post(
        "/api/v1/optimizer/qubo/run",
        headers=hdr,
        json={"district_lgd": 510, "n_villages": 10, "n_levels": 3, "n_periods": 2},
    )
    assert over_run.status_code == 400
    assert "qubits" in over_run.json()["detail"].lower()

    # 3. Valid reduced QAOA simulator run with custom weights & Ideal vs Noisy comparison
    q_run = await client.post(
        "/api/v1/optimizer/qubo/run",
        headers=hdr,
        json={
            "title": "Reduced Krishna 3-Village QAOA Check",
            "district_lgd": 510,
            "n_villages": 3,
            "n_levels": 2,
            "n_periods": 1,
            "p_depth": 1,
            "max_iter": 20,
            "supply_ratio": 0.68,
            "fairness_weight": 0.65,
            "compare_noisy": True,
            "seed": 42,
        },
    )
    assert q_run.status_code == 200, q_run.text
    qj = q_run.json()
    assert qj["repaired_feasibility_rate"] == 1.0
    assert qj["brute_force_objective"] == pytest.approx(qj["milp_objective"], rel=1e-4)
    assert qj["single_qubit_gates"] > 0
    assert qj["two_qubit_gates"] > 0
    assert qj["routed_coupling_depth"] >= 1
    assert qj["ideal_vs_noisy"] is not None
    assert qj["summary"]["supply_ratio"] == pytest.approx(0.68, rel=1e-6)
    assert qj["summary"]["fairness_weight"] == pytest.approx(0.65, rel=1e-6)

    # 4. Benchmark suite & CSV download
    b_res = await client.post(
        "/api/v1/optimizer/benchmarks",
        headers=hdr,
        json={"sizes": [[3, 2, 1]], "seeds": [42], "p_depth": 1},
    )
    assert b_res.status_code == 200, b_res.text
    bj = b_res.json()
    assert len(bj["rows"]) >= 4  # MILP_HiGHS, BruteForce_QUBO, Greedy, SA, QAOA_p1_COBYLA

    csv_res = await client.get(f"/api/v1/optimizer/benchmarks?format=csv&suite_id={bj['suite_id']}")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_body = csv_res.text
    assert "MILP_HiGHS" in csv_body
    assert "QAOA_Sim_p1" in csv_body


def test_ibm_qpu_mode_blocked_when_disabled_and_works_with_mocked_runtime(
    monkeypatch: pytest.MonkeyPatch,
    test_settings: Settings,
) -> None:
    """Verify QPU mode enforces disabled guard by default and runs SamplerV2 cleanly when mocked."""
    prob = build_reduced_problem(
        village_codes=[589701, 589702, 589703],
        village_names=["V1", "V2", "V3"],
        reach_positions=["head", "middle", "tail"],
        demands_m3=[100_000.0, 120_000.0, 140_000.0],
        n_levels=2,
        n_periods=1,
        supply_ratio=0.72,
    )
    qubo = build_allocation_qubo(prob)

    with pytest.raises(ValueError, match="disabled"):
        run_qaoa_experiment(qubo, p_depth=1, mode="ibm_qpu", settings=test_settings)

    hw_cfg = test_settings.model_copy(
        update={
            "app_env": "development",
            "enable_quantum_hardware_provider": True,
            "quantum_hardware_token": "dummy-test-token",
            "quantum_hardware_backend": "ibm_mock_kingston",
        }
    )

    from qiskit.primitives import StatevectorSampler
    from qiskit.providers import JobStatus
    from qiskit_aer import AerSimulator

    mock_backend = AerSimulator()
    class _MockJob:
        def __init__(self, res: Any) -> None:
            self._res = res

        def job_id(self) -> str:
            return "mock_ibm_job_001"

        def status(self) -> Any:
            return JobStatus.DONE

        def error_message(self) -> str | None:
            return None

        def result(self, timeout: float | None = None) -> Any:
            return self._res

    class _MockSamplerV2:
        def __init__(self, mode: Any = None, **kwargs: Any) -> None:
            self._inner = StatevectorSampler(seed=42)

        def run(self, pubs: Any, *, shots: int | None = None) -> _MockJob:
            return _MockJob(self._inner.run(pubs, shots=shots).result())

    monkeypatch.setattr(mock_backend, "name", "ibm_mock_kingston")
    monkeypatch.setattr(
        QuantumHardwareProvider,
        "get_service_and_backend",
        staticmethod(lambda settings=None: (None, mock_backend)),
    )
    import qiskit_ibm_runtime
    monkeypatch.setattr(qiskit_ibm_runtime, "SamplerV2", _MockSamplerV2)

    out = run_qaoa_experiment(
        qubo,
        p_depth=1,
        optimizer_name="COBYLA",
        max_iter=15,
        mode="ibm_qpu",
        shots=128,
        compare_noisy=True,
        seed=42,
        settings=hw_cfg,
    )
    assert out.execution_backend == "ibm_qpu:ibm_mock_kingston"
    assert out.hardware_job_id == "mock_ibm_job_001"
    assert out.hardware_job_status == "DONE"
    assert out.repaired_feasibility_rate == 1.0
    assert out.ideal_vs_noisy is not None
    assert out.ideal_vs_noisy["noisy_mode"] == "ibm_qpu:ibm_mock_kingston"
    assert "ibm_mock_kingston" in out.honest_conclusion


@pytest.mark.asyncio
async def test_async_qpu_submit_and_refresh_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
    test_app: tuple[Any, Any, AsyncSession],
    client: AsyncClient,
    test_settings: Settings,
) -> None:
    """Verify queued QPU submission returns immediately and decodes counts later via /refresh-qpu."""
    app, _, db = test_app
    data_dir = Path(test_settings.boundary_data_dir)
    await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=False)
    await seed_demo_network(db, region_lgd=510, seed=42, village_count=48)
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)
    _, an_totp = await create_test_official(
        db, test_settings, email="qpu_an@ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    hdr = await login_official(client, email="qpu_an@ap.gov.in", totp_secret=an_totp)

    hw_cfg = test_settings.model_copy(
        update={
            "app_env": "development",
            "enable_quantum_hardware_provider": True,
            "quantum_hardware_token": "dummy-test-token",
            "quantum_hardware_backend": "ibm_mock_kingston",
        }
    )
    app.dependency_overrides[get_settings] = lambda: hw_cfg

    from qiskit.primitives import StatevectorSampler
    from qiskit.providers import JobStatus
    from qiskit_aer import AerSimulator

    mock_backend = AerSimulator()
    monkeypatch.setattr(mock_backend, "name", "ibm_mock_kingston")
    state: dict[str, Any] = {"status": JobStatus.QUEUED, "result": None}

    class _QueuedMockJob:
        def job_id(self) -> str:
            return "mock_queued_001"

        def status(self) -> Any:
            return state["status"]

        def error_message(self) -> str | None:
            return None

        def result(self, timeout: float | None = None) -> Any:
            return state["result"]

    class _MockService:
        def job(self, jid: str) -> _QueuedMockJob:
            assert jid == "mock_queued_001"
            return _QueuedMockJob()

    class _QueuedSamplerV2:
        def __init__(self, mode: Any = None, **kwargs: Any) -> None:
            self._inner = StatevectorSampler(seed=42)

        def run(self, pubs: Any, *, shots: int | None = None) -> _QueuedMockJob:
            state["result"] = self._inner.run(pubs, shots=shots).result()
            return _QueuedMockJob()

    monkeypatch.setattr(
        QuantumHardwareProvider,
        "get_service_and_backend",
        staticmethod(lambda settings=None: (_MockService(), mock_backend)),
    )
    import qiskit_ibm_runtime
    monkeypatch.setattr(qiskit_ibm_runtime, "SamplerV2", _QueuedSamplerV2)

    try:
        # 1. Non-blocking submit returns immediately with QUEUED status
        sub = await client.post(
            "/api/v1/optimizer/qubo/run",
            headers=hdr,
            json={
                "district_lgd": 510,
                "n_villages": 3,
                "n_levels": 2,
                "n_periods": 1,
                "p_depth": 1,
                "max_iter": 15,
                "mode": "ibm_qpu",
                "compare_noisy": True,
                "seed": 42,
            },
        )
        assert sub.status_code == 200, sub.text
        sj = sub.json()
        assert sj["hardware_job_id"] == "mock_queued_001"
        assert sj["hardware_job_status"] == "QUEUED"
        assert sj["execution_backend"] == "ibm_qpu:ibm_mock_kingston"
        assert sj["bitstring_histogram"] == []

        # 2. Refresh while still QUEUED returns QUEUED cleanly
        r1 = await client.post(f"/api/v1/optimizer/qubo/experiments/{sj['id']}/refresh-qpu", headers=hdr)
        assert r1.status_code == 200
        assert r1.json()["hardware_job_status"] == "QUEUED"

        # 3. Once IBM finishes (DONE), refresh decodes bitstrings and ideal-vs-QPU comparison
        state["status"] = JobStatus.DONE
        r2 = await client.post(f"/api/v1/optimizer/qubo/experiments/{sj['id']}/refresh-qpu", headers=hdr)
        assert r2.status_code == 200, r2.text
        rj = r2.json()
        assert rj["hardware_job_status"] == "DONE"
        assert rj["repaired_feasibility_rate"] == 1.0
        assert len(rj["bitstring_histogram"]) > 0
        assert rj["ideal_vs_noisy"] is not None
        assert rj["ideal_vs_noisy"]["noisy_mode"] == "ibm_qpu:ibm_mock_kingston"
    finally:
        app.dependency_overrides.clear()
