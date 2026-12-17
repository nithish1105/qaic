"use client";

import type {
  BasinImpactMetrics,
  TransferScenarioItem,
  TransferWeeklyRow,
} from "@/lib/api";

export const TMC_TO_M3 = 28_316_846.592;
export const TMC_TO_MCM = 28.316846592;
export const CUSEC_TO_M3S = 0.028316846592;

export function formatTmcWithMcm(tmc: number, mcm?: number): string {
  const mcmVal = mcm ?? tmc * TMC_TO_MCM;
  return `${tmc.toFixed(2)} TMC (${mcmVal.toFixed(1)} MCM)`;
}

export function formatM3Compact(m3: number): string {
  if (Math.abs(m3) >= 1_000_000_000) {
    return `${(m3 / 1_000_000_000).toFixed(2)} Bm³`;
  }
  if (Math.abs(m3) >= 1_000_000) {
    return `${(m3 / 1_000_000).toFixed(2)} Mm³`;
  }
  return `${Math.round(m3).toLocaleString()} m³`;
}

export function computeMeanCusecs(scenario: TransferScenarioItem): {
  cusecs: number;
  m3s: number;
} {
  const rows = (scenario.weekly_profile || []) as unknown as TransferWeeklyRow[];
  if (rows.length > 0) {
    const active = rows.filter((r) => r.transfer_mcm > 0.001);
    const sample = active.length > 0 ? active : rows;
    const avgCusecs =
      sample.reduce((acc, r) => acc + Number(r.flow_cusecs || 0), 0) / sample.length;
    const avgM3s =
      sample.reduce((acc, r) => acc + Number(r.flow_m3s || 0), 0) / sample.length;
    return { cusecs: avgCusecs, m3s: avgM3s };
  }
  return { cusecs: 0, m3s: 0 };
}

export function computeParetoCoordinates(
  scenario: TransferScenarioItem,
  baseline: TransferScenarioItem | null
): {
  godavariSecurityIdx: number;
  krishnaReliefPct: number;
} {
  const gImpact = (scenario.godavari_impact || {}) as BasinImpactMetrics;
  const kImpact = (scenario.krishna_impact || {}) as BasinImpactMetrics;
  const baseK = (baseline?.krishna_impact || {}) as BasinImpactMetrics;

  const gSat = Number(gImpact.essential_satisfaction_pct ?? gImpact.satisfaction_pct ?? 100);
  const gMinLive = Number(gImpact.min_live_storage_pct ?? 50);
  // Symmetric composite donor safety index bounded 0..100
  const secIdx = Math.max(0, Math.min(100, 0.55 * gSat + 0.45 * gMinLive));

  const baseDef = Number(baseK.deficit_mcm ?? kImpact.deficit_mcm ?? 0);
  const scDef = Number(kImpact.deficit_mcm ?? baseDef);
  const reliefPct =
    baseDef > 0.01 ? ((baseDef - scDef) / baseDef) * 100.0 : 0.0;

  return {
    godavariSecurityIdx: Math.round(secIdx * 10) / 10,
    krishnaReliefPct: Math.round(Math.max(-25, Math.min(100, reliefPct)) * 10) / 10,
  };
}

export function feasibilityBadgeStyle(status: string): {
  classes: string;
  marker: string;
} {
  switch (status) {
    case "feasible":
      return {
        classes: "border-[#7BD389]/55 bg-[#7BD389]/15 text-[#7BD389]",
        marker: "OK",
      };
    case "constraint_not_defined":
      return {
        classes: "border-[#FFB454]/60 bg-[#FFB454]/15 text-[#FFB454]",
        marker: "BLOCKED",
      };
    case "infeasible":
    default:
      return {
        classes: "border-[#D55E00]/65 bg-[#D55E00]/18 text-[#FF9B6A]",
        marker: "X",
      };
  }
}

export function governanceBadgeStyle(status: string): string {
  switch (status) {
    case "recommended_for_discussion":
      return "border-[#2DE2E6]/60 bg-[#2DE2E6]/15 text-[#2DE2E6]";
    case "presented_to_authority":
      return "border-[#56B4E9]/60 bg-[#56B4E9]/18 text-[#8ED6FF]";
    case "analysis_only":
    default:
      return "border-[#8FD6E8]/35 bg-[#04121F]/70 text-[#B7CEDA]";
  }
}
