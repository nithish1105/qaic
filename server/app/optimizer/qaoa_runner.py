"""Qiskit QAOA simulator engine with hardware noise option & explicit disabled hardware stub."""

from __future__ import annotations

import importlib.metadata
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from qiskit.circuit.library import qaoa_ansatz
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import SparsePauliOp
from qiskit.transpiler import CouplingMap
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
    """Explicit opt-in bridge for running reduced QAOA circuits on real IBM Quantum backends (disabled by default)."""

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

    @staticmethod
    def get_service_and_backend(settings: Settings | None = None) -> tuple[Any, Any]:
        """Connect to IBM Quantum Platform via QiskitRuntimeService without exposing credentials."""
        cfg = settings or get_settings()
        avail, msg = QuantumHardwareProvider.check_available(cfg)
        if not avail:
            raise ValueError(msg)
        try:
            from qiskit_ibm_runtime import QiskitRuntimeService
        except ImportError as exc:
            raise ValueError("qiskit-ibm-runtime is not installed in backend venv.") from exc

        backend_name = str(cfg.quantum_hardware_backend or "").strip()
        instance_crn = str(cfg.quantum_hardware_instance or "").strip() or "auto"
        try:
            service = QiskitRuntimeService(
                channel="ibm_quantum_platform",
                token=cfg.quantum_hardware_token,
                instance=instance_crn,
            )
            backend = service.backend(backend_name)
        except Exception as exc:
            raise ValueError(f"IBM Quantum backend '{backend_name}' connection failed: {type(exc).__name__}") from exc
        return service, backend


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
    mean_qubo_energy: float = 0.0
    single_qubit_gates: int = 0
    two_qubit_gates: int = 0
    total_gates: int = 0
    gate_counts: dict[str, int] = field(default_factory=dict)
    routed_coupling_depth: int = 0
    routed_single_qubit_gates: int = 0
    routed_two_qubit_gates: int = 0
    routed_swap_gates: int = 0
    heavy_hex_map_qubits: int = 0
    execution_backend: str = "statevector_simulator"
    hardware_job_id: str | None = None
    hardware_job_status: str | None = None
    warmstart_ideal_summary: dict[str, Any] | None = None
    ideal_vs_noisy: dict[str, Any] | None = None

    def to_summary_dict(self, *, supply_ratio: float | None = None, fairness_weight: float | None = None, loss_weight: float | None = None) -> dict[str, Any]:
        """Serialize simulator/QPU telemetry and gate/noise metrics into a JSON-safe summary payload."""
        out: dict[str, Any] = {
            "honest_conclusion": self.honest_conclusion,
            "circuit_depth": self.circuit_depth,
            "qaoa_runtime_ms": self.qaoa_runtime_ms,
            "milp_runtime_ms": self.milp_runtime_ms,
            "mean_qubo_energy": self.mean_qubo_energy,
            "single_qubit_gates": self.single_qubit_gates,
            "two_qubit_gates": self.two_qubit_gates,
            "total_gates": self.total_gates,
            "gate_counts": dict(self.gate_counts),
            "routed_coupling_depth": self.routed_coupling_depth,
            "routed_single_qubit_gates": self.routed_single_qubit_gates,
            "routed_two_qubit_gates": self.routed_two_qubit_gates,
            "routed_swap_gates": self.routed_swap_gates,
            "heavy_hex_map_qubits": self.heavy_hex_map_qubits,
            "execution_backend": self.execution_backend,
        }
        if self.hardware_job_id:
            out["hardware_job_id"] = self.hardware_job_id
        if self.hardware_job_status:
            out["hardware_job_status"] = self.hardware_job_status
        if self.warmstart_ideal_summary is not None:
            out["warmstart_ideal_summary"] = self.warmstart_ideal_summary
        if supply_ratio is not None:
            out["supply_ratio"] = supply_ratio
        if fairness_weight is not None:
            out["fairness_weight"] = fairness_weight
        if loss_weight is not None:
            out["loss_weight"] = loss_weight
        if self.ideal_vs_noisy is not None:
            out["ideal_vs_noisy"] = self.ideal_vs_noisy
        return out


