"use client";

import * as React from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Cpu, FlaskConical, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  ApiError,
  apiClient,
  type QuantumExperimentItem,
  type QuantumHardwareStatusResponse,
  type QuboPreviewResponse,
} from "@/lib/api";

type IdealVsNoisySummary = {
  ideal_mode?: string;
  noisy_mode?: string;
  noisy_shots?: number;
  noise_model_1q_depolarizing?: number;
  noise_model_2q_depolarizing?: number;
  ideal_best_objective?: number;
  noisy_best_objective?: number;
  ideal_mean_qubo_energy?: number;
  noisy_mean_qubo_energy?: number;
  mean_energy_shift?: number;
  ideal_optimality_gap_pct?: number;
  noisy_optimality_gap_pct?: number;
  gap_degradation_pct?: number;
  ideal_raw_feasibility_rate?: number;
  noisy_raw_feasibility_rate?: number;
  feasibility_drop_pct?: number;
  ideal_repaired_feasibility_rate?: number;
  noisy_repaired_feasibility_rate?: number;
  ideal_top_bitstring?: string;
  ideal_top_probability?: number;
  noisy_top_bitstring?: string;
  noisy_top_probability?: number;
};

function readSummaryNumber(summary: Record<string, unknown> | undefined, key: string): number | null {
  const val = summary?.[key];
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

export function QuantumLabPanel({
  districtLgd,
  experiments,
  disclaimerText,
  onExperimentCreated,
}: {
  districtLgd: number;
  experiments: QuantumExperimentItem[];
  disclaimerText: string;
  onExperimentCreated: () => Promise<void>;
}) {
  const [nVillages, setNVillages] = React.useState(4);
  const [nLevels, setNLevels] = React.useState(2);
  const [nPeriods, setNPeriods] = React.useState(1);
  const [pDepth, setPDepth] = React.useState(2);
  const [supplyRatio, setSupplyRatio] = React.useState(0.72);
  const [fairnessWeight, setFairnessWeight] = React.useState(0.45);
  const [optimizerName, setOptimizerName] = React.useState<"COBYLA" | "SPSA">("COBYLA");
  const [mode, setMode] = React.useState<"statevector" | "shots" | "ibm_qpu">("statevector");
  const [shots, setShots] = React.useState(512);
  const [noiseEnabled, setNoiseEnabled] = React.useState(false);
  const [compareNoisy, setCompareNoisy] = React.useState(false);
  const [seed, setSeed] = React.useState(42);
  const [hardwareStatus, setHardwareStatus] = React.useState<QuantumHardwareStatusResponse | null>(null);
  const [preview, setPreview] = React.useState<QuboPreviewResponse | null>(null);
  const [selectedExp, setSelectedExp] = React.useState<QuantumExperimentItem | null>(
    experiments[0] ?? null
  );
  const [busy, setBusy] = React.useState(false);
  const [refreshBusy, setRefreshBusy] = React.useState(false);
  const [pollCountdownSec, setPollCountdownSec] = React.useState(15);
  const [elapsedQueueSec, setElapsedQueueSec] = React.useState(0);
  const [err, setErr] = React.useState<string | null>(null);

  React.useEffect(() => {
    void apiClient.getQuantumHardwareStatus().then(setHardwareStatus).catch(() => null);
  }, []);

  React.useEffect(() => {
    if (!selectedExp && experiments.length > 0) {
      setSelectedExp(experiments[0]);
    }
  }, [experiments, selectedExp]);

  const handleRefreshQpu = React.useCallback(
    async (expId: string) => {
      setRefreshBusy(true);
      setErr(null);
      try {
        const updated = await apiClient.refreshQuantumExperimentQpu(expId);
        setSelectedExp((prev) => (prev?.id === updated.id ? updated : prev));
        setPollCountdownSec(15);
        await onExperimentCreated();
      } catch (e) {
        setErr(e instanceof ApiError ? e.message : "Failed to refresh IBM QPU job status.");
      } finally {
        setRefreshBusy(false);
      }
    },
    [onExperimentCreated]
  );

  const activePendingQpuId =
    selectedExp?.hardware_job_id &&
    selectedExp.hardware_job_status &&
    ["QUEUED", "INITIALIZING", "VALIDATING", "RUNNING"].includes(selectedExp.hardware_job_status)
      ? selectedExp.id
      : null;
  const activeCreatedAt = selectedExp?.created_at ?? null;

  React.useEffect(() => {
    if (!activePendingQpuId) return;
    let remaining = 15;
    let refreshing = false;
    setPollCountdownSec(remaining);
    const calcElapsed = () => {
      if (!activeCreatedAt) return 0;
      const normalized = activeCreatedAt.includes("T")
        ? activeCreatedAt
        : activeCreatedAt.replace(" ", "T");
      const withTz = /([zZ]|[+-]\d{2}:?\d{2})$/.test(normalized)
        ? normalized
        : `${normalized}Z`;
      const ts = new Date(withTz).getTime();
      if (Number.isNaN(ts)) return 0;
      return Math.max(0, Math.floor((Date.now() - ts) / 1000));
    };
    setElapsedQueueSec(calcElapsed());
    const tick = window.setInterval(() => {
      setElapsedQueueSec(calcElapsed());
      if (remaining <= 1) {
        remaining = 15;
        setPollCountdownSec(remaining);
        if (!refreshing) {
          refreshing = true;
          void handleRefreshQpu(activePendingQpuId).finally(() => {
            refreshing = false;
          });
        }
        return;
      }
      remaining -= 1;
      setPollCountdownSec(remaining);
    }, 1000);
    return () => window.clearInterval(tick);
  }, [activePendingQpuId, activeCreatedAt, handleRefreshQpu]);

  async function handlePreview() {
    setBusy(true);
    setErr(null);
    try {
      const res = await apiClient.previewQubo({
        district_lgd: districtLgd,
        n_villages: nVillages,
        n_levels: nLevels,
        n_periods: nPeriods,
        p_depth: pDepth,
        supply_ratio: supplyRatio,
        fairness_weight: fairnessWeight,
        loss_weight: 0.08,
      });
      setPreview(res);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to preview QUBO matrix.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRunQaoa(forceCompare = false) {
    setBusy(true);
    setErr(null);
    try {
      const exp = await apiClient.runQaoaExperiment({
        title: `Krishna ${nVillages}V×${nLevels}L×${nPeriods}T QAOA (p=${pDepth}, ${optimizerName})`,
        district_lgd: districtLgd,
        n_villages: nVillages,
        n_levels: nLevels,
        n_periods: nPeriods,
        p_depth: pDepth,
        optimizer_name: optimizerName,
        max_iter: 35,
        n_restarts: 1,
        mode,
        shots,
        noise_enabled: noiseEnabled,
        compare_noisy: forceCompare || compareNoisy,
        supply_ratio: supplyRatio,
        fairness_weight: fairnessWeight,
        loss_weight: 0.08,
        seed,
      });
      setSelectedExp(exp);
      await onExperimentCreated();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "QAOA execution failed.");
    } finally {
      setBusy(false);
    }
  }

  const qMatrix = preview?.qubo_matrix ?? selectedExp?.qubo_matrix ?? [];
  const expGate1q =
    selectedExp?.single_qubit_gates ?? readSummaryNumber(selectedExp?.summary, "single_qubit_gates");
  const expGate2q =
    selectedExp?.two_qubit_gates ?? readSummaryNumber(selectedExp?.summary, "two_qubit_gates");
  const expGateTotal =
    selectedExp?.total_gates ?? readSummaryNumber(selectedExp?.summary, "total_gates");
  const expLogicalDepth = readSummaryNumber(selectedExp?.summary, "circuit_depth");
  const expRoutedDepth =
    selectedExp?.routed_coupling_depth ?? readSummaryNumber(selectedExp?.summary, "routed_coupling_depth");
  const expRouted2q =
    selectedExp?.routed_two_qubit_gates ?? readSummaryNumber(selectedExp?.summary, "routed_two_qubit_gates");
  const expRoutedSwaps =
    selectedExp?.routed_swap_gates ?? readSummaryNumber(selectedExp?.summary, "routed_swap_gates");
  const expGateCounts =
    (selectedExp?.gate_counts && Object.keys(selectedExp.gate_counts).length > 0
      ? selectedExp.gate_counts
      : ((selectedExp?.summary?.gate_counts as Record<string, number> | undefined) ?? {}));
  const expIdealVsNoisy =
    (selectedExp?.ideal_vs_noisy as IdealVsNoisySummary | null | undefined) ??
    ((selectedExp?.summary?.ideal_vs_noisy as IdealVsNoisySummary | undefined) ?? null);

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3 rounded-md border border-[#FFB454]/45 bg-[#FFB454]/10 px-4 py-3 text-xs text-[#FFD18C]">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
        <div>
          <p className="font-semibold text-[#FFE0AF]">Experimental Research Module — Classical Simulator Only</p>
          <p className="mt-0.5">{disclaimerText}</p>
        </div>
      </div>

      {err ? (
        <div role="alert" className="rounded-md border border-[#FFB454]/60 bg-[#FFB454]/15 px-3 py-2 text-xs text-[#FFD18C]">
          {err}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <GlassPanel className="p-5 lg:col-span-4 space-y-4">
          <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            <span>REDUCED QUBO + QAOA CONFIGURATOR</span>
          </p>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Villages (2–10)</span>
              <input
                type="number"
                min={2}
                max={10}
                value={nVillages}
                onChange={(e) => setNVillages(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Levels (2–4)</span>
              <input
                type="number"
                min={2}
                max={4}
                value={nLevels}
                onChange={(e) => setNLevels(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Periods (1–2)</span>
              <input
                type="number"
                min={1}
                max={2}
                value={nPeriods}
                onChange={(e) => setNPeriods(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">QAOA Depth (p)</span>
              <input
                type="number"
                min={1}
                max={4}
                value={pDepth}
                onChange={(e) => setPDepth(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Optimizer</span>
              <select
                value={optimizerName}
                onChange={(e) => setOptimizerName(e.target.value as "COBYLA" | "SPSA")}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
              >
                <option value="COBYLA">COBYLA</option>
                <option value="SPSA">SPSA</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Execution Mode</span>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value as "statevector" | "shots" | "ibm_qpu")}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
              >
                <option value="statevector">Statevector (Simulator)</option>
                <option value="shots">Aer Shots (Simulator)</option>
                <option value="ibm_qpu" disabled={!hardwareStatus?.enabled}>
                  {hardwareStatus?.enabled
                    ? `IBM QPU (${hardwareStatus.backend_name})`
                    : "IBM QPU (Disabled in env)"}
                </option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Shots</span>
              <input
                type="number"
                min={64}
                max={2048}
                step={64}
                value={shots}
                onChange={(e) => setShots(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Supply Budget Ratio (0.2–1.0)</span>
              <input
                type="number"
                min={0.2}
                max={1.0}
                step={0.04}
                value={supplyRatio}
                onChange={(e) => setSupplyRatio(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Fairness Weight (λ_fair)</span>
              <input
                type="number"
                min={0}
                max={5}
                step={0.05}
                value={fairnessWeight}
                onChange={(e) => setFairnessWeight(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Random Seed</span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
          </div>

          <div className="space-y-1.5">
            {hardwareStatus ? (
              <p
                className={`rounded border px-2.5 py-1.5 font-mono-tech text-[10px] ${
                  hardwareStatus.enabled
                    ? "border-[#7BD389]/40 bg-[#7BD389]/10 text-[#9FE4AA]"
                    : "border-[#8FD6E8]/20 bg-[#04121F]/70 text-[#9BB4C7]"
                }`}
              >
                {hardwareStatus.enabled
                  ? `IBM QPU Ready: ${hardwareStatus.backend_name} (<= ${hardwareStatus.max_hardware_qubits} qubits · single SamplerV2 job after local warm-start)`
                  : hardwareStatus.message}
              </p>
            ) : null}
            {mode !== "ibm_qpu" ? (
              <label className="flex items-center gap-2 text-xs text-[#D3E6F2]">
                <input
                  type="checkbox"
                  checked={noiseEnabled}
                  onChange={(e) => setNoiseEnabled(e.target.checked)}
                  className="rounded border-[#8FD6E8]/40 bg-[#04121F]"
                />
                <span>Enable depolarizing Aer gate noise model</span>
              </label>
            ) : (
              <p className="font-mono-tech text-[10px] text-[#FFB454]">
                Physical IBM QPU selected: runs one queued hardware SamplerV2 job using local warm-started angles.
              </p>
            )}
            <label className="flex items-center gap-2 text-xs text-[#D3E6F2]">
              <input
                type="checkbox"
                checked={compareNoisy}
                onChange={(e) => setCompareNoisy(e.target.checked)}
                className="rounded border-[#8FD6E8]/40 bg-[#04121F]"
              />
              <span>
                {mode === "ibm_qpu"
                  ? "Compare Ideal Simulator vs. Live IBM QPU"
                  : "Run side-by-side Ideal vs. Noisy comparison"}
              </span>
            </label>
          </div>

          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="button" variant="outline" size="sm" onClick={handlePreview} disabled={busy}>
              Preview QUBO Matrix
            </Button>
            <Button type="button" size="sm" onClick={() => void handleRunQaoa(false)} disabled={busy}>
              {busy
                ? mode === "ibm_qpu"
                  ? "Running on IBM QPU..."
                  : "Simulating..."
                : mode === "ibm_qpu"
                  ? `Run on ${hardwareStatus?.backend_name ?? "IBM QPU"}`
                  : "Run QAOA Experiment"}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void handleRunQaoa(true)}
              disabled={busy}
            >
              {mode === "ibm_qpu" ? "Compare Ideal vs. QPU" : "Compare Ideal vs. Noisy"}
            </Button>
          </div>

          {preview ? (
            <div className="rounded-md border border-[#8FD6E8]/20 bg-[#04121F]/80 p-3 font-mono-tech text-[11px] text-[#A5BED0] space-y-1">
              <p className="text-[#ECF6FA]">
                Total Qubits: <span className="text-[#2DE2E6]">{preview.total_qubits}</span> /{" "}
                {preview.max_qaoa_qubits} limit ({preview.n_alloc_qubits} alloc + {preview.n_slack_qubits} slack)
              </p>
              <p>
                Density: {(preview.qubo_density * 100).toFixed(1)}% · Est. time: {preview.estimated_sim_seconds}s
              </p>
              {preview.estimated_total_gates ? (
                <p className="text-[#D3E6F2]">
                  QAOA (p={pDepth}): {preview.estimated_single_qubit_gates ?? 0} 1Q +{" "}
                  {preview.estimated_two_qubit_gates ?? 0} 2Q gates · Heavy-hex depth{" "}
                  {preview.estimated_routed_coupling_depth ?? 0} ({preview.estimated_routed_swap_gates ?? 0} SWAPs)
                </p>
              ) : null}
              <p className="text-[#FFB454]">{preview.hardware_notice}</p>
            </div>
          ) : null}

          {experiments.length > 0 ? (
            <div className="space-y-1.5 pt-2">
              <p className="font-mono-tech text-[11px] uppercase text-[#8FD6E8]">Saved Experiments</p>
              <div className="max-h-40 space-y-1 overflow-auto">
                {experiments.map((ex) => (
                  <button
                    key={ex.id}
                    type="button"
                    onClick={() => setSelectedExp(ex)}
                    className={`w-full rounded border px-2.5 py-1.5 text-left text-xs transition ${
                      selectedExp?.id === ex.id
                        ? "border-[#2DE2E6] bg-[#2DE2E6]/10 text-[#ECF6FA]"
                        : "border-[#8FD6E8]/15 bg-[#04121F] text-[#9BB4C7] hover:border-[#2DE2E6]/40"
                    }`}
                  >
                    <p className="truncate font-medium">{ex.title}</p>
                    <p className="font-mono-tech text-[10px] text-[#7BD389]">
                      {ex.hardware_job_status && ex.hardware_job_status !== "DONE"
                        ? `${ex.n_qubits}q · ${ex.execution_backend ?? "ibm_qpu"} · ${ex.hardware_job_status}`
                        : `${ex.n_qubits}q · Gap ${ex.optimality_gap_pct.toFixed(2)}% · Repair ${(ex.raw_feasibility_rate * 100).toFixed(0)}%→${(ex.repaired_feasibility_rate * 100).toFixed(0)}%`}
                    </p>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </GlassPanel>

        <div className="space-y-5 lg:col-span-8">
          {selectedExp ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <GlassPanel className="p-3.5">
                  <p className="font-mono-tech text-[10px] uppercase text-[#8FD6E8]">MILP Exact Optimum</p>
                  <p className="mt-1 font-display text-xl text-[#7BD389]">
                    {selectedExp.milp_objective.toFixed(4)}
                  </p>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    Brute-Force QUBO: {selectedExp.brute_force_objective?.toFixed(4) ?? "N/A"}
                  </p>
                </GlassPanel>
                <GlassPanel className="p-3.5">
                  <p className="font-mono-tech text-[10px] uppercase text-[#8FD6E8]">QAOA Simulator</p>
                  <p className="mt-1 font-display text-xl text-[#2DE2E6]">
                    {selectedExp.qaoa_best_objective.toFixed(4)}
                  </p>
                  <p className="font-mono-tech text-[10px] text-[#FFB454]">
                    Gap vs MILP: {selectedExp.optimality_gap_pct >= 0 ? "+" : ""}
                    {selectedExp.optimality_gap_pct.toFixed(2)}%
                  </p>
                </GlassPanel>
                <GlassPanel className="p-3.5">
                  <p className="font-mono-tech text-[10px] uppercase text-[#8FD6E8]">SA & Greedy</p>
                  <p className="mt-1 font-mono-tech text-sm text-[#ECF6FA]">
                    SA: {selectedExp.sa_objective?.toFixed(4) ?? "—"}
                  </p>
                  <p className="font-mono-tech text-xs text-[#9BB4C7]">
                    Greedy: {selectedExp.greedy_objective?.toFixed(4) ?? "—"}
                  </p>
                </GlassPanel>
                <GlassPanel className="p-3.5">
                  <p className="font-mono-tech text-[10px] uppercase text-[#8FD6E8]">Feasibility Repair</p>
                  <p className="mt-1 font-display text-xl text-[#ECF6FA]">
                    {(selectedExp.raw_feasibility_rate * 100).toFixed(1)}% →{" "}
                    <span className="text-[#7BD389]">
                      {(selectedExp.repaired_feasibility_rate * 100).toFixed(0)}%
                    </span>
                  </p>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {selectedExp.n_qubits} qubits · p={selectedExp.p_depth}
                  </p>
                </GlassPanel>
              </div>

              {selectedExp.summary?.honest_conclusion ? (
                <GlassPanel className="p-4 text-xs text-[#D3E6F2] space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono-tech text-[10px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded border border-[#2DE2E6]/40 bg-[#04121F] px-2 py-0.5 text-[#2DE2E6]">
                        Backend: {selectedExp.execution_backend ?? "statevector_simulator"}
                      </span>
                      {selectedExp.hardware_job_id ? (
                        <span className="rounded border border-[#7BD389]/40 bg-[#7BD389]/10 px-2 py-0.5 text-[#9FE4AA]">
                          IBM Job ID: {selectedExp.hardware_job_id}
                        </span>
                      ) : null}
                      {selectedExp.hardware_job_status ? (
                        <span
                          className={`rounded border px-2 py-0.5 ${
                            selectedExp.hardware_job_status === "DONE"
                              ? "border-[#7BD389]/45 bg-[#7BD389]/15 text-[#9FE4AA]"
                              : selectedExp.hardware_job_status === "ERROR" ||
                                  selectedExp.hardware_job_status === "CANCELLED"
                                ? "border-red-400/50 bg-red-500/15 text-red-200"
                                : "border-[#FFB454]/50 bg-[#FFB454]/15 text-[#FFD18C]"
                          }`}
                        >
                          QPU Status: {selectedExp.hardware_job_status}
                        </span>
                      ) : null}
                    </div>
                    {selectedExp.hardware_job_id && selectedExp.hardware_job_status !== "DONE" ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {activePendingQpuId ? (
                          <span className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-0.5 font-mono-tech text-[10px] text-[#8FD6E8]">
                            Queued {Math.floor(elapsedQueueSec / 60)}m {String(elapsedQueueSec % 60).padStart(2, "0")}s · Next check in {pollCountdownSec}s
                          </span>
                        ) : null}
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={refreshBusy}
                          onClick={() => void handleRefreshQpu(selectedExp.id)}
                        >
                          {refreshBusy ? "Checking IBM Queue..." : "Refresh IBM QPU Result"}
                        </Button>
                      </div>
                    ) : null}
                  </div>
                  <p>
                    <span className="font-mono-tech uppercase text-[#2DE2E6]">Experiment Conclusion: </span>
                    {String(selectedExp.summary.honest_conclusion)}
                  </p>
                </GlassPanel>
              ) : null}

              {expGateTotal !== null ? (
                <GlassPanel className="p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#2DE2E6]">
                      CIRCUIT GATE PROFILE & HEAVY-HEX TOPOLOGY CHECK
                    </p>
                    <span className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                      {selectedExp.execution_backend?.startsWith("ibm_qpu:")
                        ? `Live QPU ISA Route (${selectedExp.execution_backend})`
                        : "Basis: rz, sx, x, cx · Heavy-Hex Level-3 Estimate"}
                    </span>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 font-mono-tech text-xs">
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="text-[10px] uppercase text-[#8FD6E8]">Logical Depth</p>
                      <p className="mt-1 text-base text-[#ECF6FA]">{expLogicalDepth ?? "—"}</p>
                    </div>
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="text-[10px] uppercase text-[#8FD6E8]">1Q / 2Q Native Gates</p>
                      <p className="mt-1 text-base text-[#2DE2E6]">
                        {expGate1q ?? "—"} <span className="text-[#9BB4C7]">/</span>{" "}
                        <span className="text-[#FFB454]">{expGate2q ?? "—"}</span>
                      </p>
                    </div>
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="text-[10px] uppercase text-[#8FD6E8]">Heavy-Hex Routed Depth</p>
                      <p className="mt-1 text-base text-[#ECF6FA]">{expRoutedDepth ?? "—"}</p>
                    </div>
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="text-[10px] uppercase text-[#8FD6E8]">SWAP Overhead / CX</p>
                      <p className="mt-1 text-base text-[#FFB454]">
                        {expRoutedSwaps ?? "—"} SWAPs ({expRouted2q ?? "—"} CX)
                      </p>
                    </div>
                  </div>
                  {Object.keys(expGateCounts).length > 0 ? (
                    <div className="flex flex-wrap gap-1.5 font-mono-tech text-[11px] text-[#A5BED0]">
                      {Object.entries(expGateCounts).map(([opName, count]) => (
                        <span
                          key={opName}
                          className="rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-0.5"
                        >
                          {opName}: {count}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </GlassPanel>
              ) : null}

              {expIdealVsNoisy ? (
                <GlassPanel className="p-4 space-y-3 border-[#FFB454]/30">
                  <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#FFB454]">
                    {expIdealVsNoisy.noisy_mode?.startsWith("ibm_qpu:")
                      ? `IDEAL STATEVECTOR VS. LIVE IBM QPU (${expIdealVsNoisy.noisy_mode})`
                      : `IDEAL STATEVECTOR VS. NOISY AER COMPARISON (1Q ${((expIdealVsNoisy.noise_model_1q_depolarizing ?? 0.008) * 100).toFixed(1)}% · 2Q ${((expIdealVsNoisy.noise_model_2q_depolarizing ?? 0.025) * 100).toFixed(1)}% DEPOLARIZING)`}
                  </p>
                  <div className="grid gap-3 md:grid-cols-3 font-mono-tech text-xs">
                    <div className="rounded border border-[#7BD389]/25 bg-[#04121F]/80 p-3 space-y-1">
                      <p className="text-[10px] uppercase text-[#7BD389]">Ideal Statevector</p>
                      <p className="text-[#ECF6FA]">
                        Best Obj: {expIdealVsNoisy.ideal_best_objective?.toFixed(4) ?? "—"} (gap{" "}
                        {expIdealVsNoisy.ideal_optimality_gap_pct?.toFixed(2) ?? "—"}%)
                      </p>
                      <p className="text-[#9BB4C7]">
                        Mean ⟨H⟩: {expIdealVsNoisy.ideal_mean_qubo_energy?.toFixed(2) ?? "—"}
                      </p>
                      <p className="text-[#9BB4C7]">
                        Raw Feasible:{" "}
                        {expIdealVsNoisy.ideal_raw_feasibility_rate !== undefined
                          ? `${(expIdealVsNoisy.ideal_raw_feasibility_rate * 100).toFixed(1)}%`
                          : "—"}
                      </p>
                      <p className="text-[10px] text-[#8FD6E8]">
                        Top: {expIdealVsNoisy.ideal_top_bitstring || "—"} (
                        {expIdealVsNoisy.ideal_top_probability !== undefined
                          ? `${(expIdealVsNoisy.ideal_top_probability * 100).toFixed(1)}%`
                          : "—"}
                        )
                      </p>
                    </div>
                    <div className="rounded border border-[#FFB454]/25 bg-[#04121F]/80 p-3 space-y-1">
                      <p className="text-[10px] uppercase text-[#FFB454]">
                        Noisy Aer ({expIdealVsNoisy.noisy_shots ?? 512} shots)
                      </p>
                      <p className="text-[#ECF6FA]">
                        Best Obj: {expIdealVsNoisy.noisy_best_objective?.toFixed(4) ?? "—"} (gap{" "}
                        {expIdealVsNoisy.noisy_optimality_gap_pct?.toFixed(2) ?? "—"}%)
                      </p>
                      <p className="text-[#9BB4C7]">
                        Mean ⟨H⟩: {expIdealVsNoisy.noisy_mean_qubo_energy?.toFixed(2) ?? "—"}
                      </p>
                      <p className="text-[#9BB4C7]">
                        Raw Feasible:{" "}
                        {expIdealVsNoisy.noisy_raw_feasibility_rate !== undefined
                          ? `${(expIdealVsNoisy.noisy_raw_feasibility_rate * 100).toFixed(1)}%`
                          : "—"}
                      </p>
                      <p className="text-[10px] text-[#8FD6E8]">
                        Top: {expIdealVsNoisy.noisy_top_bitstring || "—"} (
                        {expIdealVsNoisy.noisy_top_probability !== undefined
                          ? `${(expIdealVsNoisy.noisy_top_probability * 100).toFixed(1)}%`
                          : "—"}
                        )
                      </p>
                    </div>
                    <div className="rounded border border-[#8FD6E8]/25 bg-[#04121F]/80 p-3 space-y-1">
                      <p className="text-[10px] uppercase text-[#2DE2E6]">Noise Impact Delta</p>
                      <p className="text-[#ECF6FA]">
                        Gap Delta:{" "}
                        {(expIdealVsNoisy.gap_degradation_pct ?? 0) >= 0 ? "+" : ""}
                        {expIdealVsNoisy.gap_degradation_pct?.toFixed(2) ?? "0.00"}%
                      </p>
                      <p className="text-[#FFB454]">
                        Energy Shift:{" "}
                        {(expIdealVsNoisy.mean_energy_shift ?? 0) >= 0 ? "+" : ""}
                        {expIdealVsNoisy.mean_energy_shift?.toFixed(2) ?? "0.00"}
                      </p>
                      <p className="text-[#9BB4C7]">
                        Raw Feas Drop:{" "}
                        {expIdealVsNoisy.feasibility_drop_pct !== undefined
                          ? `${expIdealVsNoisy.feasibility_drop_pct.toFixed(1)} pts`
                          : "—"}
                      </p>
                      <p className="text-[10px] text-[#7BD389]">
                        Post-Repair Feasible:{" "}
                        {expIdealVsNoisy.noisy_repaired_feasibility_rate !== undefined
                          ? `${(expIdealVsNoisy.noisy_repaired_feasibility_rate * 100).toFixed(0)}%`
                          : "—"}
                      </p>
                    </div>
                  </div>
                </GlassPanel>
              ) : null}

              <div className="grid gap-5 lg:grid-cols-2">
                <GlassPanel className="p-4">
                  <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#2DE2E6]">
                    QAOA VARIATIONAL CONVERGENCE
                  </p>
                  <div className="mt-3 h-52 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={selectedExp.convergence_history} margin={{ top: 8, right: 12, left: -12, bottom: 5 }}>
                        <CartesianGrid stroke="rgba(143,214,232,0.1)" vertical={false} />
                        <XAxis dataKey="eval" stroke="#9BB4C7" tick={{ fontSize: 10 }} />
                        <YAxis stroke="#9BB4C7" tick={{ fontSize: 10 }} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#071A2C",
                            borderColor: "rgba(45,226,230,0.3)",
                            color: "#ECF6FA",
                            fontSize: "12px",
                          }}
                        />
                        <Line type="monotone" dataKey="energy" stroke="#2DE2E6" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </GlassPanel>

                <GlassPanel className="p-4">
                  <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.14em] text-[#7BD389]">
                    <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>QUBO COUPLING MATRIX HEATMAP ({qMatrix.length}×{qMatrix.length})</span>
                  </p>
                  {qMatrix.length > 0 ? (
                    <div className="mt-3 flex justify-center overflow-auto">
                      <svg
                        viewBox={`0 0 ${qMatrix.length * 18} ${qMatrix.length * 18}`}
                        className="h-48 w-48 rounded border border-[#8FD6E8]/20 bg-[#04121F]"
                        role="img"
                        aria-label="QUBO coupling matrix heatmap"
                      >
                        {qMatrix.map((row, i) =>
                          row.map((val, j) => {
                            const mag = Math.min(1, Math.abs(val) / 25.0);
                            const fill =
                              Math.abs(val) < 1e-4
                                ? "#071A2C"
                                : val > 0
                                  ? `rgba(255, 180, 84, ${0.25 + mag * 0.75})`
                                  : `rgba(45, 226, 230, ${0.25 + mag * 0.75})`;
                            return (
                              <rect
                                key={`${i}-${j}`}
                                x={j * 18}
                                y={i * 18}
                                width={17}
                                height={17}
                                fill={fill}
                              >
                                <title>{`Q[${i},${j}] = ${val.toFixed(2)}`}</title>
                              </rect>
                            );
                          })
                        )}
                      </svg>
                    </div>
                  ) : (
                    <p className="mt-3 text-xs text-[#9BB4C7]">Preview or run a QUBO experiment to inspect matrix.</p>
                  )}
                </GlassPanel>
              </div>

              <GlassPanel className="p-4">
                <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#8FD6E8]">
                  TOP SAMPLED BITSTRINGS & REPAIR AUDIT
                </p>
                <div className="mt-2.5 max-h-52 overflow-auto rounded border border-[#8FD6E8]/15">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[10px] uppercase text-[#8FD6E8]">
                      <tr>
                        <th className="px-3 py-1.5">Bitstring</th>
                        <th className="px-3 py-1.5 text-right">Prob</th>
                        <th className="px-3 py-1.5">Raw Feasible</th>
                        <th className="px-3 py-1.5">Post-Repair</th>
                        <th className="px-3 py-1.5 text-right">Objective</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#8FD6E8]/10 font-mono-tech text-[11px] text-[#D3E6F2]">
                      {selectedExp.bitstring_histogram.map((b, idx) => (
                        <tr key={idx}>
                          <td className="px-3 py-1.5 text-[#ECF6FA]">{String(b.bitstring)}</td>
                          <td className="px-3 py-1.5 text-right">{(Number(b.probability) * 100).toFixed(2)}%</td>
                          <td className="px-3 py-1.5">
                            <span className={b.raw_feasible ? "text-[#7BD389]" : "text-[#FFB454]"}>
                              {b.raw_feasible ? "Valid" : "Infeasible"}
                            </span>
                          </td>
                          <td className="px-3 py-1.5 text-[#7BD389]">
                            {b.repaired_feasible ? "Repaired OK" : "Invalid"}
                          </td>
                          <td className="px-3 py-1.5 text-right text-[#2DE2E6]">
                            {Number(b.objective).toFixed(4)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassPanel>
            </>
          ) : (
            <GlassPanel className="p-8 text-center text-xs text-[#9BB4C7]">
              No quantum experiment selected yet. Click &quot;Run QAOA Experiment&quot; to simulate on Qiskit and compare against exact HiGHS MILP.
            </GlassPanel>
          )}
        </div>
      </div>
    </div>
  );
}
