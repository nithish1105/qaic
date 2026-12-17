"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { ArrowLeftRight, Gauge, Radio, ShieldCheck } from "lucide-react";
import { apiClient } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

export function GroundwaterShellView() {
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();

  const sourcesQuery = useQuery({
    queryKey: ["imports-sources"],
    queryFn: () => apiClient.listImportSources(),
  });

  if (sourcesQuery.isLoading) return <AdminLoadingSkeleton rows={3} />;
  if (sourcesQuery.isError) {
    return (
      <AdminErrorState
        error={(sourcesQuery.error as Error).message}
        onRetry={() => void sourcesQuery.refetch()}
      />
    );
  }

  const runs = sourcesQuery.data?.ingestion_runs || [];

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#7BD389]/45 bg-[#7BD389]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#7BD389]">
            <Radio className="h-3 w-3" aria-hidden="true" />
            {t("shells.liveModuleBadge")}
          </span>
          <h1 className="mt-2 font-display text-2xl font-semibold text-[#ECF6FA]">
            {t("shells.groundwaterTitle")}
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[#9BB4C7]">{t("shells.groundwaterBody")}</p>
        </div>
        <Link
          href="/admin/imports"
          className="rounded-lg border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-3 py-2 text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
        >
          {t("shells.uploadGroundwaterCsv")}
        </Link>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <Gauge className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
          <h2 className="mt-3 font-display text-base font-medium text-[#ECF6FA]">
            {t("shells.gwCard1Title")}
          </h2>
          <p className="mt-1 text-xs text-[#9BB4C7]">{t("shells.gwCard1Body")}</p>
        </div>
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <Radio className="h-5 w-5 text-[#7BD389]" aria-hidden="true" />
          <h2 className="mt-3 font-display text-base font-medium text-[#ECF6FA]">
            {t("shells.gwCard2Title")}
          </h2>
          <p className="mt-1 text-xs text-[#9BB4C7]">{t("shells.gwCard2Body")}</p>
        </div>
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <ShieldCheck className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
          <h2 className="mt-3 font-display text-base font-medium text-[#ECF6FA]">
            {t("shells.gwCard3Title")}
          </h2>
          <p className="mt-1 text-xs text-[#9BB4C7]">{t("shells.gwCard3Body")}</p>
        </div>
      </div>

      <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
        <h2 className="font-display text-base font-medium text-[#ECF6FA]">
          {t("shells.recentTelemetryFeeds")}
        </h2>
        <div className="mt-3 space-y-2">
          {runs.slice(0, 6).map((r, i) => (
            <div
              key={String(r.id || i)}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2 text-xs"
            >
              <div>
                <span className="font-mono-tech text-[#2DE2E6]">{String(r.connector_key)}</span>
                <p className="text-[11px] text-[#9BB4C7]">{String(r.notes || "")}</p>
              </div>
              <ProvenanceBadge
                isDemo={Boolean(r.is_demo)}
                quality={String(r.quality_badge || "demo_synthetic")}
                observedAt={r.finished_at ? dateFmt.format(new Date(String(r.finished_at))) : null}
              />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function TransferScenariosShellView() {
  const { scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");

  const graphQuery = useQuery({
    queryKey: ["transfers-graph", scopeDistrictLgd],
    queryFn: () => apiClient.getNetworkGraph({ district_lgd: scopeDistrictLgd }),
  });

  const constraintsQuery = useQuery({
    queryKey: ["transfers-constraints"],
    queryFn: () => apiClient.listConstraints(),
  });

  if (graphQuery.isLoading) return <AdminLoadingSkeleton rows={3} />;
  if (graphQuery.isError) {
    return (
      <AdminErrorState
        error={(graphQuery.error as Error).message}
        onRetry={() => void graphQuery.refetch()}
      />
    );
  }

  const transfers = graphQuery.data?.transfer_links || [];
  const constraints = constraintsQuery.data || [];

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#7BD389]/45 bg-[#7BD389]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#7BD389]">
            <ArrowLeftRight className="h-3 w-3" aria-hidden="true" />
            {t("shells.liveModuleBadge")}
          </span>
          <h1 className="mt-2 font-display text-2xl font-semibold text-[#ECF6FA]">
            {t("shells.transfersTitle")}
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[#9BB4C7]">{t("shells.transfersBody")}</p>
        </div>
        <Link
          href="/admin/network"
          className="rounded-lg border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-3 py-2 text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
        >
          {t("shells.openNetworkGraph")}
        </Link>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <h2 className="font-display text-base font-medium text-[#ECF6FA]">
            {t("shells.configuredCorridors")} ({transfers.length})
          </h2>
          <div className="mt-3 space-y-2.5">
            {transfers.map((tr) => (
              <div
                key={tr.id}
                className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-[#ECF6FA]">{tr.name_en}</span>
                  <span className="font-mono-tech text-[#2DE2E6]">
                    {tr.max_transfer_m3s ?? 0} m³/s · {Math.round((tr.loss_fraction ?? 0) * 100)}% loss
                  </span>
                </div>
                <p className="mt-1 font-mono-tech text-[10px] text-[#9BB4C7]">
                  {tr.code} · max {tr.max_transfer_mcm_day} MCM/day
                </p>
                <ProvenanceBadge isDemo={tr.is_demo} className="mt-2" />
              </div>
            ))}
          </div>
        </div>

        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
          <h2 className="font-display text-base font-medium text-[#ECF6FA]">
            {t("shells.tribunalConstraints")} ({constraints.length})
          </h2>
          <div className="mt-3 space-y-2.5">
            {constraints.map((c) => (
              <div
                key={c.id}
                className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs"
              >
                <p className="font-medium text-[#ECF6FA]">{c.title}</p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">
                  {c.original_limit_value} {c.original_unit} ({c.period})
                </p>
                <span className="mt-1.5 inline-block font-mono-tech text-[10px] text-[#FFB454]">
                  {c.constraint_type}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