def _job_status_name(status_obj: Any) -> str:
    """Normalize Qiskit JobStatus enums or string statuses into canonical uppercase token names."""
    name = getattr(status_obj, "name", None)
    raw = str(name if name else status_obj).strip().upper()
    if "." in raw:
        raw = raw.rsplit(".", 1)[-1]
    return raw or "UNKNOWN"


def _evaluate_eigenstate_distribution(
    qubo: QuboModel,
    eigenstate: dict[Any, Any],
    *,
    milp_obj: float,
    fallback_obj: float,
    fairness_weight: float,
    loss_weight: float,
) -> dict[str, Any]:
    """Decode sampled QAOA/QPU probability distribution, repair constraints, and compute optimality gap."""
    sorted_probs = sorted(eigenstate.items(), key=lambda kv: float(kv[1]), reverse=True)
    raw_feas_mass = 0.0
    rep_feas_mass = 0.0
    total_prob_mass = 0.0
    weighted_qubo_energy = 0.0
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
        weighted_qubo_energy += p_val * dec.qubo_energy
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
    mean_energy = round(weighted_qubo_energy / max(1e-9, total_prob_mass), 4)
    if best_repaired_obj == float("inf"):
        best_repaired_obj = fallback_obj
    gap_pct = round(((best_repaired_obj - milp_obj) / max(1e-6, abs(milp_obj))) * 100.0, 2)
    return {
        "raw_feasibility_rate": raw_rate,
        "repaired_feasibility_rate": rep_rate,
        "mean_qubo_energy": mean_energy,
        "qaoa_best_objective": round(best_repaired_obj, 6),
        "optimality_gap_pct": gap_pct,
        "bitstring_histogram": histogram,
    }


def _build_ideal_vs_counterpart_summary(
    ideal_metrics: dict[str, Any],
    noisy_metrics: dict[str, Any],
    *,
    noisy_mode_label: str,
    noisy_shots: int,
) -> dict[str, Any]:
    """Assemble Ideal Statevector vs. Noisy Simulator / Live QPU delta comparison dictionary."""
    ideal_hist: list[dict[str, Any]] = list(ideal_metrics.get("bitstring_histogram") or [])
    noisy_hist: list[dict[str, Any]] = list(noisy_metrics.get("bitstring_histogram") or [])
    ideal_top: dict[str, Any] = ideal_hist[0] if ideal_hist else {"bitstring": "", "probability": 0.0}
    noisy_top: dict[str, Any] = noisy_hist[0] if noisy_hist else {"bitstring": "", "probability": 0.0}
    ideal_gap = float(ideal_metrics["optimality_gap_pct"])
    noisy_gap = float(noisy_metrics["optimality_gap_pct"])
    ideal_raw = float(ideal_metrics["raw_feasibility_rate"])
    noisy_raw = float(noisy_metrics["raw_feasibility_rate"])
    ideal_mean = float(ideal_metrics["mean_qubo_energy"])
    noisy_mean = float(noisy_metrics["mean_qubo_energy"])
    return {
        "ideal_mode": "statevector",
        "noisy_mode": noisy_mode_label,
        "noisy_shots": noisy_shots,
        "noise_model_1q_depolarizing": 0.008,
        "noise_model_2q_depolarizing": 0.025,
        "ideal_best_objective": round(float(ideal_metrics["qaoa_best_objective"]), 6),
        "noisy_best_objective": round(float(noisy_metrics["qaoa_best_objective"]), 6),
        "ideal_mean_qubo_energy": round(ideal_mean, 4),
        "noisy_mean_qubo_energy": round(noisy_mean, 4),
        "mean_energy_shift": round(noisy_mean - ideal_mean, 4),
        "ideal_optimality_gap_pct": round(ideal_gap, 2),
        "noisy_optimality_gap_pct": round(noisy_gap, 2),
        "gap_degradation_pct": round(noisy_gap - ideal_gap, 2),
        "ideal_raw_feasibility_rate": round(ideal_raw, 4),
        "noisy_raw_feasibility_rate": round(noisy_raw, 4),
        "feasibility_drop_pct": round((ideal_raw - noisy_raw) * 100.0, 2),
        "ideal_repaired_feasibility_rate": round(float(ideal_metrics["repaired_feasibility_rate"]), 4),
        "noisy_repaired_feasibility_rate": round(float(noisy_metrics["repaired_feasibility_rate"]), 4),
        "ideal_top_bitstring": str(ideal_top.get("bitstring", "")),
        "ideal_top_probability": float(ideal_top.get("probability", 0.0)),
        "noisy_top_bitstring": str(noisy_top.get("bitstring", "")),
        "noisy_top_probability": float(noisy_top.get("probability", 0.0)),
    }


