"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, HelpCircle, SlidersHorizontal } from "lucide-react";
import {
  apiClient,
  type AllocationFeedbackLoopResponse,
  type AquiferParameterItem,
  type GroundwaterStressThresholdItem,
  type GroundwaterTrendsResponse,
  type LevelChangeSurfaceResponse,
  type RechargeEstimateResponse,
} from "@/lib/api/client";

interface Props {
  districtLgd: number;
  canEditParams: boolean;
  trends: GroundwaterTrendsResponse | null;
  surface: LevelChangeSurfaceResponse | null;
  interpMethod: "kriging" | "idw";
  onChangeInterpMethod: (m: "kriging" | "idw") => void;
  recharge: RechargeEstimateResponse | null;
  feedbackLoop: AllocationFeedbackLoopResponse | null;
  paramsList: AquiferParameterItem[];
  thresholds: GroundwaterStressThresholdItem[];
  onRefresh: () => void;
}

export function RechargeAndParametersPanel({
  districtLgd,
  canEditParams,
  trends,
  surface,
  interpMethod,
  onChangeInterpMethod,
  recharge,
  feedbackLoop,
  paramsList,
  thresholds,
  onRefresh,
}: Props) {
  const firstParam = paramsList[0];
  const [editing, setEditing] = React.useState(false);
  const [sy, setSy] = React.useState(firstParam?.specific_yield ? String(firstParam.specific_yield) : "");
  const [areaHa, setAreaHa] = React.useState(firstParam?.aquifer_area_ha ? String(firstParam.aquifer_area_ha) : "");
  const [srcRef, setSrcRef] = React.useState(firstParam?.source_reference || "CGWB Alluvial Parameter Entry");
  const [saveMsg, setSaveMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (firstParam) {
      setSy(firstParam.specific_yield !== null ? String(firstParam.specific_yield) : "");
      setAreaHa(firstParam.aquifer_area_ha !== null ? String(firstParam.aquifer_area_ha) : "");
      setSrcRef(firstParam.source_reference);
    }
  }, [firstParam]);

  async function handleSaveAqParams(e: React.FormEvent) {
    e.preventDefault();
    setSaveMsg(null);
    await apiClient.upsertAqParams({
      district_lgd_code: districtLgd,
      aquifer_unit: firstParam?.aquifer_unit || "Krishna Delta Alluvial Aquifer",
      specific_yield: sy ? Number(sy) : null,
      specific_yield_uncertainty: firstParam?.specific_yield_uncertainty ?? 0.03,
      specific_yield_confidence: "medium",
      aquifer_area_ha: areaHa ? Number(areaHa) : null,
      area_uncertainty_pct: firstParam?.area_uncertainty_pct ?? 12.0,
      area_confidence: "medium",
      recession_rate_m_day: firstParam?.recession_rate_m_day ?? 0.008,
      canal_seepage_recharge_fraction: firstParam?.canal_seepage_recharge_fraction ?? 0.35,
      source_reference: srcRef,
      quality: "estimated",
      is_demo: true,
    });
    setSaveMsg("Saved hydrogeological parameters cleanly.");
    setEditing(false);
    onRefresh();
  }

  return (
    <div className="space-y-4">
      {/* Strictly Caveated Recharge Module */}
      <div className="rounded-xl border border-[#FFB454]/30 bg-[#071A2C]/85 p-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#FFB454]">
              ROUGH ESTIMATE (INDICATIVE ONLY) · DEMO DATA
            </span>
            <h3 className="font-display text-lg text-[#ECF6FA]">Groundwater Recharge Estimation</h3>
          </div>
          {canEditParams ? (
            <button
              type="button"
              onClick={() => setEditing((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#2DE2E6]/35 bg-[#2DE2E6]/10 px-3 py-1.5 text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" /> {editing ? "Close Parameters" : "Configure Aquifer Parameters"}
            </button>
          ) : null}
        </div>

        {saveMsg ? <p className="mt-2 text-[#7BD389]">{saveMsg}</p> : null}

        {editing ? (
          <form onSubmit={handleSaveAqParams} className="mt-3 grid gap-2.5 rounded-lg border border-[#8FD6E8]/20 bg-[#04121F]/80 p-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Specific Yield (Sy, blank = missing)</span>
              <input
                value={sy}
                onChange={(e) => setSy(e.target.value)}
                type="number"
                step="0.001"
                placeholder="e.g. 0.14"
                className="w-full rounded border border-[#8FD6E8]/20 bg-[#071A2C] px-2.5 py-1.5"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Aquifer Area (ha, blank = missing)</span>
              <input
                value={areaHa}
                onChange={(e) => setAreaHa(e.target.value)}
                type="number"
                step="10"
                placeholder="e.g. 12500"
                className="w-full rounded border border-[#8FD6E8]/20 bg-[#071A2C] px-2.5 py-1.5"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#9BB4C7]">Source Reference</span>
              <input
                value={srcRef}
                onChange={(e) => setSrcRef(e.target.value)}
                className="w-full rounded border border-[#8FD6E8]/20 bg-[#071A2C] px-2.5 py-1.5"
              />
            </label>
            <div className="sm:col-span-3 flex justify-end">
              <button
                type="submit"
                className="rounded-lg bg-[#2DE2E6]/20 px-4 py-1.5 font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/30"
              >
                Save & Recompute Recharge
              </button>
            </div>
          </form>
        ) : null}

        {recharge ? (
          recharge.status === "parameters_missing" ? (
            <div className="mt-3 rounded-lg border border-[#FF6B6B]/40 bg-[#FF6B6B]/10 p-3 text-[#ECF6FA]">
              <div className="flex items-center gap-2 font-medium text-[#FF6B6B]">
                <AlertTriangle className="h-4 w-4" /> Recharge Volume Blocked — Missing Calibrated Aquifer Inputs
              </div>
              <p className="mt-1 text-[#9BB4C7]">{recharge.statement}</p>
            </div>
          ) : (
            <div className="mt-3 space-y-2.5">
              <p className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5 text-[#ECF6FA]">
                {recharge.statement}
              </p>
              <div className="grid gap-2.5 sm:grid-cols-3">
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                  <div className="text-[#9BB4C7]">WTF Central Recharge</div>
                  <div className="mt-0.5 font-mono-tech text-base text-[#7BD389]">
                    {recharge.recharge_mcm} MCM{" "}
                    <span className="text-[11px] text-[#9BB4C7]">
                      ({recharge.recharge_range_mcm?.[0]}–{recharge.recharge_range_mcm?.[1]})
                    </span>
                  </div>
                </div>
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                  <div className="text-[#9BB4C7]">Soil-Water Balance Cross-Check</div>
                  <div className="mt-0.5 font-mono-tech text-base text-[#2DE2E6]">
                    {recharge.soil_water_balance ? `${recharge.soil_water_balance.estimated_recharge_mcm} MCM` : "Unavailable"}
                  </div>
                </div>
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                  <div className="text-[#9BB4C7]">Canal Seepage Fraction</div>
                  <div className="mt-0.5 font-mono-tech text-base text-[#FFB454]">
                    {recharge.canal_seepage ? `${recharge.canal_seepage.estimated_seepage_recharge_mcm} MCM` : "Unavailable"}
                  </div>
                </div>
              </div>
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-[#9BB4C7]">
                {recharge.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
          )
        ) : null}
      </div>

      {/* Spatial Surface & Signal Separation */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-base text-[#ECF6FA]">Level-Change Surface & Cross-Validation</h3>
            <div className="flex gap-1 rounded border border-[#8FD6E8]/20 bg-[#04121F] p-0.5">
              <button
                type="button"
                onClick={() => onChangeInterpMethod("kriging")}
                className={`rounded px-2 py-1 text-[11px] ${
                  interpMethod === "kriging" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7]"
                }`}
              >
                Ordinary Kriging
              </button>
              <button
                type="button"
                onClick={() => onChangeInterpMethod("idw")}
                className={`rounded px-2 py-1 text-[11px] ${
                  interpMethod === "idw" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7]"
                }`}
              >
                IDW
              </button>
            </div>
          </div>
          {surface ? (
            <div className="mt-2.5 space-y-2">
              <div className="flex flex-wrap gap-3 text-[#9BB4C7]">
                <span>Stations: <strong className="text-[#ECF6FA]">{surface.station_count}</strong></span>
                <span>Density: <strong className="text-[#ECF6FA]">{surface.station_density_per_100km2} / 100 km²</strong></span>
                <span>LOO-CV RMSE: <strong className="text-[#2DE2E6]">{surface.loocv_rmse_m ?? "N/A"} m</strong></span>
              </div>
              <div className="rounded-lg border border-[#FFB454]/30 bg-[#FFB454]/10 p-2 text-[11px] text-[#FFB454]">
                <HelpCircle className="mr-1 inline h-3.5 w-3.5" />
                {surface.reliability_warning}
              </div>
            </div>
          ) : null}
        </div>

        <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5 text-xs">
          <h3 className="font-display text-base text-[#ECF6FA]">Signal Separation (Rainfall vs Canal vs Pumping)</h3>
          {trends?.signal_separation ? (
            <div className="mt-2 space-y-1.5 text-[#9BB4C7]">
              <div>
                Rainfall Response r:{" "}
                <strong className="font-mono-tech text-[#2DE2E6]">
                  {trends.signal_separation.rainfall_response_r ?? "N/A"}
                </strong>
                {" · "}Canal Seepage r:{" "}
                <strong className="font-mono-tech text-[#7BD389]">
                  {trends.signal_separation.canal_seepage_r ?? "N/A"}
                </strong>
              </div>
              <div>
                Pumping Metering:{" "}
                <strong className="uppercase text-[#FFB454]">{trends.signal_separation.pumping_meter_coverage}</strong>
              </div>
              <p className="text-[11px]">{trends.signal_separation.note}</p>
            </div>
          ) : null}
        </div>
      </div>

      {/* Allocation Feedback Loop Table */}
      <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5 text-xs">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="font-display text-base text-[#ECF6FA]">Command Area Feedback Loop (Read-Only)</h3>
          <span className="font-mono-tech text-[10px] text-[#7BD389]">{feedbackLoop?.wsi_integration_version}</span>
        </div>
        {feedbackLoop && feedbackLoop.command_areas.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead className="border-b border-[#8FD6E8]/15 text-[#9BB4C7]">
                <tr>
                  <th className="py-1.5 pr-3">Command Area</th>
                  <th className="py-1.5 pr-3">Canal Delivery (MCM)</th>
                  <th className="py-1.5 pr-3">Seepage Est. (MCM)</th>
                  <th className="py-1.5 pr-3">GW Response (m)</th>
                  <th className="py-1.5">Recharge Est. (MCM)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#8FD6E8]/10">
                {feedbackLoop.command_areas.map((ca) => (
                  <tr key={ca.command_area_id}>
                    <td className="py-2 pr-3 font-medium text-[#ECF6FA]">{ca.command_area_name}</td>
                    <td className="py-2 pr-3 font-mono-tech">
                      {ca.canal_delivery_mcm ?? "—"} <span className="text-[10px] text-[#7BD389]">[{ca.canal_delivery_tag}]</span>
                    </td>
                    <td className="py-2 pr-3 font-mono-tech">
                      {ca.estimated_seepage_mcm ?? "—"} <span className="text-[10px] text-[#FFB454]">[{ca.seepage_tag}]</span>
                    </td>
                    <td className="py-2 pr-3 font-mono-tech">
                      {ca.groundwater_response_m ?? "—"} <span className="text-[10px] text-[#2DE2E6]">[{ca.groundwater_tag}]</span>
                    </td>
                    <td className="py-2 font-mono-tech">
                      {ca.estimated_recharge_mcm ?? "—"} <span className="text-[10px] text-[#FFB454]">[{ca.recharge_tag}]</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-[#9BB4C7]">No command areas linked inside selected district scope.</p>
        )}
      </div>

      {/* Configurable CGWB Stress Thresholds Summary */}
      <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5 text-xs">
        <div className="mb-2 flex items-center gap-1.5 font-medium text-[#ECF6FA]">
          <CheckCircle2 className="h-3.5 w-3.5 text-[#2DE2E6]" /> Configurable Stress Classification Thresholds
        </div>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {thresholds.map((th) => (
            <div key={th.category} className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
              <div className="font-mono-tech text-[11px] uppercase text-[#2DE2E6]">{th.category.replace("_", " ")}</div>
              <div className="mt-0.5 text-[#ECF6FA]">
                {th.min_depth_m}–{th.max_depth_m ?? "∞"} m · decline ≥ {th.min_decline_m_year} m/yr
              </div>
              <div className="mt-1 text-[10px] text-[#9BB4C7]">{th.source_note}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
