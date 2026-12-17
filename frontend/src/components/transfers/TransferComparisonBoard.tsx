"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { ArrowRightLeft, CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type {
  BasinImpactMetrics,
  TransferScenarioItem,
  ValueOfTransferSummary,
} from "@/lib/api";
import {
  computeMeanCusecs,
  feasibilityBadgeStyle,
  governanceBadgeStyle,
} from "./transferUtils";

function StatusIcon({ status }: { status: string }) {
  if (status === "feasible") {
    return <CheckCircle2 className="h-3.5 w-3.5 text-[#7BD389]" aria-hidden="true" />;
  }
  if (status === "constraint_not_defined") {
    return <ShieldAlert className="h-3.5 w-3.5 text-[#FFB454]" aria-hidden="true" />;
  }
  return <XCircle className="h-3.5 w-3.5 text-[#FF9B6A]" aria-hidden="true" />;
}

export function TransferComparisonBoard({
  scenarios,
  selectedScenarioId,
  onSelectScenario,
}: {
  scenarios: TransferScenarioItem[];
  selectedScenarioId: string;
  onSelectScenario: (scenarioId: string) => void;
}) {
  const t = useTranslations("transferModule");

  // Always order "no_transfer" baseline first so officials compare every option to Do Nothing
  const ordered = React.useMemo(() => {
    const rank: Record<string, number> = {
      no_transfer: 0,
      conservative: 1,
      moderate: 2,
      recommended: 3,
      user_defined: 4,
    };
    return [...scenarios].sort(
      (a, b) => (rank[a.family_type] ?? 99) - (rank[b.family_type] ?? 99)
    );
  }, [scenarios]);

  const activeScenario =
    ordered.find((s) => s.id === selectedScenarioId) || ordered[0] || null;
  const activeVot = (activeScenario?.value_of_transfer || {}) as ValueOfTransferSummary;

  return (
    <GlassPanel className="space-y-4 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ArrowRightLeft className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
          <h2 className="font-display text-base font-semibold text-[#ECF6FA]">
            {t("comparison.heading")}
          </h2>
        </div>
        <span className="font-mono-tech text-[11px] text-[#9BB4C7]">
          Paired Value of Transfer · Never collapsed to a single score
        </span>
      </div>

      {/* 5-card comparison grid */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-5">
        {ordered.map((sc) => {
          const isBaseline = sc.family_type === "no_transfer";
          const isSelected = sc.id === activeScenario?.id;
          const g = (sc.godavari_impact || {}) as BasinImpactMetrics;
          const k = (sc.krishna_impact || {}) as BasinImpactMetrics;
          const vot = (sc.value_of_transfer || {}) as ValueOfTransferSummary;
          const feas = feasibilityBadgeStyle(sc.feasibility_status);
          const govClass = governanceBadgeStyle(sc.governance_status);
          const flow = computeMeanCusecs(sc);

          return (
            <button
              key={sc.id}
              type="button"
              onClick={() => onSelectScenario(sc.id)}
              aria-pressed={isSelected}
              className={`flex flex-col justify-between rounded-2xl border p-3.5 text-left transition-all ${
                isSelected
                  ? "border-[#2DE2E6] bg-[#0B243B]/95 ring-1 ring-[#2DE2E6]/45"
                  : isBaseline
                  ? "border-[#56B4E9]/45 bg-[#04121F]/85 hover:border-[#2DE2E6]/60"
                  : "border-[#8FD6E8]/20 bg-[#04121F]/70 hover:border-[#8FD6E8]/45"
              }`}
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#9BB4C7]">
                    {isBaseline ? t("comparison.baselineTag") : sc.family_type.replace("_", " ")}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono-tech text-[9px] font-semibold uppercase ${feas.classes}`}
                  >
                    <StatusIcon status={sc.feasibility_status} />
                    <span>
                      {t(`status.${sc.feasibility_status}` as never) ||
                        sc.feasibility_status}
                    </span>
                  </span>
                </div>

                <h3 className="mt-1.5 font-display text-sm font-semibold text-[#ECF6FA]">
                  {sc.title}
                </h3>

                <div className="mt-2.5 flex items-baseline gap-1.5">
                  <span className="font-display text-2xl font-bold text-[#2DE2E6]">
                    {sc.total_transfer_tmc.toFixed(2)}
                  </span>
                  <span className="font-mono-tech text-xs text-[#9BB4C7]">TMC</span>
                  <span className="font-mono-tech text-[11px] text-[#B7CEDA]">
                    ({sc.total_transfer_mcm.toFixed(1)} MCM)
                  </span>
                </div>
                <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                  {flow.cusecs > 0 ? `${Math.round(flow.cusecs).toLocaleString()} cusecs mean` : "0 cusecs"}
                </p>

                {/* Both basins symmetric rows */}
                <div className="mt-3 space-y-1.5 border-t border-[#8FD6E8]/15 pt-2.5 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="text-[#56B4E9]">GDV End Storage:</span>
                    <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                      {Number(g.end_storage_tmc ?? 0).toFixed(2)} TMC
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[#56B4E9]">GDV Carry-Over:</span>
                    <span
                      className={`font-mono-tech font-semibold ${
                        Number(g.carry_over_margin_mcm ?? 0) >= 0
                          ? "text-[#7BD389]"
                          : "text-[#FFB454]"
                      }`}
                    >
                      {Number(g.carry_over_margin_mcm ?? 0) >= 0 ? "+" : ""}
                      {Number(g.carry_over_margin_mcm ?? 0).toFixed(1)} MCM
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[#7BD389]">KRS Deficit:</span>
                    <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                      {Number(k.deficit_mcm ?? 0).toFixed(1)} MCM
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[#7BD389]">KRS Tail Sat.:</span>
                    <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                      {Number(k.tail_satisfaction_pct ?? 0).toFixed(1)}%
                    </span>
                  </div>
                </div>
              </div>

              {/* Paired Delta Summary + Governance */}
              <div className="mt-3 space-y-1.5 border-t border-[#8FD6E8]/15 pt-2">
                {!isBaseline && vot.comparable ? (
                  <div className="grid grid-cols-2 gap-1 text-[10px]">
                    <div className="rounded bg-[#7BD389]/12 px-1.5 py-1 text-[#7BD389]">
                      <span className="block font-mono-tech font-bold">
                        {t("comparison.gainLabel")}: KRS
                      </span>
                      <span>
                        Deficit {Number(vot.krishna_deficit_delta_mcm ?? 0) > 0 ? "+" : ""}
                        {Number(vot.krishna_deficit_delta_mcm ?? 0).toFixed(1)} MCM
                      </span>
                    </div>
                    <div className="rounded bg-[#FFB454]/12 px-1.5 py-1 text-[#FFB454]">
                      <span className="block font-mono-tech font-bold">
                        {t("comparison.costLabel")}: GDV
                      </span>
                      <span>
                        Sto {Number(vot.godavari_end_storage_delta_tmc ?? 0) >= 0 ? "+" : ""}
                        {Number(vot.godavari_end_storage_delta_tmc ?? 0).toFixed(2)} TMC
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="rounded bg-[#071A2C] px-2 py-1 text-[10px] text-[#9BB4C7]">
                    {isBaseline ? t("comparison.noBaselineNote") : "Infeasible / Non-comparable"}
                  </p>
                )}

                <span
                  className={`inline-block w-full truncate rounded-md border px-2 py-0.5 text-center font-mono-tech text-[9px] uppercase ${govClass}`}
                >
                  {t(`status.${sc.governance_status}` as never) || sc.governance_status}
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Expanded Paired Value of Transfer Strip for the Selected Scenario */}
      {activeScenario && activeVot.paired_items && activeVot.paired_items.length > 0 ? (
        <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#04121F]/80 p-3.5">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-mono-tech text-xs font-semibold uppercase tracking-wider text-[#2DE2E6]">
              {t("comparison.valueOfTransferHeading")} — {activeScenario.title}
            </h3>
            <span className="text-[11px] text-[#9BB4C7]">
              Both gain and cost impacts shown separately
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
            {activeVot.paired_items.map((item, idx) => {
              const tone =
                item.polarity === "gain"
                  ? "border-[#7BD389]/40 bg-[#7BD389]/10 text-[#7BD389]"
                  : item.polarity === "cost"
                  ? "border-[#FFB454]/40 bg-[#FFB454]/10 text-[#FFB454]"
                  : "border-[#8FD6E8]/25 bg-[#071A2C] text-[#B7CEDA]";
              const prefix = item.delta > 0 ? "+" : "";
              return (
                <div
                  key={`${item.metric}-${idx}`}
                  className={`rounded-xl border p-2.5 ${tone}`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono-tech text-[9px] font-bold uppercase tracking-wider">
                      {item.label} · {item.basin}
                    </span>
                  </div>
                  <p className="mt-1 font-display text-base font-bold text-[#ECF6FA]">
                    {prefix}
                    {item.delta.toFixed(item.unit === "Gini" ? 4 : 2)} {item.unit}
                  </p>
                  <p className="mt-0.5 text-[10px] text-[#B7CEDA]">{item.metric}</p>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </GlassPanel>
  );
}
