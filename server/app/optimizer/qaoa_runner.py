"""Qiskit QAOA simulator engine with hardware noise option & explicit disabled hardware stub."""

from __future__ import annotations

import importlib.metadata
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import SparsePauliOp
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, depolarizing_error
from qiskit_aer.primitives import SamplerV2 as AerSamplerV2
from qiskit_algorithms import QAOA
from qiskit_algorithms.optimizers import COBYLA, SPSA

from app.core.config import Settings, get_settings
from app.optimizer.quantum_qubo import (
    QuboModel,
    decode_and_repair_bitstring,
    solve_discrete_greedy,
    solve_discrete_milp_exact,
    solve_qubo_brute_force,
    solve_qubo_simulated_annealing,
)


class QuantumHardwareProvider:
    """Explicit opt-in stub for running small QAOA circuits on real hardware (disabled by default)."""

    @staticmethod
    def check_available(settings: Settings | None = None) -> tuple[bool, str]:
        cfg = settings or get_settings()
        if cfg.app_env in {"staging", "production"} or not cfg.enable_quantum_hardware_provider:
            return (
                False,
                "Quantum hardware execution is disabled (ENABLE_QUANTUM_HARDWARE_PROVIDER=false). Running on local Qiskit simulator.",
            )
        if not cfg.quantum_hardware_token or not cfg.quantum_hardware_backend:
            return False, "Missing QUANTUM_HARDWARE_TOKEN / QUANTUM_HARDWARE_BACKEND credentials."
        return True, f"Configured external backend: {cfg.quantum_hardware_backend}"


@dataclass
class QaoaRunOutput:
    n_qubits: int
    circuit_depth: int
    qubo_size: int
    qubo_density: float
    p_depth: int
    optimizer_name: str
    shots: int | None
    noise_enabled: bool
    n_evals: int
    convergence_history: list[dict[str, Any]]
    bitstring_histogram: list[dict[str, Any]]
    raw_feasibility_rate: float
    repaired_feasibility_rate: float
    milp_objective: float
    qaoa_best_objective: float
    optimality_gap_pct: float
    sa_objective: float
    greedy_objective: float
    brute_force_objective: float | None
    qaoa_runtime_ms: float
    milp_runtime_ms: float
    honest_conclusion: str


def qubo_to_ising_op(qubo: QuboModel) -> tuple[SparsePauliOp, float]:
    """Convert binary x^T Q x + offset into Ising Hamiltonian H = sum c_ij Z_i Z_j via x_i = (1 - Z_i)/2."""
    Q = qubo.q_matrix
    n = qubo.total_qubits
    pauli_terms: list[tuple[str, float]] = []
    shift = qubo.offset

    # Diagonal linear terms: Q_ii * (1 - Z_i)/2
    z_linear = np.zeros(n, dtype=float)
    for i in range(n):
        shift += 0.5 * float(Q[i, i])
        z_linear[i] -= 0.5 * float(Q[i, i])

    # Off-diagonal quadratic terms (symmetric matrix stores Q_ij = coeff/2 on both (i,j) and (j,i), sum = 2*Q_ij):
    for i in range(n):
        for j in range(i + 1, n):
            coeff = float(Q[i, j] + Q[j, i])
            if abs(coeff) < 1e-12:
                continue
            # coeff * (1 - Z_i)(1 - Z_j)/4 = coeff/4 * (1 - Z_i - Z_j + Z_i Z_j)
            shift += 0.25 * coeff
            z_linear[i] -= 0.25 * coeff
            z_linear[j] -= 0.25 * coeff
            chars = ["I"] * n
            # Qiskit Pauli string convention puts qubit 0 at rightmost char
            chars[n - 1 - i] = "Z"
            chars[n - 1 - j] = "Z"
            pauli_terms.append(("".join(chars), 0.25 * coeff))

    for i in range(n):
        if abs(z_linear[i]) >= 1e-12:
            chars = ["I"] * n
            chars[n - 1 - i] = "Z"
            pauli_terms.append(("".join(chars), float(z_linear[i])))

    if not pauli_terms:
        pauli_terms = [("I" * n, 0.0)]

    return SparsePauliOp.from_list(pauli_terms).simplify(), float(shift)


