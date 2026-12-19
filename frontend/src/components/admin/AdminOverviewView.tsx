"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Cpu,
  Droplets,
  MapPin,
  Scale,
  ShieldCheck,
} from "lucide-react";
import { apiClient, type ReservoirGaugeSummary } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const LazyMapCanvas = dynamic(
  () => import("@/components/map/MapCanvas").then((m) => m.MapCanvas),
  { ssr: false }
);

function AnimatedReservoirGauge({ res }: { res: ReservoirGaugeSummary }) {
  const t = useTranslations("adminPortal");
  const { numFmt, intFmt } = useLocaleFormatters();
  const fillPct = Math.max(0, Math.min(100, res.live_fill_pct));
  const deadPct =
    res.dead_storage_mcm + res.live_capacity_mcm > 0
      ? Math.round((res.dead_storage_mcm / (res.dead_storage_mcm + res.live_capacity_mcm)) * 100)
      : 15;

  const toneColor =
    fillPct < 25 ? "#FFB454" : fillPct < 55 ? "#2DE2E6" : "#7BD389";

  return (
    <div className="q-panel flex flex-col justify-between rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-display text-base font-medium text-[#ECF6FA]">{res.name_en}</p>
          <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
            {res.code} {res.district_lgd_code ? `· LGD ${res.district_lgd_code}` : ""}
          </p>
        </div>
        <span
          className={`rounded-full border px-2 py-0.5 font-mono-tech text-[10px] uppercase ${
            res.freshness_status === "fresh"
              ? "border-[#7BD389]/40 bg-[#7BD389]/10 text-[#7BD389]"
              : "border-[#FFB454]/40 bg-[#FFB454]/10 text-[#FFB454]"
          }`}
        >
          {t(`overview.freshness.${res.freshness_status}`)}
        </span>
      </div>

      <div className="my-4 flex items-center gap-4">
        {/* Animated Tank Gauge */}
        <div
          className="q-tank-gauge relative h-28 w-14 shrink-0 overflow-hidden rounded-lg border border-[#8FD6E8]/25 bg-[#04121F]"
          role="img"
          aria-label={`${res.name_en} live storage ${fillPct}%`}
        >
          {/* Dead storage floor band */}
          <div
            style={{ height: `${Math.min(30, deadPct)}%` }}
            className="absolute inset-x-0 bottom-0 border-t border-dashed border-[#FFB454]/55 bg-[#FFB454]/15"
            title={t("overview.deadStorageLabel")}
          />
          {/* Live storage animated fill */}
          <div
            style={{
              height: `${Math.max(4, (fillPct / 100) * (100 - Math.min(30, deadPct)))}%`,
              bottom: `${Math.min(30, deadPct)}%`,
              backgroundColor: toneColor,
              opacity: 0.48,
            }}
            className="absolute inset-x-0 transition-all duration-700"
          />
          <span className="relative z-10 flex h-full items-center justify-center font-mono-tech text-xs font-bold text-[#ECF6FA]">
            {intFmt.format(fillPct)}%
          </span>
        </div>

        <div className="grid flex-1 grid-cols-2 gap-x-3 gap-y-2 text-xs">
          <div>
            <p className="text-[10px] text-[#9BB4C7]">{t("overview.liveStorage")}</p>
            <p className="font-mono-tech font-semibold text-[#ECF6FA]">
              {numFmt.format(res.live_storage_mcm)} / {numFmt.format(res.live_capacity_mcm)} MCM
            </p>
          </div>
          <div>
            <p className="text-[10px] text-[#9BB4C7]">{t("overview.deadStorageLabel")}</p>
            <p className="font-mono-tech text-[#FFB454]">{numFmt.format(res.dead_storage_mcm)} MCM</p>
          </div>
          <div>
            <p className="text-[10px] text-[#9BB4C7]">{t("overview.inflowOutflow")}</p>
            <p className="font-mono-tech text-[#ECF6FA]">
              +{intFmt.format(res.inflow_cusecs)} / -{intFmt.format(res.outflow_cusecs)} cusecs
            </p>
          </div>
          <div>
            <p className="text-[10px] text-[#9BB4C7]">{t("overview.daysRemainingEst")}</p>
            <p className="font-mono-tech text-[#2DE2E6]">
              {res.estimated_days_remaining != null
                ? `~${intFmt.format(res.estimated_days_remaining)} d`
                : t("overview.netInflowStable")}
            </p>
          </div>
        </div>
      </div>

      <ProvenanceBadge
        isDemo={res.is_demo}
        quality={res.quality}
        source={res.source}
        observedAt={res.observed_at}
      />
    </div>
  );
}