_SINGLE_QUBIT_GATE_NAMES = frozenset({"rz", "sx", "x", "h", "rx", "ry", "u", "u1", "u2", "u3", "p", "s", "t"})
_TWO_QUBIT_GATE_NAMES = frozenset({"cx", "cz", "ecr", "rzz", "cp", "swap", "iswap"})


def analyze_circuit_gates_and_routing(
    circuit: Any,
    *,
    n_qubits: int,
    seed: int = 42,
    p_depth: int = 1,
    optimal_point: Any = None,
) -> dict[str, Any]:
    """Transpile a QAOA circuit into native 1Q/2Q gates and onto a heavy-hex coupling map to quantify SWAP overhead."""
    fallback: dict[str, Any] = {
        "logical_depth": p_depth * 6,
        "single_qubit_gates": n_qubits * (2 * p_depth + 1),
        "two_qubit_gates": 0,
        "total_gates": n_qubits * (2 * p_depth + 1),
        "gate_counts": {},
        "routed_coupling_depth": p_depth * 6,
        "routed_single_qubit_gates": n_qubits * (2 * p_depth + 1),
        "routed_two_qubit_gates": 0,
        "routed_swap_gates": 0,
        "heavy_hex_map_qubits": 0,
    }
    if circuit is None:
        return fallback
    try:
        n_params = int(getattr(circuit, "num_parameters", 0) or 0)
        if n_params > 0:
            params = optimal_point if optimal_point is not None else np.full(n_params, 0.5, dtype=float)
            bound = circuit.assign_parameters(params)
        else:
            bound = circuit

        pm_flat = generate_preset_pass_manager(
            optimization_level=1,
            basis_gates=["rz", "sx", "x", "cx"],
            seed_transpiler=seed,
        )
        t_flat = pm_flat.run(bound)
        flat_ops = {
            str(k): int(v)
            for k, v in t_flat.count_ops().items()
            if str(k) not in {"barrier", "measure"}
        }
        single_q = sum(v for k, v in flat_ops.items() if k in _SINGLE_QUBIT_GATE_NAMES)
        two_q = sum(v for k, v in flat_ops.items() if k in _TWO_QUBIT_GATE_NAMES)

        hh_dist = 3 if n_qubits <= 19 else 5 if n_qubits <= 57 else 7
        cmap = CouplingMap.from_heavy_hex(hh_dist)
        pm_hh_swap = generate_preset_pass_manager(
            optimization_level=1,
            coupling_map=cmap,
            basis_gates=["rz", "sx", "x", "cx", "swap"],
            seed_transpiler=seed,
        )
        t_hh_swap = pm_hh_swap.run(bound)
        routed_swaps = int(t_hh_swap.count_ops().get("swap", 0))

        pm_hh = generate_preset_pass_manager(
            optimization_level=1,
            coupling_map=cmap,
            basis_gates=["rz", "sx", "x", "cx"],
            seed_transpiler=seed,
        )
        t_hh = pm_hh.run(bound)
        hh_ops = {
            str(k): int(v)
            for k, v in t_hh.count_ops().items()
            if str(k) not in {"barrier", "measure"}
        }
        routed_1q = sum(v for k, v in hh_ops.items() if k in _SINGLE_QUBIT_GATE_NAMES)
        routed_2q = sum(v for k, v in hh_ops.items() if k in _TWO_QUBIT_GATE_NAMES)

        return {
            "logical_depth": int(t_flat.depth()),
            "single_qubit_gates": int(single_q),
            "two_qubit_gates": int(two_q),
            "total_gates": int(single_q + two_q),
            "gate_counts": flat_ops,
            "routed_coupling_depth": int(t_hh.depth()),
            "routed_single_qubit_gates": int(routed_1q),
            "routed_two_qubit_gates": int(routed_2q),
            "routed_swap_gates": routed_swaps,
            "heavy_hex_map_qubits": int(cmap.size()),
        }
    except Exception:
        return fallback


