"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, CheckCircle2, Cpu, ShieldCheck } from "lucide-react";
import { MapCanvas } from "@/components/map/MapCanvas";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type MLModelRegistryResponse,
  type RegionStressSummaryResponse,
} from "@/lib/api";

export function StressMapPanel({
  stressSummary,
  onSelectVillage,
}: {
  stressSummary: RegionStressSummaryResponse | null;
  onSelectVillage: (lgdCode: number) => void;
}) {
  if (!stressSummary) {
    return (
      <GlassPanel className="p-8 text-sm text-[#9BB4C7]">
        No water-stress summary available yet for this region/season.
      </GlassPanel>
    );
  }

  return (
    <div className="space-y-6">
      <GlassPanel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#2DE2E6]">
              Transparent Biophysical Composite Formula
            </p>
            <p className="mt-1.5 font-mono-tech text-xs text-[#ECF6FA]">
              {stressSummary.formula_text}
            </p>
          </div>
          <div className="flex items-center gap-2 font-mono-tech text-[11px]">
            <span className="rounded border border-[#7BD389]/40 bg-[#7BD389]/10 px-2.5 py-1 text-[#7BD389]">
              Fresh: {stressSummary.items.length - stressSummary.stale_count}
            </span>
            {stressSummary.stale_count > 0 ? (
              <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-1 text-[#FFB454]">
                Stale: {stressSummary.stale_count}
              </span>
            ) : null}
          </div>
        </div>
      </GlassPanel>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="relative h-[540px] overflow-hidden rounded-xl border border-[#8FD6E8]/20 lg:col-span-7">
          <MapCanvas
            mode="admin"
            className="!h-full"
            hideRegionPanel
            initialRegion={
              stressSummary.region_lgd_code && stressSummary.region_lgd_code !== 28
                ? { level: "district", lgdCode: stressSummary.region_lgd_code }
                : undefined
            }
            enabledLayers={["boundaries", "rivers", "reservoirs", "waterStress"]}
            choroplethGeoJson={stressSummary.choropleth_geojson as unknown as GeoJSON.FeatureCollection}
            choroplethMode="stress"
            onDemandPointClick={onSelectVillage}
          />
        </div>

        <GlassPanel className="flex h-[540px] flex-col overflow-hidden p-4 lg:col-span-5">
          <h3 className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#FFB454]">
            Ranked Village Stress Index
          </h3>
          <p className="mt-1 text-[11px] text-[#9BB4C7]">
            Rule-based index combining rain deficit, soil moisture, NDVI anomaly & piezometer trend.
          </p>
          <div className="mt-3 flex-1 space-y-2.5 overflow-y-auto pr-1">
            {stressSummary.items.slice(0, 40).map((item) => (
              <button
                key={item.village_lgd_code}
                type="button"
                onClick={() => onSelectVillage(item.village_lgd_code)}
                className="w-full rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/75 p-3 text-left transition-colors hover:border-[#2DE2E6]/45"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-sm text-[#ECF6FA]">
                    {item.village_name_en} ({item.village_lgd_code})
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 font-mono-tech text-[10px] uppercase ${
                      item.stress_category === "critical" || item.stress_category === "high"
                        ? "bg-[#FFB454]/15 text-[#FFB454]"
                        : "bg-[#7BD389]/15 text-[#7BD389]"
                    }`}
                  >
                    {(item.stress_score * 100).toFixed(0)}% · {item.stress_category}
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-4 gap-1 font-mono-tech text-[10px] text-[#9BB4C7]">
                  <span>Rain {(item.rainfall_deficit_component * 100).toFixed(0)}%</span>
                  <span>SMI {(item.soil_moisture_component * 100).toFixed(0)}%</span>
                  <span>NDVI {(item.ndvi_anomaly_component * 100).toFixed(0)}%</span>
                  <span>GW {(item.groundwater_trend_component * 100).toFixed(0)}%</span>
                </div>
                <div className="mt-1.5 flex items-center justify-between text-[10px] text-[#9BB4C7]">
                  <span>Mode: {item.calculation_mode}</span>
                  <span className={item.freshness_status === "fresh" ? "text-[#7BD389]" : "text-[#FFB454]"}>
                    Data: {item.freshness_status}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </GlassPanel>
      </div>
    </div>
  );
}

export function MLRegistryPanel({
  registry,
  canActivate,
  onRefresh,
}: {
  registry: MLModelRegistryResponse | null;
  canActivate: boolean;
  onRefresh: () => Promise<void>;
}) {
  const t = useTranslations("demandUi");
  const [activatingId, setActivatingId] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<string | null>(null);

  async function handleActivate(id: string) {
    setErr(null);
    setActivatingId(id);
    try {
      await apiClient.activateMlModel(id);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not activate model version.");
    } finally {
      setActivatingId(null);
    }
  }

  if (!registry) {
    return (
      <GlassPanel className="p-8 text-sm text-[#9BB4C7]">
        Loading ML model registry...
      </GlassPanel>
    );
  }

  const drift = registry.drift_report as {
    drift_detected?: boolean;
    out_of_range_features?: Array<{ feature: string; current_mean: number; z_score: number }>;
    checked_rows?: number;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/10 px-4 py-3 text-xs text-[#FFD18C]">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{t("mlWarningBanner")} — {registry.active_baseline_note ?? "new versions always require manual Analyst / Water Admin activation."}</span>
        </div>
        <span className="font-mono-tech text-[11px]">
          Active Demand Model: {registry.active_demand_model ?? "None (FAO-56 Physics Only)"}
        </span>
      </div>

      {Array.isArray(registry.validation_summary) && registry.validation_summary.length > 0 ? (
        <GlassPanel className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-display text-lg text-[#ECF6FA]">
                Audited Dataset Benchmarks &amp; Acceptance Gate (`/datasets`)
              </h3>
              <p className="mt-1 text-xs text-[#9BB4C7]">
                Models are registered only if held-out test MAE beats the best baseline by strictly more than cross-validation fold noise.
              </p>
            </div>
            <span className="rounded border border-[#8FD6E8]/25 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#2DE2E6]">
              {registry.validation_summary.length} evaluated
            </span>
          </div>
          <div className="mt-4 space-y-3">
            {registry.validation_summary.map((item, idx) => {
              const ev = item as {
                model_key?: string;
                title?: string;
                status?: string;
                verdict?: string;
                is_demo_trained?: boolean;
                test_mae?: number | null;
                test_r2?: number | null;
                best_baseline_name?: string | null;
                best_baseline_mae?: number | null;
                margin_vs_baseline?: number | null;
                cv_noise?: number | null;
                reason?: string | null;
                comparison_table?: Record<string, Record<string, unknown>>;
              };
              const isAccepted = ev.status === "registered" || ev.verdict === "adds_value";
              const isRejected = ev.status === "rejected" || ev.verdict === "no_better_than_baseline" || ev.verdict === "worse";
              return (
                <div
                  key={ev.model_key ?? idx}
                  className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[#ECF6FA]">{ev.title ?? ev.model_key}</span>
                      <span
                        className={`rounded border px-2 py-0.5 font-mono-tech text-[10px] ${
                          isAccepted
                            ? "border-[#7BD389]/45 bg-[#7BD389]/15 text-[#7BD389]"
                            : isRejected
                              ? "border-[#FFB454]/45 bg-[#FFB454]/15 text-[#FFB454]"
                              : "border-[#8FD6E8]/30 bg-[#071A2C] text-[#9BB4C7]"
                        }`}
                      >
                        {ev.status ?? "unknown"} · {ev.verdict ?? "n/a"}
                      </span>
                      {ev.is_demo_trained ? (
                        <span className="rounded border border-[#FFB454]/40 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFD18C]">
                          Surrogate / Demo
                        </span>
                      ) : (
                        <span className="rounded border border-[#2DE2E6]/40 px-2 py-0.5 font-mono-tech text-[10px] text-[#2DE2E6]">
                          Real `/datasets`
                        </span>
                      )}
                    </div>
                    {ev.test_mae !== null && ev.test_mae !== undefined ? (
                      <span className="font-mono-tech text-[11px] text-[#ECF6FA]">
                        Test MAE: {ev.test_mae} vs {ev.best_baseline_name} ({ev.best_baseline_mae}) · Margin:{" "}
                        {typeof ev.margin_vs_baseline === "number"
                          ? `${ev.margin_vs_baseline >= 0 ? "+" : ""}${ev.margin_vs_baseline}`
                          : "n/a"}{" "}
                        (noise {ev.cv_noise ?? "n/a"})
                      </span>
                    ) : null}
                  </div>
                  {ev.reason ? <p className="mt-1.5 text-[11px] text-[#9BB4C7]">{ev.reason}</p> : null}
                  {ev.comparison_table ? (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {Object.entries(ev.comparison_table).map(([cname, cvals]) => (
                        <span
                          key={cname}
                          className="rounded border border-[#8FD6E8]/15 bg-[#071A2C]/80 px-2 py-1 font-mono-tech text-[10px] text-[#A5BED0]"
                        >
                          {cname}: MAE={String(cvals.mae ?? "n/a")} · R2={String(cvals.r2 ?? "n/a")}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </GlassPanel>
      ) : null}

      {err ? (
        <div role="alert" className="rounded border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
          {err}
        </div>
      ) : null}

      <GlassPanel className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-mono-tech uppercase tracking-[0.14em] text-[#2DE2E6]">
            Data Drift Monitor ({drift.checked_rows ?? 0} feature rows checked)
          </span>
          {drift.drift_detected ? (
            <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/15 px-2.5 py-0.5 font-mono-tech text-[#FFB454]">
              Drift Flagged: {(drift.out_of_range_features || []).map((f) => f.feature).join(", ")}
            </span>
          ) : (
            <span className="rounded border border-[#7BD389]/40 bg-[#7BD389]/10 px-2.5 py-0.5 font-mono-tech text-[#7BD389]">
              Within Training Range
            </span>
          )}
        </div>
      </GlassPanel>

      <div className="space-y-4">
        {registry.items.map((m) => {
          const impData = Object.entries(m.feature_importance || {}).map(([name, val]) => ({
            feature: name,
            importance: Number((Number(val) * 100).toFixed(1)),
          }));
          return (
            <GlassPanel key={m.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Cpu className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
                    <h3 className="font-display text-lg text-[#ECF6FA]">{m.title}</h3>
                    <span className="rounded border border-[#8FD6E8]/25 px-2 py-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                      {m.model_key}:{m.version}
                    </span>
                    {m.is_demo_trained ? (
                      <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                        Demo-trained: not field validated
                      </span>
                    ) : null}
                    {m.is_active ? (
                      <span className="inline-flex items-center gap-1 rounded border border-[#7BD389]/45 bg-[#7BD389]/15 px-2 py-0.5 font-mono-tech text-[10px] text-[#7BD389]">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        <span>Active</span>
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-[#9BB4C7]">{m.algorithm} · {m.notes}</p>
                </div>

                {canActivate && !m.is_active ? (
                  <Button
                    variant="aqua"
                    size="sm"
                    onClick={() => void handleActivate(m.id)}
                    disabled={activatingId === m.id}
                  >
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                    <span>{t("activateModel")}</span>
                  </Button>
                ) : null}
              </div>

              <div className="mt-4 grid gap-4 md:grid-cols-12">
                <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3 md:col-span-6">
                  {Object.entries(m.metrics || {}).map(([k, v]) => (
                    <div key={k} className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 px-3 py-2">
                      <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">{k}</p>
                      <p className="mt-0.5 font-mono-tech text-sm text-[#ECF6FA]">{String(v)}</p>
                    </div>
                  ))}
                </div>

                <div className="h-40 md:col-span-6">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={impData} layout="vertical">
                      <CartesianGrid stroke="#173852" strokeDasharray="3 3" horizontal={false} />
                      <XAxis type="number" tick={{ fill: "#9BB4C7", fontSize: 10 }} unit="%" />
                      <YAxis dataKey="feature" type="category" width={125} tick={{ fill: "#9BB4C7", fontSize: 10 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#04121F",
                          borderColor: "rgba(45, 226, 230, 0.35)",
                          fontSize: "11px",
                        }}
                      />
                      <Bar dataKey="importance" name="Importance (%)" fill="#2DE2E6" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </GlassPanel>
          );
        })}
      </div>
    </div>
  );
}