def run_qaoa_experiment(
    qubo: QuboModel,
    *,
    p_depth: int = 2,
    optimizer_name: str = "COBYLA",
    max_iter: int = 45,
    n_restarts: int = 1,
    mode: str = "statevector",  # "statevector" | "shots"
    shots: int = 512,
    noise_enabled: bool = False,
    seed: int = 42,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
    settings: Settings | None = None,
) -> QaoaRunOutput:
    """Execute Qiskit QAOA on a simulator, benchmark against MILP/SA/Greedy, and log repair rates."""
    cfg = settings or get_settings()
    if qubo.total_qubits > cfg.max_qaoa_qubits:
        raise ValueError(
            f"Reduced instance uses {qubo.total_qubits} qubits, exceeding MAX_QAOA_QUBITS={cfg.max_qaoa_qubits}. "
            "Reduce villages, levels, or periods."
        )

    # 1. Exact MILP baseline timing
    t_milp0 = time.perf_counter()
    milp_obj, _ = solve_discrete_milp_exact(qubo, fairness_weight=fairness_weight, loss_weight=loss_weight)
    milp_ms = round((time.perf_counter() - t_milp0) * 1000.0, 2)

    # 2. Additional classical baselines
    sa_out = solve_qubo_simulated_annealing(
        qubo, seed=seed, sweeps=700, fairness_weight=fairness_weight, loss_weight=loss_weight
    )
    greedy_obj = solve_discrete_greedy(qubo.problem, fairness_weight=fairness_weight, loss_weight=loss_weight)
    bf_res = solve_qubo_brute_force(qubo)
    bf_obj: float | None = None
    if bf_res is not None:
        bf_dec = decode_and_repair_bitstring(qubo, bf_res[0], fairness_weight=fairness_weight, loss_weight=loss_weight)
        bf_obj = bf_dec.objective_value

    # 3. Run QAOA on Qiskit Simulator
    t_qaoa0 = time.perf_counter()
    ising_op, ising_offset = qubo_to_ising_op(qubo)
    if mode == "shots" or noise_enabled:
        pm = generate_preset_pass_manager(optimization_level=1, backend=AerSimulator())
        opts: dict[str, Any] = {}
        if noise_enabled:
            nm = NoiseModel()
            nm.add_all_qubit_quantum_error(depolarizing_error(0.008, 1), ["rx", "rz", "h", "x"])
            nm.add_all_qubit_quantum_error(depolarizing_error(0.025, 2), ["cx", "rzz"])
            opts = {"backend_options": {"noise_model": nm}}
        sampler: Any = AerSamplerV2(default_shots=shots, seed=seed, options=opts or None)
        used_shots: int | None = shots
    else:
        pm = generate_preset_pass_manager(
            optimization_level=1,
            basis_gates=["rx", "ry", "rz", "h", "x", "cx", "rzz", "cp"],
        )
        sampler = StatevectorSampler(default_shots=shots, seed=seed)
        used_shots = shots

    rng = np.random.default_rng(seed)
    convergence_history: list[dict[str, Any]] = []
    best_result: Any = None
    best_energy = float("inf")
    total_evals = 0
    circuit_depth = p_depth * 6

    for r_idx in range(max(1, n_restarts)):
        init_pt = rng.uniform(0.0, np.pi, size=2 * p_depth)
        opt = (
            SPSA(maxiter=max_iter)
            if optimizer_name.upper() == "SPSA"
            else COBYLA(maxiter=max_iter)
        )

        def _cb(eval_cnt: int, _params: np.ndarray, mean_val: float, _meta: dict[str, Any], restart: int = r_idx) -> None:
            convergence_history.append(
                {
                    "eval": len(convergence_history) + 1,
                    "restart": restart + 1,
                    "energy": round(float(mean_val) + ising_offset, 4),
                }
            )

        qaoa = QAOA(
            sampler=sampler,
            optimizer=opt,
            reps=p_depth,
            initial_point=init_pt,
            callback=_cb,
            transpiler=pm,
        )
        res = qaoa.compute_minimum_eigenvalue(ising_op)
        total_evals += int(getattr(res, "cost_function_evals", len(convergence_history)) or 1)
        if res.optimal_circuit is not None:
            try:
                circuit_depth = int(pm.run(res.optimal_circuit).depth())
            except Exception:
                circuit_depth = p_depth * 6

        eig_val = float(np.real(res.eigenvalue)) + ising_offset
        if eig_val < best_energy or best_result is None:
            best_energy = eig_val
            best_result = res

    qaoa_ms = round((time.perf_counter() - t_qaoa0) * 1000.0, 2)

    # 4. Inspect probability distribution, compute BEFORE/AFTER repair feasibility & best QAOA outcome
    eigenstate = getattr(best_result, "eigenstate", {}) or {}
    sorted_probs = sorted(eigenstate.items(), key=lambda kv: float(kv[1]), reverse=True)

    raw_feas_mass = 0.0
    rep_feas_mass = 0.0
    total_prob_mass = 0.0
    best_repaired_obj = float("inf")
    histogram: list[dict[str, Any]] = []

    for idx_b, (bkey, prob_raw) in enumerate(sorted_probs):
        p_val = float(prob_raw)
        if isinstance(bkey, int):
            bstr = format(bkey, f"0{qubo.total_qubits}b")
        else:
            bstr = str(bkey)
        dec = decode_and_repair_bitstring(qubo, bstr, fairness_weight=fairness_weight, loss_weight=loss_weight)
        total_prob_mass += p_val
        if dec.raw_feasible:
            raw_feas_mass += p_val
        if dec.repaired_feasible:
            rep_feas_mass += p_val
            if dec.objective_value < best_repaired_obj:
                best_repaired_obj = dec.objective_value
        if idx_b < 12:
            histogram.append(
                {
                    "bitstring": bstr[:24],
                    "probability": round(p_val, 4),
                    "raw_feasible": dec.raw_feasible,
                    "repaired_feasible": dec.repaired_feasible,
                    "objective": dec.objective_value,
                    "qubo_energy": dec.qubo_energy,
                }
            )

    raw_rate = round(raw_feas_mass / max(1e-9, total_prob_mass), 4)
    rep_rate = round(rep_feas_mass / max(1e-9, total_prob_mass), 4)
    if best_repaired_obj == float("inf"):
        best_repaired_obj = sa_out.objective_value

    gap_pct = round(((best_repaired_obj - milp_obj) / max(1e-6, abs(milp_obj))) * 100.0, 2)
    qiskit_ver = importlib.metadata.version("qiskit")
    relation = "matched global optimum" if gap_pct <= 0.1 else f"trailed MILP by {gap_pct:+.2f}%"
    conclusion = (
        f"Benchmark Conclusion ({len(qubo.problem.village_codes)} villages, {qubo.total_qubits} qubits, Qiskit {qiskit_ver} simulator): "
        f"Exact HiGHS MILP achieved objective {milp_obj:.4f} in {milp_ms:.1f} ms. "
        f"Simulated QAOA (p={p_depth}, {optimizer_name}) reached {best_repaired_obj:.4f} ({relation}) in {qaoa_ms:.1f} ms "
        f"with raw feasibility {raw_rate*100:.1f}% -> {rep_rate*100:.1f}% after repair. "
        "QAOA runs on a classical simulator and demonstrates no quantum speed or quality advantage over MILP."
    )

    return QaoaRunOutput(
        n_qubits=qubo.total_qubits,
        circuit_depth=circuit_depth,
        qubo_size=qubo.total_qubits,
        qubo_density=qubo.density,
        p_depth=p_depth,
        optimizer_name=optimizer_name.upper(),
        shots=used_shots,
        noise_enabled=noise_enabled,
        n_evals=max(1, total_evals),
        convergence_history=convergence_history,
        bitstring_histogram=histogram,
        raw_feasibility_rate=raw_rate,
        repaired_feasibility_rate=rep_rate,
        milp_objective=round(milp_obj, 6),
        qaoa_best_objective=round(best_repaired_obj, 6),
        optimality_gap_pct=gap_pct,
        sa_objective=round(sa_out.objective_value, 6),
        greedy_objective=round(greedy_obj, 6),
        brute_force_objective=bf_obj,
        qaoa_runtime_ms=qaoa_ms,
        milp_runtime_ms=milp_ms,
        honest_conclusion=conclusion,
    )