def estimate_qubo_circuit_profile(
    qubo: QuboModel,
    *,
    p_depth: int = 2,
    seed: int = 42,
) -> dict[str, Any]:
    """Build QAOA ansatz for a preview QUBO and estimate 1Q/2Q gate counts and heavy-hex SWAP overhead."""
    ising_op, _ = qubo_to_ising_op(qubo)
    ansatz = qaoa_ansatz(ising_op, reps=p_depth)
    return analyze_circuit_gates_and_routing(
        ansatz,
        n_qubits=qubo.total_qubits,
        seed=seed,
        p_depth=p_depth,
    )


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
    mode: str = "statevector",  # "statevector" | "shots" | "ibm_qpu"
    shots: int = 512,
    noise_enabled: bool = False,
    seed: int = 42,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
    compare_noisy: bool = False,
    settings: Settings | None = None,
) -> QaoaRunOutput:
    """Execute Qiskit QAOA on a simulator or opt-in IBM QPU, benchmark against MILP/SA/Greedy, and log repair rates."""
    cfg = settings or get_settings()
    if qubo.total_qubits > cfg.max_qaoa_qubits:
        raise ValueError(
            f"Reduced instance uses {qubo.total_qubits} qubits, exceeding MAX_QAOA_QUBITS={cfg.max_qaoa_qubits}. "
            "Reduce villages, levels, or periods."
        )
    if mode == "ibm_qpu":
        hw_cap = min(cfg.max_qaoa_qubits, 16)
        if qubo.total_qubits > hw_cap:
            raise ValueError(
                f"IBM QPU execution is capped at {hw_cap} qubits to stay within NISQ coherence and quota limits (got {qubo.total_qubits})."
            )
        avail, msg = QuantumHardwareProvider.check_available(cfg)
        if not avail:
            raise ValueError(msg)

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

    # 3. Run QAOA variational optimization (and sample on physical IBM QPU if mode == "ibm_qpu")
    t_qaoa0 = time.perf_counter()
    ising_op, ising_offset = qubo_to_ising_op(qubo)
    execution_backend = "statevector_simulator"
    hardware_job_id: str | None = None
    hardware_job_status: str | None = None
    warmstart_ideal_summary: dict[str, Any] | None = None
    if mode == "shots" or (noise_enabled and mode != "ibm_qpu"):
        pm = generate_preset_pass_manager(optimization_level=1, backend=AerSimulator())
        opts: dict[str, Any] = {}
        if noise_enabled:
            nm = NoiseModel()
            nm.add_all_qubit_quantum_error(
                depolarizing_error(0.008, 1),
                ["rx", "ry", "rz", "h", "x", "sx", "u", "u1", "u2", "u3", "p"],
            )
            nm.add_all_qubit_quantum_error(
                depolarizing_error(0.025, 2),
                ["cx", "rzz", "cz", "cp", "ecr"],
            )
            opts = {"backend_options": {"noise_model": nm}}
        sampler: Any = AerSamplerV2(default_shots=shots, seed=seed, options=opts or None)
        used_shots: int | None = shots
        execution_backend = "aer_noisy_simulator" if noise_enabled else "aer_shots_simulator"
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

    best_circuit = getattr(best_result, "optimal_circuit", None)
    best_point = getattr(best_result, "optimal_point", None)
    circuit_profile = analyze_circuit_gates_and_routing(
        best_circuit,
        n_qubits=qubo.total_qubits,
        seed=seed,
        p_depth=p_depth,
        optimal_point=best_point,
    )

    eigenstate: dict[Any, Any] = dict(getattr(best_result, "eigenstate", {}) or {})
    qiskit_ver = importlib.metadata.version("qiskit")

    # Optional real IBM Quantum hardware execution (non-blocking job submission on queued Open Plan)
    if mode == "ibm_qpu" and best_circuit is not None:
        warmstart_metrics = _evaluate_eigenstate_distribution(
            qubo,
            eigenstate,
            milp_obj=milp_obj,
            fallback_obj=sa_out.objective_value,
            fairness_weight=fairness_weight,
            loss_weight=loss_weight,
        )
        warmstart_ideal_summary = dict(warmstart_metrics)
        warmstart_ideal_summary["compare_requested"] = compare_noisy

        _, hw_backend = QuantumHardwareProvider.get_service_and_backend(cfg)
        try:
            from qiskit_ibm_runtime import SamplerV2 as RuntimeSamplerV2
        except ImportError as exc:
            raise ValueError("qiskit-ibm-runtime is not installed in backend venv.") from exc

        n_params = int(getattr(best_circuit, "num_parameters", 0) or 0)
        bound_qc = best_circuit.assign_parameters(best_point) if (n_params > 0 and best_point is not None) else best_circuit.copy()
        if "measure" not in bound_qc.count_ops():
            bound_qc.measure_all()

        pm_hw = generate_preset_pass_manager(
            optimization_level=1,
            backend=hw_backend,
            seed_transpiler=seed,
        )
        isa_circuit = pm_hw.run(bound_qc)
        isa_ops = {
            str(k): int(v)
            for k, v in isa_circuit.count_ops().items()
            if str(k) not in {"barrier", "measure", "delay"}
        }
        circuit_profile["routed_coupling_depth"] = int(isa_circuit.depth())
        circuit_profile["routed_single_qubit_gates"] = sum(v for k, v in isa_ops.items() if k in _SINGLE_QUBIT_GATE_NAMES)
        circuit_profile["routed_two_qubit_gates"] = sum(v for k, v in isa_ops.items() if k in _TWO_QUBIT_GATE_NAMES)
        circuit_profile["heavy_hex_map_qubits"] = int(getattr(hw_backend, "num_qubits", 0) or 0)
        execution_backend = f"ibm_qpu:{hw_backend.name}"

        try:
            hw_sampler = RuntimeSamplerV2(mode=hw_backend)
            hw_job = hw_sampler.run([isa_circuit], shots=used_shots or 512)
            hardware_job_id = str(hw_job.job_id())
            hardware_job_status = _job_status_name(hw_job.status())
            if hardware_job_status in {"ERROR", "CANCELLED"}:
                err_txt = hw_job.error_message() or hardware_job_status
                raise ValueError(f"IBM QPU job {hardware_job_id} returned {hardware_job_status}: {err_txt}")
            if hardware_job_status == "DONE":
                pub_res = hw_job.result(timeout=30)[0]
                counts = pub_res.join_data().get_counts()
                total_counts = max(1, sum(int(v) for v in counts.values()))
                eigenstate = {str(bitstr): float(cnt) / float(total_counts) for bitstr, cnt in counts.items()}
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"IBM QPU execution failed on '{hw_backend.name}': {type(exc).__name__}: {exc}") from exc

    qaoa_ms = round((time.perf_counter() - t_qaoa0) * 1000.0, 2)

    if mode == "ibm_qpu" and hardware_job_status != "DONE":
        raw_rate = 0.0
        rep_rate = 0.0
        mean_energy = 0.0
        best_repaired_obj = 0.0
        gap_pct = 0.0
        histogram: list[dict[str, Any]] = []
        conclusion = (
            f"Submitted to IBM QPU ({execution_backend}, job_id={hardware_job_id}, status={hardware_job_status}, "
            f"{qubo.total_qubits} qubits, ISA depth {circuit_profile['routed_coupling_depth']}). "
            f"Variational angles were fitted locally; HiGHS MILP achieved {milp_obj:.4f} in {milp_ms:.1f} ms. "
            "Use 'Refresh IBM QPU Result' to pull measured hardware bitstrings once the cloud queue completes."
        )
        comparison_payload: dict[str, Any] | None = None
    else:
        metrics = _evaluate_eigenstate_distribution(
            qubo,
            eigenstate,
            milp_obj=milp_obj,
            fallback_obj=sa_out.objective_value,
            fairness_weight=fairness_weight,
            loss_weight=loss_weight,
        )
        raw_rate = float(metrics["raw_feasibility_rate"])
        rep_rate = float(metrics["repaired_feasibility_rate"])
        mean_energy = float(metrics["mean_qubo_energy"])
        best_repaired_obj = float(metrics["qaoa_best_objective"])
        gap_pct = float(metrics["optimality_gap_pct"])
        histogram = list(metrics["bitstring_histogram"])

        relation = "matched global optimum" if gap_pct <= 0.1 else f"trailed MILP by {gap_pct:+.2f}%"
        if mode == "ibm_qpu":
            conclusion = (
                f"IBM QPU Execution ({execution_backend}, job_id={hardware_job_id}, {len(qubo.problem.village_codes)} villages, "
                f"{qubo.total_qubits} qubits, Qiskit {qiskit_ver}): Angles optimized locally, circuit transpiled onto live device "
                f"topology (ISA depth {circuit_profile['routed_coupling_depth']}) and sampled on real hardware. "
                f"MILP reached {milp_obj:.4f} in {milp_ms:.1f} ms; QPU samples reached {best_repaired_obj:.4f} ({relation}) "
                f"with raw feasibility {raw_rate*100:.1f}% -> {rep_rate*100:.1f}% after repair. Classical MILP remains the production solver."
            )
        else:
            conclusion = (
                f"Benchmark Conclusion ({len(qubo.problem.village_codes)} villages, {qubo.total_qubits} qubits, Qiskit {qiskit_ver} simulator): "
                f"Exact HiGHS MILP achieved objective {milp_obj:.4f} in {milp_ms:.1f} ms. "
                f"Simulated QAOA (p={p_depth}, {optimizer_name}) reached {best_repaired_obj:.4f} ({relation}) in {qaoa_ms:.1f} ms "
                f"with raw feasibility {raw_rate*100:.1f}% -> {rep_rate*100:.1f}% after repair. "
                "QAOA runs on a classical simulator and demonstrates no quantum speed or quality advantage over MILP."
            )

        comparison_payload = None
        if compare_noisy:
            if mode == "ibm_qpu" and warmstart_ideal_summary is not None:
                comparison_payload = _build_ideal_vs_counterpart_summary(
                    warmstart_ideal_summary,
                    metrics,
                    noisy_mode_label=execution_backend,
                    noisy_shots=used_shots or 512,
                )
            elif noise_enabled:
                ideal_out = run_qaoa_experiment(
                    qubo,
                    p_depth=p_depth,
                    optimizer_name=optimizer_name,
                    max_iter=max_iter,
                    n_restarts=n_restarts,
                    mode="statevector",
                    shots=shots,
                    noise_enabled=False,
                    seed=seed,
                    fairness_weight=fairness_weight,
                    loss_weight=loss_weight,
                    compare_noisy=False,
                    settings=cfg,
                )
                ideal_m = {
                    "qaoa_best_objective": ideal_out.qaoa_best_objective,
                    "optimality_gap_pct": ideal_out.optimality_gap_pct,
                    "raw_feasibility_rate": ideal_out.raw_feasibility_rate,
                    "repaired_feasibility_rate": ideal_out.repaired_feasibility_rate,
                    "mean_qubo_energy": ideal_out.mean_qubo_energy,
                    "bitstring_histogram": ideal_out.bitstring_histogram,
                }
                comparison_payload = _build_ideal_vs_counterpart_summary(
                    ideal_m,
                    metrics,
                    noisy_mode_label="aer_depolarizing",
                    noisy_shots=used_shots or 512,
                )
            else:
                noisy_out = run_qaoa_experiment(
                    qubo,
                    p_depth=p_depth,
                    optimizer_name=optimizer_name,
                    max_iter=max_iter,
                    n_restarts=n_restarts,
                    mode="shots",
                    shots=shots if shots >= 64 else 1024,
                    noise_enabled=True,
                    seed=seed,
                    fairness_weight=fairness_weight,
                    loss_weight=loss_weight,
                    compare_noisy=False,
                    settings=cfg,
                )
                noisy_m = {
                    "qaoa_best_objective": noisy_out.qaoa_best_objective,
                    "optimality_gap_pct": noisy_out.optimality_gap_pct,
                    "raw_feasibility_rate": noisy_out.raw_feasibility_rate,
                    "repaired_feasibility_rate": noisy_out.repaired_feasibility_rate,
                    "mean_qubo_energy": noisy_out.mean_qubo_energy,
                    "bitstring_histogram": noisy_out.bitstring_histogram,
                }
                comparison_payload = _build_ideal_vs_counterpart_summary(
                    metrics,
                    noisy_m,
                    noisy_mode_label="aer_depolarizing",
                    noisy_shots=shots if shots >= 64 else 1024,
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
        mean_qubo_energy=mean_energy,
        single_qubit_gates=int(circuit_profile["single_qubit_gates"]),
        two_qubit_gates=int(circuit_profile["two_qubit_gates"]),
        total_gates=int(circuit_profile["total_gates"]),
        gate_counts=dict(circuit_profile["gate_counts"]),
        routed_coupling_depth=int(circuit_profile["routed_coupling_depth"]),
        routed_single_qubit_gates=int(circuit_profile["routed_single_qubit_gates"]),
        routed_two_qubit_gates=int(circuit_profile["routed_two_qubit_gates"]),
        routed_swap_gates=int(circuit_profile["routed_swap_gates"]),
        heavy_hex_map_qubits=int(circuit_profile["heavy_hex_map_qubits"]),
        execution_backend=execution_backend,
        hardware_job_id=hardware_job_id,
        hardware_job_status=hardware_job_status,
        warmstart_ideal_summary=warmstart_ideal_summary,
        ideal_vs_noisy=comparison_payload,
    )


