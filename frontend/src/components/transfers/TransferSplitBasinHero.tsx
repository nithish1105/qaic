"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";
import { ArrowRight, GitBranch, Layers, Map as MapIcon, ShieldCheck, Waves } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import { ProvenanceBadge } from "@/components/admin/AdminUiPrimitives";
import {
  NetworkSchematicFlow,
  type SelectedSchematicEntity,
} from "@/components/network/NetworkSchematicFlow";
import type {
  BasinImpactMetrics,
  NetworkGraphResponse,
  TransferScenarioItem,
  ValueOfTransferSummary,
} from "@/lib/api";
import {
  TMC_TO_M3,
  computeMeanCusecs,
  feasibilityBadgeStyle,
  formatM3Compact,
  governanceBadgeStyle,
} from "./transferUtils";

const LazyMapCanvas = dynamic(
  () => import("@/components/map/MapCanvas").then((m) => m.MapCanvas),
  { ssr: false }
);

const DEFAULT_CORRIDOR_FOCUS = { lon: 81.35, lat: 16.85, zoom: 7.2, nonce: 1 };

export function TransferSplitBasinHero({
  scenario,
  baseline,
  networkGraph,
}: {
  scenario: TransferScenarioItem;
  baseline: TransferScenarioItem | null;
  networkGraph: NetworkGraphResponse | null;
}) {
  const t = useTranslations("transferModule");
  const [viewMode, setViewMode] = React.useState<"split" | "map" | "schematic">("split");
  const [selectedSchematic, setSelectedSchematic] =
    React.useState<SelectedSchematicEntity | null>(null);

  const gImpact = (scenario.godavari_impact || {}) as BasinImpactMetrics;
  const kImpact = (scenario.krishna_impact || {}) as BasinImpactMetrics;
  const vot = (scenario.value_of_transfer || {}) as ValueOfTransferSummary;
  const meanFlow = computeMeanCusecs(scenario);

  const feasStyle = feasibilityBadgeStyle(scenario.feasibility_status);
  const govClass = governanceBadgeStyle(scenario.governance_status);
  const flowStrokeWidth =
    scenario.total_transfer_tmc <= 0.01
      ? 2
      : Math.min(18, Math.max(4, 3 + Math.sqrt(scenario.total_transfer_tmc) * 2.2));
  const isBaseline = scenario.family_type === "no_transfer";

  // Build highlighted transfer link GeoJSON when present on the graph geojson
  const highlightedTransferGeoJson = React.useMemo(() => {
    if (!networkGraph?.geojson) return null;
    const raw = networkGraph.geojson as unknown as GeoJSON.FeatureCollection;
    if (!raw?.features) return null;
    const trFeatures = raw.features.filter((f) => {
      const p = f.properties as Record<string, unknown> | undefined;
      return (
        p?.entity_type === "transfer_link" ||
        String(p?.code || "").includes("TRANS") ||
        p?.entity_type === "reservoir"
      );
    });
    return trFeatures.length > 0
      ? ({ type: "FeatureCollection", features: trFeatures } as GeoJSON.FeatureCollection)
      : null;
  }, [networkGraph]);

  return (
    <GlassPanel className="space-y-4 p-4 sm:p-5">
      {/* Header row with active scenario pills + spatial view switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#8FD6E8]/15 pb-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-lg font-semibold text-[#ECF6FA]">
              {scenario.title}
            </h2>
            <span className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-0.5 font-mono-tech text-[11px] text-[#9BB4C7]">
              {scenario.scenario_code}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono-tech text-[10px] font-semibold uppercase tracking-wider ${feasStyle.classes}`}
            >
              <span>[{feasStyle.marker}]</span>
              <span>
                {t(`status.${scenario.feasibility_status}` as never) ||
                  scenario.feasibility_status}
              </span>
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider ${govClass}`}
            >
              <ShieldCheck className="h-3 w-3" aria-hidden="true" />
              {t(`status.${scenario.governance_status}` as never) ||
                scenario.governance_status}
            </span>
            <ProvenanceBadge
              isDemo={scenario.is_demo}
              quality={scenario.is_demo ? "demo_synthetic" : "estimated"}
            />
          </div>
          <p className="font-mono-tech text-[11px] text-[#9BB4C7]">
            Godavari Inflow:{" "}
            <span className="uppercase text-[#ECF6FA]">
              {scenario.godavari_inflow_scenario}
            </span>{" "}
            · Krishna Inflow:{" "}
            <span className="uppercase text-[#ECF6FA]">
              {scenario.krishna_inflow_scenario}
            </span>{" "}
            · Snapshot:{" "}
            <span className="text-[#8FD6E8]">
              {scenario.input_snapshot_hash?.slice(0, 12) || "verified"}
            </span>
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Basin visualization mode"
          className="inline-flex rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "split"}
            onClick={() => setViewMode("split")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-mono-tech text-[11px] transition-colors ${
              viewMode === "split"
                ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                : "text-[#B7CEDA] hover:text-[#ECF6FA]"
            }`}
          >
            <Waves className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t("tabs.spatialSplit")}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "map"}
            onClick={() => setViewMode("map")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-mono-tech text-[11px] transition-colors ${
              viewMode === "map"
                ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                : "text-[#B7CEDA] hover:text-[#ECF6FA]"
            }`}
          >
            <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t("tabs.spatialMap")}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "schematic"}
            onClick={() => setViewMode("schematic")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-mono-tech text-[11px] transition-colors ${
              viewMode === "schematic"
                ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                : "text-[#B7CEDA] hover:text-[#ECF6FA]"
            }`}
          >
            <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t("tabs.spatialSchematic")}</span>
          </button>
        </div>
      </div>

      {/* Mode 1: Symmetric Split-Screen Dual-Basin Balance & Animated Corridor Bridge */}
      {viewMode === "split" ? (
        <div className="grid grid-cols-1 items-stretch gap-4 lg:grid-cols-12">
          {/* LEFT: GODAVARI BASIN (DONOR) */}
          <section
            aria-label={t("basins.godavariTitle")}
            className="flex flex-col justify-between rounded-2xl border border-[#56B4E9]/35 bg-[#04121F]/85 p-4 lg:col-span-4"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#56B4E9]">
                    Donor Side · Symmetry 1:1
                  </span>
                  <h3 className="font-display text-base font-semibold text-[#ECF6FA]">
                    {t("basins.godavariTitle")}
                  </h3>
                  <p className="text-[11px] text-[#9BB4C7]">{t("basins.godavariRole")}</p>
                </div>
                <span className="rounded-lg border border-[#56B4E9]/40 bg-[#56B4E9]/10 px-2 py-1 font-mono-tech text-xs font-semibold text-[#56B4E9]">
                  {Number(gImpact.essential_satisfaction_pct ?? 100).toFixed(0)}% Prot.
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs">
                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.endStorage")}
                  </span>
                  <strong className="mt-0.5 block font-display text-lg text-[#ECF6FA]">
                    {Number(gImpact.end_storage_tmc ?? 0).toFixed(2)} TMC
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    {Number(gImpact.end_storage_mcm ?? 0).toFixed(1)} MCM
                  </span>
                  {gImpact.end_storage_range_tmc ? (
                    <span className="mt-0.5 block font-mono-tech text-[10px] text-[#8FD6E8]">
                      Range: {gImpact.end_storage_range_tmc[0].toFixed(2)}–
                      {gImpact.end_storage_range_tmc[1].toFixed(2)} TMC
                    </span>
                  ) : null}
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.carryOverMargin")}
                  </span>
                  <strong
                    className={`mt-0.5 block font-display text-lg ${
                      Number(gImpact.carry_over_margin_mcm ?? 0) >= 0
                        ? "text-[#7BD389]"
                        : "text-[#FFB454]"
                    }`}
                  >
                    {Number(gImpact.carry_over_margin_mcm ?? 0) >= 0 ? "+" : ""}
                    {Number(gImpact.carry_over_margin_mcm ?? 0).toFixed(1)} MCM
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    Floor: {Number(gImpact.carry_over_floor_mcm ?? 0).toFixed(1)} MCM
                  </span>
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.essentialSat")}
                  </span>
                  <strong className="mt-0.5 block font-display text-base text-[#ECF6FA]">
                    {Number(gImpact.essential_satisfaction_pct ?? 100).toFixed(1)}%
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    Overall: {Number(gImpact.satisfaction_pct ?? 100).toFixed(1)}%
                  </span>
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.minLiveStorage")}
                  </span>
                  <strong className="mt-0.5 block font-display text-base text-[#56B4E9]">
                    {Number(gImpact.min_live_storage_pct ?? 0).toFixed(1)}%
                  </strong>
                  {!isBaseline && baseline && vot.godavari_end_storage_delta_tmc !== undefined ? (
                    <span className="font-mono-tech text-[10px] text-[#FFB454]">
                      vs Base: {vot.godavari_end_storage_delta_tmc >= 0 ? "+" : ""}
                      {vot.godavari_end_storage_delta_tmc.toFixed(2)} TMC
                    </span>
                  ) : null}
                </div>
              </div>
            </div>

            <div className="mt-3 rounded-xl border border-[#56B4E9]/20 bg-[#071A2C]/60 px-3 py-2 text-[11px] text-[#B7CEDA]">
              Donor Deficit:{" "}
              <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                {Number(gImpact.deficit_mcm ?? 0).toFixed(2)} MCM
              </span>{" "}
              ({Number(gImpact.deficit_tmc ?? 0).toFixed(3)} TMC) · Tail Reach:{" "}
              <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                {Number(gImpact.tail_satisfaction_pct ?? 100).toFixed(1)}%
              </span>
            </div>
          </section>

          {/* CENTER: INTERACTIVE CORRIDOR FLOW BRIDGE */}
          <section
            aria-label={t("flow.transferVolume")}
            className="flex flex-col justify-between rounded-2xl border border-[#2DE2E6]/35 bg-[#04121F]/90 p-4 lg:col-span-4"
          >
            <div className="text-center">
              <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#2DE2E6]">
                Polavaram Right Main → Prakasam Barrage
              </span>
              <p className="mt-1 font-display text-3xl font-bold text-[#ECF6FA]">
                {scenario.total_transfer_tmc.toFixed(2)}{" "}
                <span className="text-lg font-medium text-[#2DE2E6]">TMC</span>
              </p>
              <p className="font-mono-tech text-xs text-[#B7CEDA]">
                {scenario.total_transfer_mcm.toFixed(1)} MCM ·{" "}
                {formatM3Compact(scenario.total_transfer_tmc * TMC_TO_M3)}
              </p>
              {gImpact.transfer_range_tmc &&
              gImpact.transfer_range_tmc[1] > gImpact.transfer_range_tmc[0] + 0.01 ? (
                <p className="mt-0.5 font-mono-tech text-[10px] text-[#8FD6E8]">
                  3×3 Range: {gImpact.transfer_range_tmc[0].toFixed(2)}–
                  {gImpact.transfer_range_tmc[1].toFixed(2)} TMC (Estimated)
                </p>
              ) : null}
            </div>

            {/* Proportional Animated Flow SVG */}
            <div className="my-3 flex items-center justify-center">
              <svg
                viewBox="0 0 300 76"
                className="h-20 w-full max-w-[300px]"
                role="img"
                aria-label={`Inter-basin flow ${scenario.total_transfer_tmc.toFixed(2)} TMC`}
              >
                <defs>
                  <linearGradient id="tr-flow-grad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stopColor="#56B4E9" />
                    <stop offset="50%" stopColor="#2DE2E6" />
                    <stop offset="100%" stopColor="#7BD389" />
                  </linearGradient>
                </defs>
                {/* Donor Node */}
                <circle cx="24" cy="38" r="14" fill="#071A2C" stroke="#56B4E9" strokeWidth="2.5" />
                <text x="24" y="42" textAnchor="middle" fill="#ECF6FA" fontSize="9" fontWeight="700">
                  GDV
                </text>

                {/* Proportional Bridge */}
                <line
                  x1="38"
                  y1="38"
                  x2="254"
                  y2="38"
                  stroke={isBaseline || scenario.total_transfer_tmc <= 0.01 ? "#48657A" : "url(#tr-flow-grad)"}
                  strokeWidth={flowStrokeWidth}
                  strokeDasharray={isBaseline || scenario.total_transfer_tmc <= 0.01 ? "6 5" : undefined}
                  strokeLinecap="round"
                />
                {/* Arrowhead */}
                <polygon
                  points="250,30 264,38 250,46"
                  fill={isBaseline || scenario.total_transfer_tmc <= 0.01 ? "#48657A" : "#7BD389"}
                />

                {/* Receiving Node */}
                <circle cx="276" cy="38" r="14" fill="#071A2C" stroke="#7BD389" strokeWidth="2.5" />
                <text x="276" y="42" textAnchor="middle" fill="#ECF6FA" fontSize="9" fontWeight="700">
                  KRS
                </text>

                <text x="150" y="16" textAnchor="middle" fill="#B7CEDA" fontSize="9">
                  {meanFlow.cusecs > 0
                    ? `${Math.round(meanFlow.cusecs).toLocaleString()} cusecs (${meanFlow.m3s.toFixed(1)} m³/s)`
                    : "0 cusecs (No Diversion)"}
                </text>
              </svg>
            </div>

            {isBaseline ? (
              <p className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C] px-3 py-2 text-center text-xs text-[#B7CEDA]">
                {t("flow.zeroTransferNote")}
              </p>
            ) : (
              <div className="grid grid-cols-3 gap-2 text-center text-xs">
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#071A2C] p-2">
                  <span className="block font-mono-tech text-[9px] uppercase text-[#9BB4C7]">
                    {t("flow.meanFlow")}
                  </span>
                  <strong className="font-mono-tech text-xs text-[#ECF6FA]">
                    {Math.round(meanFlow.cusecs).toLocaleString()}
                  </strong>
                  <span className="block text-[9px] text-[#9BB4C7]">cusecs</span>
                </div>
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#071A2C] p-2">
                  <span className="block font-mono-tech text-[9px] uppercase text-[#9BB4C7]">
                    {t("flow.conveyanceLoss")}
                  </span>
                  <strong className="font-mono-tech text-xs text-[#FFB454]">
                    {scenario.total_loss_mcm.toFixed(2)}
                  </strong>
                  <span className="block text-[9px] text-[#9BB4C7]">MCM</span>
                </div>
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#071A2C] p-2">
                  <span className="block font-mono-tech text-[9px] uppercase text-[#9BB4C7]">
                    {t("flow.pumpEnergy")}
                  </span>
                  <strong className="font-mono-tech text-xs text-[#2DE2E6]">
                    {Math.round(scenario.total_energy_mwh).toLocaleString()}
                  </strong>
                  <span className="block text-[9px] text-[#9BB4C7]">MWh</span>
                </div>
              </div>
            )}
          </section>

          {/* RIGHT: KRISHNA BASIN (RECEIVING) */}
          <section
            aria-label={t("basins.krishnaTitle")}
            className="flex flex-col justify-between rounded-2xl border border-[#7BD389]/35 bg-[#04121F]/85 p-4 lg:col-span-4"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#7BD389]">
                    Receiving Side · Symmetry 1:1
                  </span>
                  <h3 className="font-display text-base font-semibold text-[#ECF6FA]">
                    {t("basins.krishnaTitle")}
                  </h3>
                  <p className="text-[11px] text-[#9BB4C7]">{t("basins.krishnaRole")}</p>
                </div>
                <span className="rounded-lg border border-[#7BD389]/40 bg-[#7BD389]/10 px-2 py-1 font-mono-tech text-xs font-semibold text-[#7BD389]">
                  {Number(kImpact.satisfaction_pct ?? 0).toFixed(0)}% Met
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs">
                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.unmetDeficit")}
                  </span>
                  <strong className="mt-0.5 block font-display text-lg text-[#ECF6FA]">
                    {Number(kImpact.deficit_mcm ?? 0).toFixed(1)} MCM
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    {Number(kImpact.deficit_tmc ?? 0).toFixed(2)} TMC
                  </span>
                  {kImpact.deficit_range_mcm && kImpact.deficit_range_mcm[1] > 0.1 ? (
                    <span className="mt-0.5 block font-mono-tech text-[10px] text-[#FFB454]">
                      3×3 Max: {kImpact.deficit_range_mcm[1].toFixed(1)} MCM
                    </span>
                  ) : null}
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.tailReachSat")}
                  </span>
                  <strong className="mt-0.5 block font-display text-lg text-[#7BD389]">
                    {Number(kImpact.tail_satisfaction_pct ?? 0).toFixed(1)}%
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    Overall: {Number(kImpact.satisfaction_pct ?? 0).toFixed(1)}%
                  </span>
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.totalDemand")}
                  </span>
                  <strong className="mt-0.5 block font-display text-base text-[#ECF6FA]">
                    {Number(kImpact.demand_tmc ?? 0).toFixed(2)} TMC
                  </strong>
                  <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
                    {Number(kImpact.demand_mcm ?? 0).toFixed(1)} MCM
                  </span>
                </div>

                <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C] p-2.5">
                  <span className="block font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    {t("basins.fairnessGini")}
                  </span>
                  <strong className="mt-0.5 block font-display text-base text-[#2DE2E6]">
                    {Number(kImpact.fairness?.gini ?? 0).toFixed(3)}
                  </strong>
                  {!isBaseline && baseline && vot.krishna_deficit_delta_mcm !== undefined ? (
                    <span className="font-mono-tech text-[10px] text-[#7BD389]">
                      Deficit {vot.krishna_deficit_delta_mcm > 0 ? "+" : ""}
                      {vot.krishna_deficit_delta_mcm.toFixed(1)} MCM
                    </span>
                  ) : null}
                </div>
              </div>
            </div>

            <div className="mt-3 rounded-xl border border-[#7BD389]/20 bg-[#071A2C]/60 px-3 py-2 text-[11px] text-[#B7CEDA]">
              {t("basins.endStorage")}:{" "}
              <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                {Number(kImpact.end_storage_tmc ?? 0).toFixed(2)} TMC
              </span>{" "}
              ({Number(kImpact.end_storage_mcm ?? 0).toFixed(1)} MCM) ·{" "}
              {t("basins.essentialSat")}:{" "}
              <span className="font-mono-tech font-semibold text-[#7BD389]">
                {Number(kImpact.essential_satisfaction_pct ?? 100).toFixed(1)}%
              </span>
            </div>
          </section>
        </div>
      ) : null}

      {/* Mode 2: Reused Prompt 2 MapCanvas */}
      {viewMode === "map" ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between text-xs text-[#9BB4C7]">
            <span className="inline-flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
              Godavari–Krishna Inter-Basin Spatial Corridor ({scenario.total_transfer_tmc.toFixed(2)}{" "}
              TMC active scenario)
            </span>
            <span className="font-mono-tech text-[11px] text-[#FFB454]">
              {t("demoBadge")} · Polavaram → Prakasam Corridor
            </span>
          </div>
          <div className="h-[460px] w-full overflow-hidden rounded-2xl border border-[#8FD6E8]/20">
            <LazyMapCanvas
              mode="admin"
              className="h-full"
              enabledLayers={["boundaries", "rivers", "reservoirs", "commandAreas"]}
              networkGeoJson={
                (networkGraph?.geojson as unknown as GeoJSON.FeatureCollection) || null
              }
              highlightedPathGeoJson={highlightedTransferGeoJson}
              focusPoint={DEFAULT_CORRIDOR_FOCUS}
              hideRegionPanel
            />
          </div>
        </div>
      ) : null}

      {/* Mode 3: Reused Prompt 4 NetworkSchematicFlow */}
      {viewMode === "schematic" ? (
        <div className="space-y-3">
          {networkGraph ? (
            <div className="h-[460px] w-full overflow-hidden rounded-2xl border border-[#8FD6E8]/20">
              <NetworkSchematicFlow
                nodes={networkGraph.nodes}
                edges={networkGraph.edges}
                onSelectEntity={setSelectedSchematic}
              />
            </div>
          ) : (
            <p className="rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] p-6 text-center text-xs text-[#9BB4C7]">
              Loading water network topology...
            </p>
          )}
          {selectedSchematic ? (
            <div className="rounded-xl border border-[#2DE2E6]/35 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]">
              <ArrowRight className="mr-1.5 inline h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
              Selected {selectedSchematic.kind}:{" "}
              <strong className="font-mono-tech text-[#2DE2E6]">
                {selectedSchematic.node?.name_en ||
                  selectedSchematic.edge?.name_en ||
                  selectedSchematic.node?.node_code ||
                  selectedSchematic.edge?.edge_code}
              </strong>
            </div>
          ) : null}
        </div>
      ) : null}
    </GlassPanel>
  );
}