export function AdminOverviewView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { numFmt, dateFmt } = useLocaleFormatters();
  const [showStressMap, setShowStressMap] = React.useState(false);

  const overviewQuery = useQuery({
    queryKey: ["admin-overview", scopeDistrictLgd],
    queryFn: () => apiClient.getAdminOverview(scopeDistrictLgd),
    enabled: Boolean(user && user.role !== "farmer"),
  });

  const demandMapQuery = useQuery({
    queryKey: ["admin-overview-demand-map", scopeDistrictLgd ?? 510],
    queryFn: () =>
      apiClient.getRegionDemandSummary(scopeDistrictLgd ?? 510, {
        season: "kharif",
        scenario: "normal",
        year: 2025,
      }),
    enabled: showStressMap && Boolean(user && user.role !== "farmer"),
  });

  if (overviewQuery.isLoading) {
    return <AdminLoadingSkeleton rows={5} />;
  }

  if (overviewQuery.isError) {
    return (
      <AdminErrorState
        error={(overviewQuery.error as Error).message}
        onRetry={() => void overviewQuery.refetch()}
      />
    );
  }

  const data = overviewQuery.data;
  if (!data) {
    return (
      <AdminEmptyState
        title={t("overview.noDataTitle")}
        description={t("overview.noDataBody")}
      />
    );
  }

  const fairness = data.fairness_snapshot as {
    fairness_gini?: number;
    min_satisfaction_pct?: number;
    head_satisfaction_pct?: number;
    middle_satisfaction_pct?: number;
    tail_satisfaction_pct?: number;
    is_demo?: boolean;
  };

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      {/* Greeting & Attention Summary Banner */}
      <section className="q-panel rounded-2xl border border-[#2DE2E6]/25 bg-gradient-to-br from-[#071A2C] via-[#071A2C] to-[#0B243B] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#2DE2E6]">
              {data.scope_label} · {user?.role}
            </p>
            <h1 className="mt-1 font-display text-2xl font-semibold text-[#ECF6FA] sm:text-3xl">
              {t("overview.greeting", { name: user?.full_name || "Official" })}
            </h1>
            <p className="mt-1.5 text-sm text-[#9BB4C7]">
              {data.pending_attention_count > 0
                ? t("overview.attentionBanner", { count: data.pending_attention_count })
                : t("overview.allClearBanner")}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/admin/allocations"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-3 py-2 text-xs font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("overview.openApprovals")}</span>
            </Link>
            <Link
              href="/admin/water"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#8FD6E8]/25 bg-[#04121F]/60 px-3 py-2 text-xs text-[#ECF6FA] hover:border-[#2DE2E6]/50"
            >
              <Droplets className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("overview.openWaterAvailability")}</span>
            </Link>
          </div>
        </div>

        {/* Attention Action Cards */}
        {data.attention_items.length > 0 ? (
          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {data.attention_items.map((item) => (
              <Link
                key={item.key}
                href={item.href}
                className={`group flex items-start justify-between gap-3 rounded-xl border p-3.5 transition-colors ${
                  item.severity === "critical"
                    ? "border-red-400/40 bg-red-950/20 hover:border-red-300"
                    : item.severity === "warning"
                    ? "border-[#FFB454]/40 bg-[#FFB454]/10 hover:border-[#FFB454]"
                    : "border-[#2DE2E6]/35 bg-[#2DE2E6]/10 hover:border-[#2DE2E6]"
                }`}
              >
                <div>
                  <p className="text-xs font-semibold text-[#ECF6FA]">{item.title}</p>
                  <p className="mt-1 text-[11px] text-[#9BB4C7]">{item.detail}</p>
                </div>
                <ArrowUpRight className="h-4 w-4 shrink-0 text-[#9BB4C7] group-hover:text-[#ECF6FA]" aria-hidden="true" />
              </Link>
            ))}
          </div>
        ) : null}
      </section>

      {/* Reservoir Storage Gauges */}
      <section aria-labelledby="res-gauges-heading">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 id="res-gauges-heading" className="font-display text-lg font-medium text-[#ECF6FA]">
            {t("overview.reservoirHeading")}
          </h2>
          <Link href="/admin/water" className="font-mono-tech text-xs text-[#2DE2E6] hover:underline">
            {t("overview.viewFullTelemetry")} →
          </Link>
        </div>
        {data.reservoirs.length === 0 ? (
          <AdminEmptyState
            title={t("overview.noReservoirsTitle")}
            description={t("overview.noReservoirsBody")}
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {data.reservoirs.map((res) => (
              <AnimatedReservoirGauge key={res.id} res={res} />
            ))}
          </div>
        )}
      </section>

      {/* Approved Plan + Head-Tail Fairness + Lazy Map Preview */}
      <section className="grid gap-4 lg:grid-cols-12">
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-5">
          <div className="flex items-center gap-2 text-[#7BD389]">
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            <h2 className="font-display text-base font-medium text-[#ECF6FA]">
              {t("overview.approvedPlanHeading")}
            </h2>
          </div>
          {data.approved_plan ? (
            <div className="mt-3 space-y-3 text-xs">
              <p className="font-medium text-[#ECF6FA]">
                {String(data.approved_plan.title || data.approved_plan.run_code)}
              </p>
              <div className="grid grid-cols-2 gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 p-3 font-mono-tech">
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("overview.runCode")}</span>
                  <span className="text-[#2DE2E6]">{String(data.approved_plan.run_code)}</span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("overview.allocatedTotal")}</span>
                  <span>{numFmt.format(Number(data.approved_plan.total_allocated_mcm || 0))} MCM</span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("overview.farmerVisibility")}</span>
                  <span className={data.approved_plan.is_visible_to_farmers ? "text-[#7BD389]" : "text-[#FFB454]"}>
                    {data.approved_plan.is_visible_to_farmers ? t("common.published") : t("common.hidden")}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("overview.giniIndex")}</span>
                  <span>
                    {fairness.fairness_gini !== undefined
                      ? numFmt.format(fairness.fairness_gini)
                      : "—"}
                  </span>
                </div>
              </div>

              {/* Head / Middle / Tail Reach Equity Bars */}
              <div className="space-y-2 pt-1">
                <div className="flex items-center gap-1.5 font-mono-tech text-[11px] text-[#9BB4C7]">
                  <Scale className="h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
                  <span>{t("overview.fairnessReachTitle")}</span>
                </div>
                {(["head", "middle", "tail"] as const).map((reach) => {
                  const pct = Number(fairness[`${reach}_satisfaction_pct`] ?? 0);
                  return (
                    <div key={reach} className="space-y-1">
                      <div className="flex justify-between font-mono-tech text-[11px]">
                        <span className="uppercase text-[#9BB4C7]">{reach}</span>
                        <span className="text-[#ECF6FA]">{numFmt.format(pct)}%</span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-[#04121F]">
                        <div
                          style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                          className={`h-full rounded-full ${
                            reach === "tail" ? "bg-[#2DE2E6]" : "bg-[#7BD389]"
                          }`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
              <ProvenanceBadge
                isDemo={Boolean(data.approved_plan.is_demo)}
                quality={data.approved_plan.is_demo ? "demo_synthetic" : "estimated"}
              />
            </div>
          ) : (
            <p className="mt-3 text-xs text-[#9BB4C7]">{t("overview.noApprovedPlan")}</p>
          )}
        </div>

        {/* Compact Lazy-Loaded Mandal Stress & Plan Map Preview */}
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
              <h2 className="font-display text-base font-medium text-[#ECF6FA]">
                {t("overview.stressMapHeading")}
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowStressMap((s) => !s)}
                className="rounded-lg border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-2.5 py-1 font-mono-tech text-[11px] text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
              >
                {showStressMap ? t("overview.hideMapPreview") : t("overview.loadMapPreview")}
              </button>
              <Link href="/admin/map" className="font-mono-tech text-[11px] text-[#9BB4C7] hover:text-[#2DE2E6]">
                {t("overview.fullMap")} →
              </Link>
            </div>
          </div>
          <p className="mt-1 text-xs text-[#9BB4C7]">{t("overview.stressMapCaption")}</p>
          {showStressMap ? (
            <div className="mt-3 h-72 overflow-hidden rounded-xl border border-[#8FD6E8]/20">
              <LazyMapCanvas
                mode="admin"
                initialRegion={
                  scopeDistrictLgd
                    ? { level: "district", lgdCode: scopeDistrictLgd }
                    : { level: "district", lgdCode: 510 }
                }
                enabledLayers={["boundaries", "rivers", "reservoirs", "cropDemand"]}
                choroplethGeoJson={
                  demandMapQuery.data?.choropleth_geojson as unknown as GeoJSON.FeatureCollection | undefined
                }
                choroplethMode="demand_per_ha"
                hideRegionPanel
                className="h-72 w-full"
              />
            </div>
          ) : (
            <div className="mt-3 flex h-72 flex-col items-center justify-center rounded-xl border border-dashed border-[#8FD6E8]/25 bg-[#04121F]/60 p-6 text-center">
              <MapPin className="h-7 w-7 text-[#2DE2E6]/70" aria-hidden="true" />
              <p className="mt-2 text-xs text-[#9BB4C7]">{t("overview.lazyMapPlaceholder")}</p>
              <button
                type="button"
                onClick={() => setShowStressMap(true)}
                className="mt-3 rounded-lg border border-[#2DE2E6]/45 bg-[#2DE2E6]/15 px-3 py-1.5 font-mono-tech text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/25"
              >
                {t("overview.loadMapPreview")}
              </button>
            </div>
          )}
        </div>
      </section>

      {/* Latest Optimizer Runs & Audit Trail Preview */}
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
              <h2 className="font-display text-base font-medium text-[#ECF6FA]">
                {t("overview.recentRunsHeading")}
              </h2>
            </div>
            <Link href="/admin/allocations" className="font-mono-tech text-xs text-[#2DE2E6] hover:underline">
              {t("overview.viewAll")}
            </Link>
          </div>
          <div className="space-y-2">
            {data.recent_runs.map((run) => (
              <div
                key={String(run.id)}
                className="flex items-center justify-between gap-3 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 px-3 py-2 text-xs"
              >
                <div className="min-w-0">
                  <p className="truncate font-medium text-[#ECF6FA]">{String(run.title)}</p>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {String(run.run_code)} · {String(run.solver_mode)} ·{" "}
                    {dateFmt.format(new Date(String(run.created_at)))}
                  </p>
                </div>
                <span className="shrink-0 rounded-full border border-[#8FD6E8]/30 px-2 py-0.5 font-mono-tech text-[10px] text-[#2DE2E6]">
                  {String(run.status)}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-[#FFB454]" aria-hidden="true" />
              <h2 className="font-display text-base font-medium text-[#ECF6FA]">
                {t("overview.recentAuditHeading")}
              </h2>
            </div>
            {(user?.role === "super_admin" || user?.role === "auditor") ? (
              <Link href="/admin/audit" className="font-mono-tech text-xs text-[#2DE2E6] hover:underline">
                {t("overview.openAuditLedger")}
              </Link>
            ) : null}
          </div>
          {data.recent_audit.length === 0 ? (
            <p className="text-xs text-[#9BB4C7]">{t("overview.auditRestrictedNotice")}</p>
          ) : (
            <div className="space-y-2">
              {data.recent_audit.map((ev) => (
                <div
                  key={String(ev.id)}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <p className="truncate font-mono-tech text-[11px] text-[#ECF6FA]">
                      {String(ev.action)}
                    </p>
                    <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                      {String(ev.actor_role || "system")} · {dateFmt.format(new Date(String(ev.event_time)))}
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono-tech text-[10px] ${
                      ev.outcome === "allowed"
                        ? "bg-[#7BD389]/15 text-[#7BD389]"
                        : "bg-red-500/20 text-red-300"
                    }`}
                  >
                    {String(ev.outcome)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