def sync_ibm_qpu_experiment(
    *,
    job_id: str,
    qubo: QuboModel,
    execution_backend: str,
    milp_obj: float,
    milp_ms: float,
    fallback_obj: float,
    shots: int,
    isa_depth: int,
    fairness_weight: float,
    loss_weight: float,
    warmstart_ideal: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Poll a queued IBM Quantum job ID and decode physical bitstrings once status == DONE."""
    cfg = settings or get_settings()
    service, _ = QuantumHardwareProvider.get_service_and_backend(cfg)
    try:
        hw_job = service.job(job_id)
        status_name = _job_status_name(hw_job.status())
    except Exception as exc:
        raise ValueError(f"Failed to query IBM job '{job_id}': {type(exc).__name__}: {exc}") from exc

    if status_name in {"ERROR", "CANCELLED"}:
        err_msg = str(hw_job.error_message() or status_name)
        return {
            "status": status_name,
            "done": False,
            "error": err_msg,
            "conclusion": f"IBM QPU job {job_id} on {execution_backend} ended with {status_name}: {err_msg}",
        }

    if status_name != "DONE":
        return {"status": status_name, "done": False}

    try:
        pub_res = hw_job.result(timeout=30)[0]
        counts = pub_res.join_data().get_counts()
    except Exception as exc:
        raise ValueError(f"Failed to read IBM job '{job_id}' result: {type(exc).__name__}: {exc}") from exc

    total_counts = max(1, sum(int(v) for v in counts.values()))
    eigenstate = {str(bitstr): float(cnt) / float(total_counts) for bitstr, cnt in counts.items()}
    metrics = _evaluate_eigenstate_distribution(
        qubo,
        eigenstate,
        milp_obj=milp_obj,
        fallback_obj=fallback_obj,
        fairness_weight=fairness_weight,
        loss_weight=loss_weight,
    )
    qiskit_ver = importlib.metadata.version("qiskit")
    gap_pct = float(metrics["optimality_gap_pct"])
    relation = "matched global optimum" if gap_pct <= 0.1 else f"trailed MILP by {gap_pct:+.2f}%"
    conclusion = (
        f"IBM QPU Execution ({execution_backend}, job_id={job_id}, {len(qubo.problem.village_codes)} villages, "
        f"{qubo.total_qubits} qubits, Qiskit {qiskit_ver}): Angles optimized locally, circuit transpiled onto live device "
        f"topology (ISA depth {isa_depth}) and sampled on real hardware. "
        f"MILP reached {milp_obj:.4f} in {milp_ms:.1f} ms; QPU samples reached {metrics['qaoa_best_objective']:.4f} ({relation}) "
        f"with raw feasibility {metrics['raw_feasibility_rate']*100:.1f}% -> {metrics['repaired_feasibility_rate']*100:.1f}% after repair. "
        "Classical MILP remains the production solver."
    )
    ideal_vs_noisy: dict[str, Any] | None = None
    if warmstart_ideal is not None and bool(warmstart_ideal.get("compare_requested")):
        ideal_vs_noisy = _build_ideal_vs_counterpart_summary(
            warmstart_ideal,
            metrics,
            noisy_mode_label=execution_backend,
            noisy_shots=shots,
        )
    return {
        "status": "DONE",
        "done": True,
        "metrics": metrics,
        "conclusion": conclusion,
        "ideal_vs_noisy": ideal_vs_noisy,
    }
