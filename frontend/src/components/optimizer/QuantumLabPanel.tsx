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
  type QuboPreviewResponse,
} from "@/lib/api";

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
  const [optimizerName, setOptimizerName] = React.useState<"COBYLA" | "SPSA">("COBYLA");
  const [mode, setMode] = React.useState<"statevector" | "shots">("statevector");
  const [shots, setShots] = React.useState(512);
  const [noiseEnabled, setNoiseEnabled] = React.useState(false);
  const [seed, setSeed] = React.useState(42);
  const [preview, setPreview] = React.useState<QuboPreviewResponse | null>(null);
  const [selectedExp, setSelectedExp] = React.useState<QuantumExperimentItem | null>(
    experiments[0] ?? null
  );
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!selectedExp && experiments.length > 0) {
      setSelectedExp(experiments[0]);
    }
  }, [experiments, selectedExp]);

  async function handlePreview() {
    setBusy(true);
    setErr(null);
    try {
      const res = await apiClient.previewQubo({
        district_lgd: districtLgd,
        n_villages: nVillages,
        n_levels: nLevels,
        n_periods: nPeriods,
        supply_ratio: 0.72,
        fairness_weight: 0.45,
        loss_weight: 0.08,
      });
      setPreview(res);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to preview QUBO matrix.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRunQaoa() {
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
        seed,
      });
      setSelectedExp(exp);
      await onExperimentCreated();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "QAOA simulator run failed.");
    } finally {
      setBusy(false);
    }
  }

  const qMatrix = preview?.qubo_matrix ?? selectedExp?.qubo_matrix ?? [];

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
              <span className="text-[#9BB4C7]">Simulator Mode</span>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value as "statevector" | "shots")}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
              >
                <option value="statevector">Statevector</option>
                <option value="shots">Aer Shots</option>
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
              <span className="text-[#9BB4C7]">Random Seed</span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
              />
            </label>
          </div>

          <label className="flex items-center gap-2 text-xs text-[#D3E6F2]">
            <input
              type="checkbox"
              checked={noiseEnabled}
              onChange={(e) => setNoiseEnabled(e.target.checked)}
              className="rounded border-[#8FD6E8]/40 bg-[#04121F]"
            />
            <span>Enable depolarizing Aer gate noise model</span>
          </label>

          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="button" variant="outline" size="sm" onClick={handlePreview} disabled={busy}>
              Preview QUBO Matrix
            </Button>
            <Button type="button" size="sm" onClick={handleRunQaoa} disabled={busy}>
              {busy ? "Simulating..." : "Run QAOA Experiment"}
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
                      {ex.n_qubits}q · Gap {ex.optimality_gap_pct.toFixed(2)}% · Repair{" "}
                      {(ex.raw_feasibility_rate * 100).toFixed(0)}%→{(ex.repaired_feasibility_rate * 100).toFixed(0)}%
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
                <GlassPanel className="p-4 text-xs text-[#D3E6F2]">
                  <span className="font-mono-tech uppercase text-[#2DE2E6]">Experiment Conclusion: </span>
                  {String(selectedExp.summary.honest_conclusion)}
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
