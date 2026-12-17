"use client";

import * as React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3, Download, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { ApiError, apiClient, type BenchmarkSuiteResponse } from "@/lib/api";

export function BenchmarkPanel({
  initialRows,
  onSuiteCompleted,
}: {
  initialRows: Array<Record<string, unknown>>;
  onSuiteCompleted: () => Promise<void>;
}) {
  const [pDepth, setPDepth] = React.useState(1);
  const [suiteRes, setSuiteRes] = React.useState<BenchmarkSuiteResponse | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);

  const rows = suiteRes?.rows ?? initialRows;
  const activeSuiteId =
    suiteRes?.suite_id ??
    (initialRows[0]?.suite_id ? String(initialRows[0].suite_id) : undefined);

  const chartData = React.useMemo(() => {
    const bySize = new Map<
      string,
      { label: string; MILP_ms: number; QAOA_ms: number; SA_ms: number; QAOA_gap: number; Greedy_gap: number }
    >();
    rows.forEach((r) => {
      const nq = Number(r.n_qubits ?? 0);
      const label = `${nq} qubits`;
      const cur = bySize.get(label) ?? {
        label,
        MILP_ms: 0,
        QAOA_ms: 0,
        SA_ms: 0,
        QAOA_gap: 0,
        Greedy_gap: 0,
      };
      const name = String(r.solver_name ?? "");
      if (name === "MILP_HiGHS") cur.MILP_ms = Number(r.runtime_ms ?? 0);
      else if (name.startsWith("QAOA")) {
        cur.QAOA_ms = Number(r.runtime_ms ?? 0);
        cur.QAOA_gap = Number(r.optimality_gap_pct ?? 0);
      } else if (name === "Simulated_Annealing") cur.SA_ms = Number(r.runtime_ms ?? 0);
      else if (name.startsWith("Greedy")) cur.Greedy_gap = Number(r.optimality_gap_pct ?? 0);
      bySize.set(label, cur);
    });
    return Array.from(bySize.values());
  }, [rows]);

  async function handleRunSweep() {
    setBusy(true);
    setErr(null);
    try {
      const res = await apiClient.runBenchmarks({
        sizes: [
          [3, 2, 1],
          [4, 2, 1],
          [4, 3, 1],
          [5, 2, 1],
        ],
        seeds: [42, 43],
        p_depth: pDepth,
      });
      setSuiteRes(res);
      await onSuiteCompleted();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Benchmark sweep failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCsvDownload() {
    setErr(null);
    try {
      const res = await fetch(apiClient.benchmarkCsvUrl(activeSuiteId), {
        credentials: "include",
      });
      if (!res.ok) throw new Error(`CSV download failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `qwater_benchmarks_${activeSuiteId ?? "all"}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to export CSV.");
    }
  }

  return (
    <div className="space-y-6">
      <GlassPanel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
              <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>MULTI-SOLVER EMPIRICAL BENCHMARK SUITE</span>
            </p>
            <p className="mt-1 text-xs text-[#9BB4C7]">
              Uniformly compares exact HiGHS MILP, Brute-Force QUBO, Simulated Annealing, Greedy, and Qiskit QAOA Simulator across qubit sizes and seeds.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={pDepth}
              onChange={(e) => setPDepth(Number(e.target.value))}
              aria-label="QAOA depth p"
              className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
            >
              <option value={1}>QAOA depth p=1</option>
              <option value={2}>QAOA depth p=2</option>
            </select>
            <Button type="button" size="sm" onClick={handleRunSweep} disabled={busy}>
              <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {busy ? "Running Suite..." : "Run Multi-Size Sweep"}
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={handleCsvDownload}>
              <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Export Benchmark CSV
            </Button>
          </div>
        </div>
        {err ? (
          <div role="alert" className="mt-3 rounded border border-[#FFB454]/60 bg-[#FFB454]/15 px-3 py-2 text-xs text-[#FFD18C]">
            {err}
          </div>
        ) : null}
        {suiteRes?.findings_text ? (
          <div className="mt-3 rounded-md border border-[#2DE2E6]/30 bg-[#04121F]/80 px-3.5 py-2.5 text-xs text-[#D3E6F2]">
            {suiteRes.findings_text}
          </div>
        ) : null}
      </GlassPanel>

      <div className="grid gap-5 lg:grid-cols-2">
        <GlassPanel className="p-5">
          <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#2DE2E6]">
            SOLVER RUNTIME (MS) BY QUBIT DIMENSION
          </p>
          <div className="mt-3 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 12, left: -10, bottom: 5 }}>
                <CartesianGrid stroke="rgba(143,214,232,0.1)" vertical={false} />
                <XAxis dataKey="label" stroke="#9BB4C7" tick={{ fontSize: 11 }} />
                <YAxis stroke="#9BB4C7" tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#071A2C",
                    borderColor: "rgba(45,226,230,0.3)",
                    color: "#ECF6FA",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="MILP_ms" name="HiGHS MILP (ms)" fill="#7BD389" radius={[3, 3, 0, 0]} />
                <Bar dataKey="SA_ms" name="Sim Annealing (ms)" fill="#0FA3B1" radius={[3, 3, 0, 0]} />
                <Bar dataKey="QAOA_ms" name="QAOA Sim (ms)" fill="#FFB454" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>

        <GlassPanel className="p-5">
          <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#FFB454]">
            OPTIMALITY GAP VS GLOBAL MILP OPTIMUM (%)
          </p>
          <div className="mt-3 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 12, left: -10, bottom: 5 }}>
                <CartesianGrid stroke="rgba(143,214,232,0.1)" vertical={false} />
                <XAxis dataKey="label" stroke="#9BB4C7" tick={{ fontSize: 11 }} />
                <YAxis stroke="#9BB4C7" tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#071A2C",
                    borderColor: "rgba(45,226,230,0.3)",
                    color: "#ECF6FA",
                    fontSize: "12px",
                  }}
                  formatter={(v: unknown) => `${Number(v ?? 0).toFixed(2)}%`}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="QAOA_gap" name="QAOA Sim Gap (%)" fill="#2DE2E6" radius={[3, 3, 0, 0]} />
                <Bar dataKey="Greedy_gap" name="Head-First Greedy Gap (%)" fill="#FFB454" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>
      </div>

      <GlassPanel className="p-5">
        <p className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#8FD6E8]">
          BENCHMARK LEDGER ({rows.length} OBSERVATIONS)
        </p>
        <div className="mt-3 max-h-72 overflow-auto rounded-md border border-[#8FD6E8]/15">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[10px] uppercase text-[#8FD6E8]">
              <tr>
                <th className="px-3 py-2">Solver</th>
                <th className="px-3 py-2">Instance</th>
                <th className="px-3 py-2 text-right">Qubits</th>
                <th className="px-3 py-2 text-right">Seed</th>
                <th className="px-3 py-2 text-right">Objective</th>
                <th className="px-3 py-2 text-right">Gap %</th>
                <th className="px-3 py-2 text-right">Raw Feas</th>
                <th className="px-3 py-2 text-right">Runtime</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10 font-mono-tech text-[11px] text-[#D3E6F2]">
              {rows.slice(0, 60).map((r, idx) => (
                <tr key={idx} className="hover:bg-[#0B253C]/50">
                  <td className="px-3 py-1.5 text-[#ECF6FA]">{String(r.solver_name)}</td>
                  <td className="px-3 py-1.5 text-[#9BB4C7]">
                    {String(r.n_villages)}V×{String(r.n_levels)}L×{String(r.n_periods)}T
                  </td>
                  <td className="px-3 py-1.5 text-right">{String(r.n_qubits)}</td>
                  <td className="px-3 py-1.5 text-right">{String(r.seed)}</td>
                  <td className="px-3 py-1.5 text-right text-[#2DE2E6]">{Number(r.objective_value).toFixed(4)}</td>
                  <td className="px-3 py-1.5 text-right text-[#FFB454]">{Number(r.optimality_gap_pct).toFixed(2)}%</td>
                  <td className="px-3 py-1.5 text-right">{(Number(r.feasibility_rate) * 100).toFixed(0)}%</td>
                  <td className="px-3 py-1.5 text-right">{Number(r.runtime_ms).toFixed(2)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassPanel>
    </div>
  );
}
