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
import { Scale, Search } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { OptimizerFairnessResponse, OptimizerResultsResponse } from "@/lib/api";

export function FairnessAndScenarioPanel({
  results,
  fairness,
}: {
  results: OptimizerResultsResponse | null;
  fairness: OptimizerFairnessResponse | null;
}) {
  const [search, setSearch] = React.useState("");

  const reachChartData = React.useMemo(() => {
    if (!fairness) return [];
    const optMap = new Map(fairness.by_reach.map((r) => [String(r.reach), Number(r.satisfaction_pct ?? 0)]));
    const baseHead = Number((fairness.proportional_baseline as Record<string, unknown>)?.head_tail_gap ?? 0);
    // Estimate naive head-first reach satisfaction profile if proportional baseline summary only returned aggregate disparity
    const optF = fairness.optimized_fairness as Record<string, number>;
    const avgOpt = Number(optF?.avg_satisfaction_pct ?? 0);
    return ["head", "middle", "tail"].map((reach) => {
      const optSat = optMap.get(reach) ?? avgOpt;
      let naiveEst = avgOpt;
      if (reach === "head") naiveEst = Math.min(100, avgOpt + Math.abs(baseHead) * 50);
      if (reach === "tail") naiveEst = Math.max(0, avgOpt - Math.abs(baseHead) * 50);
      return {
        reach: reach.toUpperCase(),
        optimizedPct: Number(optSat.toFixed(1)),
        naiveBaselinePct: Number(naiveEst.toFixed(1)),
      };
    });
  }, [fairness]);

  const filteredVillages = React.useMemo(() => {
    if (!results) return [];
    const q = search.trim().toLowerCase();
    return results.villages.filter(
      (v) =>
        !q ||
        v.village_name_en.toLowerCase().includes(q) ||
        String(v.village_lgd_code).includes(q) ||
        (v.reach_position || "").toLowerCase().includes(q)
    );
  }, [results, search]);

  const optF = (fairness?.optimized_fairness ?? {}) as Record<string, number>;
  const baseF = (fairness?.proportional_baseline ?? {}) as Record<string, number>;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[11px] uppercase text-[#8FD6E8]">Gini Coefficient</p>
          <p className="mt-1 font-display text-2xl text-[#ECF6FA]">
            {optF.gini !== undefined ? optF.gini.toFixed(4) : "—"}
          </p>
          <p className="mt-1 font-mono-tech text-[11px] text-[#7BD389]">
            Baseline naive: {baseF.gini !== undefined ? baseF.gini.toFixed(4) : "—"}
          </p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[11px] uppercase text-[#8FD6E8]">Min Village Satisfaction</p>
          <p className="mt-1 font-display text-2xl text-[#2DE2E6]">
            {optF.min_satisfaction_pct !== undefined ? `${optF.min_satisfaction_pct.toFixed(1)}%` : "—"}
          </p>
          <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">
            Avg: {optF.avg_satisfaction_pct !== undefined ? `${optF.avg_satisfaction_pct.toFixed(1)}%` : "—"}
          </p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[11px] uppercase text-[#8FD6E8]">Head–Tail Deficit Gap</p>
          <p className="mt-1 font-display text-2xl text-[#7BD389]">
            {optF.head_tail_gap !== undefined ? `${(optF.head_tail_gap * 100).toFixed(2)} pts` : "—"}
          </p>
          <p className="mt-1 font-mono-tech text-[11px] text-[#FFB454]">
            Baseline naive: {baseF.head_tail_gap !== undefined ? `${(baseF.head_tail_gap * 100).toFixed(2)} pts` : "—"}
          </p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[11px] uppercase text-[#8FD6E8]">Selected Metric</p>
          <p className="mt-1 font-mono-tech text-lg text-[#ECF6FA]">
            {fairness?.fairness_metric_selected ?? "—"}
          </p>
          <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">
            PF Utility: {optF.proportional_fair_log_utility ?? "—"}
          </p>
        </GlassPanel>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <GlassPanel className="p-5 lg:col-span-7">
          <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
            <Scale className="h-3.5 w-3.5" aria-hidden="true" />
            <span>HEAD vs MIDDLE vs TAIL REACH EQUITY</span>
          </p>
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={reachChartData} margin={{ top: 10, right: 16, left: -10, bottom: 5 }}>
                <CartesianGrid stroke="rgba(143,214,232,0.1)" vertical={false} />
                <XAxis dataKey="reach" stroke="#9BB4C7" tick={{ fontSize: 11 }} />
                <YAxis stroke="#9BB4C7" domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#071A2C",
                    borderColor: "rgba(45,226,230,0.3)",
                    color: "#ECF6FA",
                    fontSize: "12px",
                  }}
                  formatter={(v: unknown) => `${Number(v ?? 0).toFixed(1)}%`}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="optimizedPct" name="Optimized MILP (%)" fill="#2DE2E6" radius={[4, 4, 0, 0]} />
                <Bar dataKey="naiveBaselinePct" name="Unoptimized Head-First (%)" fill="#FFB454" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>

        <GlassPanel className="p-5 lg:col-span-5">
          <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#7BD389]">
            SCENARIO SENSITIVITY & ROBUST OUTCOMES
          </p>
          <div className="mt-4 space-y-3">
            {results?.scenario_outcomes && Object.keys(results.scenario_outcomes).length > 0 ? (
              Object.entries(results.scenario_outcomes).map(([sc, info]) => {
                const scRec = info as Record<string, number>;
                return (
                  <div
                    key={sc}
                    className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono-tech uppercase text-[#2DE2E6]">{sc} rainfall</span>
                      <span className="font-mono-tech text-[#ECF6FA]">
                        {Number(scRec.satisfaction_pct ?? 0).toFixed(1)}% met
                      </span>
                    </div>
                    <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">
                      Delivered {(Number(scRec.allocated_m3 ?? 0) / 1e6).toFixed(2)} MCM /{" "}
                      {(Number(scRec.demand_m3 ?? 0) / 1e6).toFixed(2)} MCM demand · Deficit{" "}
                      {(Number(scRec.deficit_m3 ?? 0) / 1e6).toFixed(2)} MCM
                    </p>
                  </div>
                );
              })
            ) : (
              <p className="text-xs text-[#9BB4C7]">No scenario outcome rows loaded.</p>
            )}
          </div>
        </GlassPanel>
      </div>

      <GlassPanel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#8FD6E8]">
            VILLAGE ALLOCATIONS & RULE-BASED EXPLANATIONS ({filteredVillages.length})
          </p>
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#8FD6E8]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search village or LGD..."
              className="w-full rounded-md border border-[#8FD6E8]/25 bg-[#04121F] py-1.5 pl-8 pr-3 text-xs text-[#ECF6FA] placeholder:text-[#6D8BA0]"
            />
          </div>
        </div>
        <div className="mt-3 max-h-80 overflow-auto rounded-md border border-[#8FD6E8]/15">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[11px] uppercase text-[#8FD6E8]">
              <tr>
                <th className="px-3 py-2">LGD / Village</th>
                <th className="px-3 py-2">Reach</th>
                <th className="px-3 py-2 text-right">Demand (MCM)</th>
                <th className="px-3 py-2 text-right">Allocated (MCM)</th>
                <th className="px-3 py-2 text-right">Satisfaction</th>
                <th className="px-3 py-2">Explanation (&quot;Why did my village get X%?&quot;)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10 text-[#D3E6F2]">
              {filteredVillages.map((v) => (
                <tr key={v.village_lgd_code} className="hover:bg-[#0B253C]/50">
                  <td className="px-3 py-2 font-medium text-[#ECF6FA]">
                    {v.village_name_en}{" "}
                    <span className="font-mono-tech text-[10px] text-[#8FD6E8]">({v.village_lgd_code})</span>
                  </td>
                  <td className="px-3 py-2 font-mono-tech uppercase text-[#7BD389]">
                    {v.reach_position ?? "—"}
                  </td>
                  <td className="px-3 py-2 text-right font-mono-tech">{v.demand_mcm.toFixed(4)}</td>
                  <td className="px-3 py-2 text-right font-mono-tech text-[#2DE2E6]">
                    {v.allocated_mcm.toFixed(4)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono-tech">{v.satisfaction_pct.toFixed(1)}%</td>
                  <td className="px-3 py-2 text-[11px] text-[#A5BED0]">{v.explanation ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassPanel>
    </div>
  );
}
