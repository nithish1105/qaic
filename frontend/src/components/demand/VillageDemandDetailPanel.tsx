"use client";

import * as React from "react";
import { useLocale, useTranslations } from "next-intl";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Calculator, Info, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { DemandPeriodItem, VillageDemandResponse } from "@/lib/api";

interface VillageDemandDetailPanelProps {
  detail: VillageDemandResponse | null;
  loading: boolean;
}

const CROP_COLORS = ["#2DE2E6", "#7BD389", "#FFB454", "#0FA3B1", "#7FF3F6", "#A5BED0"];

export function VillageDemandDetailPanel({ detail, loading }: VillageDemandDetailPanelProps) {
  const t = useTranslations("demandUi");
  const portalT = useTranslations("portal");
  const locale = useLocale();
  const fmt = React.useMemo(() => new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }), [locale]);
  const [drawerPeriod, setDrawerPeriod] = React.useState<DemandPeriodItem | null>(null);

  if (loading) {
    return (
      <GlassPanel className="p-8 text-sm text-[#9BB4C7]">
        Loading FAO-56 physics breakdown for selected village...
      </GlassPanel>
    );
  }

  if (!detail) {
    return (
      <GlassPanel className="p-8 text-sm text-[#9BB4C7]">
        Select a village from the Demand Dashboard table or map to inspect crop timelines and equations.
      </GlassPanel>
    );
  }

  const periods = detail.periods ?? [];
  const allCropNames = Array.from(
    new Set(periods.flatMap((p) => (p.crop_breakdown || []).map((c) => String(c.crop_name_en || c.crop_code))))
  );

  const chartData = periods.map((p) => {
    const entry: Record<string, string | number> = {
      label: p.period_label,
      et0Week: Number((p.et0_mm_day * 7).toFixed(1)),
      etcMm: Number(p.etc_mm.toFixed(1)),
      rainMm: Number(p.rainfall_mm.toFixed(1)),
      effRainMm: Number(p.effective_rainfall_mm.toFixed(1)),
      fao56FieldM3: Number(p.field_demand_m3.toFixed(0)),
      mlRefinedM3: Number((p.ml_refined_m3 ?? p.field_demand_m3).toFixed(0)),
      stage: String(p.crop_breakdown?.[0]?.stage ?? "mid"),
    };
    for (const c of p.crop_breakdown || []) {
      const key = String(c.crop_name_en || c.crop_code);
      entry[key] = Number(Number(c.field_volume_m3 || 0).toFixed(0));
    }
    return entry;
  });

  const sampleMlPeriod = periods.find((p) => p.ml_explanation) ?? periods[0] ?? null;
  const mlSummary = sampleMlPeriod?.ml_explanation as
    | { summary?: string; top_features?: Array<Record<string, unknown>>; delta_vs_fao56_pct?: number }
    | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-2 py-0.5 font-mono-tech text-[11px] text-[#2DE2E6]">
              LGD {detail.village_lgd_code}
            </span>
            <span className="rounded border border-[#7BD389]/40 bg-[#7BD389]/10 px-2 py-0.5 font-mono-tech text-[11px] text-[#7BD389]">
              Method: {detail.calculation_method ?? "FAO-56"} ({detail.model_version ?? "fao56-physics-v1"})
            </span>
            {(detail.uncertainty_high_m3 ?? 0) > 0 ? (
              <span className="rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-0.5 font-mono-tech text-[11px] text-[#A5BED0]">
                Range: {fmt.format(detail.uncertainty_low_m3 ?? 0)}–{fmt.format(detail.uncertainty_high_m3 ?? 0)} m³
              </span>
            ) : null}
            {detail.is_demo ? (
              <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[11px] text-[#FFB454]">
                {portalT("demoBadge")} · {detail.quality_flag}
              </span>
            ) : null}
          </div>
          <h2 className="mt-2 font-display text-2xl text-[#ECF6FA]">
            {detail.village_name_en} {detail.village_name_te ? `· ${detail.village_name_te}` : ""}
          </h2>
          <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">Source: {detail.provenance}</p>
        </div>

        <Button
          variant="aqua"
          size="sm"
          onClick={() => setDrawerPeriod(periods[0] ?? null)}
          disabled={periods.length === 0}
        >
          <Calculator className="h-4 w-4" aria-hidden="true" />
          <span>{t("showCalculation")}</span>
        </Button>
      </div>

      {/* KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">At-Field Crop Demand</p>
          <p className="mt-1 font-display text-2xl text-[#7BD389]">
            {fmt.format(detail.total_field_demand_m3)} <span className="text-xs">m³</span>
          </p>
          <p className="mt-1 text-[11px] text-[#9BB4C7]">Pure FAO-56 gross field requirement</p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">At-Source Delivery Demand</p>
          <p className="mt-1 font-display text-2xl text-[#2DE2E6]">
            {fmt.format(detail.total_at_source_demand_m3)} <span className="text-xs">m³</span>
          </p>
          <p className="mt-1 text-[11px] text-[#9BB4C7]">
            Includes canal conveyance path loss ({periods[0]?.delivery_loss_factor.toFixed(2) ?? "1.00"}x)
          </p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Non-Ag Protected Reserves</p>
          <p className="mt-1 font-display text-2xl text-[#ECF6FA]">
            {fmt.format(detail.total_non_ag_reserve_m3)} <span className="text-xs">m³</span>
          </p>
          <p className="mt-1 text-[11px] text-[#9BB4C7]">Drinking (55 LPCD) + livestock + industrial</p>
        </GlassPanel>
        <GlassPanel className="p-4">
          <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Dry / Normal / Wet Range</p>
          <p className="mt-1 font-mono-tech text-sm text-[#FFB454]">
            Dry: {fmt.format(detail.scenario_totals_m3?.dry ?? 0)} m³
          </p>
          <p className="font-mono-tech text-xs text-[#2DE2E6]">
            Normal: {fmt.format(detail.scenario_totals_m3?.normal ?? 0)} m³
          </p>
          <p className="font-mono-tech text-xs text-[#7BD389]">
            Wet: {fmt.format(detail.scenario_totals_m3?.wet ?? 0)} m³
          </p>
        </GlassPanel>
      </div>

      {/* Charts Grid */}
      <div className="grid gap-6 lg:grid-cols-2">
        <GlassPanel className="p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#2DE2E6]">
              ET₀ vs Rainfall vs ETc (mm / week)
            </h3>
            <span className="font-mono-tech text-[10px] text-[#9BB4C7]">FAO-56 Penman-Monteith</span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chartData}>
                <CartesianGrid stroke="#173852" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: "#9BB4C7", fontSize: 10 }} />
                <YAxis tick={{ fill: "#9BB4C7", fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#04121F",
                    borderColor: "rgba(45, 226, 230, 0.35)",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Area type="monotone" dataKey="rainMm" name="Total Rain (mm)" fill="#0FA3B1" fillOpacity={0.22} stroke="#0FA3B1" />
                <Bar dataKey="effRainMm" name="Effective Rain (mm)" fill="#7BD389" radius={[3, 3, 0, 0]} />
                <Line type="monotone" dataKey="etcMm" name="Crop ETc (mm)" stroke="#FFB454" strokeWidth={2.2} dot={false} />
                <Line type="monotone" dataKey="et0Week" name="Weekly ET₀ (mm)" stroke="#2DE2E6" strokeWidth={1.8} dot={false} strokeDasharray="4 2" />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>

        <GlassPanel className="p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-mono-tech text-xs uppercase tracking-[0.14em] text-[#7BD389]">
              Stacked At-Field Crop Demand (m³ / week)
            </h3>
            <span className="font-mono-tech text-[10px] text-[#9BB4C7]">Click week below for steps</span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid stroke="#173852" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: "#9BB4C7", fontSize: 10 }} />
                <YAxis tick={{ fill: "#9BB4C7", fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#04121F",
                    borderColor: "rgba(123, 211, 137, 0.35)",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                {allCropNames.map((cropName, idx) => (
                  <Bar
                    key={cropName}
                    dataKey={cropName}
                    stackId="crops"
                    fill={CROP_COLORS[idx % CROP_COLORS.length]}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>
      </div>

      {/* Explainability Card: Why This Demand */}
      {mlSummary ? (
        <GlassPanel className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.14em] text-[#2DE2E6]">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              <span>{t("whyThisDemand")} (ML vs FAO-56 Comparison)</span>
            </p>
            <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
              {t("mlWarningBanner")}
            </span>
          </div>
          <p className="mt-2.5 text-sm text-[#ECF6FA]">{mlSummary.summary}</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            {(mlSummary.top_features || []).map((tf, i) => (
              <div
                key={i}
                className="rounded-md border border-[#8FD6E8]/18 bg-[#04121F]/70 px-3 py-2 text-xs"
              >
                <p className="font-medium text-[#2DE2E6]">{String(tf.label ?? tf.feature)}</p>
                <p className="mt-1 font-mono-tech text-[11px] text-[#A5BED0]">
                  Value: {String(tf.value)} (norm: {String(tf.baseline_mean)}, z={String(tf.z_score)})
                </p>
              </div>
            ))}
          </div>
        </GlassPanel>
      ) : null}

      {/* Weekly Period Table with Calculation Triggers */}
      <GlassPanel className="overflow-hidden">
        <div className="border-b border-[#8FD6E8]/15 px-5 py-3">
          <h3 className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#9BB4C7]">
            Weekly Growth-Stage Timeline & Field/Source Breakdown
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#8FD6E8]/15 bg-[#071A2C]/80 font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
              <tr>
                <th className="px-4 py-2.5">Period</th>
                <th className="px-4 py-2.5">Stage</th>
                <th className="px-4 py-2.5">ET₀ (mm/d)</th>
                <th className="px-4 py-2.5">Rain / Pe (mm)</th>
                <th className="px-4 py-2.5">ETc (mm)</th>
                <th className="px-4 py-2.5">Field (m³)</th>
                <th className="px-4 py-2.5">At-Source (m³)</th>
                <th className="px-4 py-2.5">ML Ref (m³)</th>
                <th className="px-4 py-2.5">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10">
              {periods.map((p) => (
                <tr key={p.id} className="hover:bg-[#0B243B]/45">
                  <td className="px-4 py-2 font-mono-tech text-[#ECF6FA]">{p.period_label}</td>
                  <td className="px-4 py-2">
                    <span className="rounded border border-[#7BD389]/40 bg-[#7BD389]/10 px-2 py-0.5 font-mono-tech text-[10px] uppercase text-[#7BD389]">
                      {String(p.crop_breakdown?.[0]?.stage ?? "mid")}
                    </span>
                  </td>
                  <td className="px-4 py-2 font-mono-tech">{p.et0_mm_day.toFixed(2)}</td>
                  <td className="px-4 py-2 font-mono-tech">
                    {p.rainfall_mm.toFixed(1)} / <span className="text-[#7BD389]">{p.effective_rainfall_mm.toFixed(1)}</span>
                  </td>
                  <td className="px-4 py-2 font-mono-tech text-[#FFB454]">{p.etc_mm.toFixed(1)}</td>
                  <td className="px-4 py-2 font-mono-tech">{fmt.format(p.field_demand_m3)}</td>
                  <td className="px-4 py-2 font-mono-tech text-[#2DE2E6]">{fmt.format(p.at_source_demand_m3)}</td>
                  <td className="px-4 py-2 font-mono-tech text-[#A5BED0]">
                    {p.ml_refined_m3 ? fmt.format(p.ml_refined_m3) : "-"}
                  </td>
                  <td className="px-4 py-2">
                    <button
                      type="button"
                      onClick={() => setDrawerPeriod(p)}
                      className="inline-flex items-center gap-1 rounded border border-[#2DE2E6]/35 px-2 py-1 font-mono-tech text-[10px] text-[#2DE2E6] hover:bg-[#2DE2E6]/12"
                    >
                      <Info className="h-3 w-3" aria-hidden="true" />
                      <span>Steps</span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassPanel>

      {/* Show Calculation Slide-Over Drawer */}
      {drawerPeriod ? (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex justify-end bg-[#020A12]/75 backdrop-blur-sm"
        >
          <div className="h-full w-full max-w-xl overflow-y-auto border-l border-[#2DE2E6]/30 bg-[#04121F] p-6 shadow-2xl">
            <div className="flex items-start justify-between border-b border-[#8FD6E8]/15 pb-4">
              <div>
                <p className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#2DE2E6]">
                  FAO-56 Transparent Step Ledger
                </p>
                <h3 className="mt-1 font-display text-2xl text-[#ECF6FA]">
                  {detail.village_name_en} · {drawerPeriod.period_label}
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close drawer"
                onClick={() => setDrawerPeriod(null)}
                className="rounded p-1.5 text-[#9BB4C7] hover:bg-[#071A2C] hover:text-[#ECF6FA]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-5 space-y-5 text-xs">
              <div className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/75 p-4 space-y-2">
                <p className="font-mono-tech text-[10px] uppercase text-[#7BD389]">1. Reference ET₀ & Climate Inputs</p>
                <p>Method: <strong className="text-[#ECF6FA]">{drawerPeriod.et0_method}</strong> (confidence: {drawerPeriod.et0_confidence})</p>
                <p className="font-mono-tech text-[#A5BED0]">
                  Tmin={String(drawerPeriod.calculation_steps?.avg_temp_min_c ?? "-")}°C ·
                  Tmax={String(drawerPeriod.calculation_steps?.avg_temp_max_c ?? "-")}°C ·
                  u2={String(drawerPeriod.calculation_steps?.avg_wind_u2_ms ?? "-")} m/s ·
                  Rs={String(drawerPeriod.calculation_steps?.avg_solar_mj_m2_d ?? "-")} MJ/m²/d
                </p>
                <p className="text-[#2DE2E6]">Computed ET₀ = {drawerPeriod.et0_mm_day} mm/day ({(drawerPeriod.et0_mm_day * 7).toFixed(2)} mm/week)</p>
              </div>

              <div className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/75 p-4 space-y-2">
                <p className="font-mono-tech text-[10px] uppercase text-[#7BD389]">2. Effective Rainfall ({drawerPeriod.effective_rain_method})</p>
                <p>Scenario Rain = {drawerPeriod.rainfall_mm} mm/week → Effective Rain Pe = <strong className="text-[#7BD389]">{drawerPeriod.effective_rainfall_mm} mm/week</strong></p>
              </div>

              <div className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/75 p-4 space-y-2">
                <p className="font-mono-tech text-[10px] uppercase text-[#7BD389]">3. Per-Crop Requirements & Network Loss Grossing</p>
                {(drawerPeriod.crop_breakdown || []).map((c, idx) => (
                  <div key={idx} className="border-t border-[#8FD6E8]/12 pt-2">
                    <p className="font-medium text-[#ECF6FA]">
                      {String(c.crop_name_en)} ({String(c.area_ha)} ha · Stage: {String(c.stage)})
                    </p>
                    <p className="font-mono-tech text-[11px] text-[#A5BED0]">
                      Kc_adj={String(c.kc_adjusted)} → ETc={String(c.etc_mm)} mm | Paddy Special={String(c.paddy_special_mm)} mm | NIR={String(c.net_irrigation_mm)} mm | Ea={String(c.field_efficiency)} → Gross={String(c.gross_field_mm)} mm
                    </p>
                    <p className="font-mono-tech text-[11px] text-[#2DE2E6]">
                      At-Field = {fmt.format(Number(c.field_volume_m3))} m³ × Loss {String(c.delivery_loss_factor)}x = {fmt.format(Number(c.at_source_volume_m3))} m³ at source
                    </p>
                  </div>
                ))}
              </div>

              <div className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/75 p-4 space-y-1.5">
                <p className="font-mono-tech text-[10px] uppercase text-[#7BD389]">4. Protected Non-Ag Reserves (Higher Priority)</p>
                <p>Drinking Water: <strong>{fmt.format(drawerPeriod.non_ag_drinking_m3)} m³</strong> | Livestock: <strong>{fmt.format(drawerPeriod.non_ag_livestock_m3)} m³</strong> | Industrial: <strong>{fmt.format(drawerPeriod.non_ag_industrial_m3)} m³</strong></p>
              </div>

              <div className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/75 p-4 space-y-1">
                <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Equations Applied</p>
                {((drawerPeriod.calculation_steps?.equations as string[]) || []).map((eq, i) => (
                  <p key={i} className="font-mono-tech text-[10px] text-[#A5BED0]">
                    {eq}
                  </p>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
