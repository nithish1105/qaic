"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { flexRender, type SortingState } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import { ArrowUpDown, Droplets, Gauge, PlusCircle, Waves } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type CanalFlowSummaryItem } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const manualObsSchema = z.object({
  storage_mcm: z.number().min(0).max(50000),
  water_level_m: z.number().min(-100).max(5000).optional(),
  inflow_cusecs: z.number().min(0).max(5000000),
  outflow_cusecs: z.number().min(0).max(5000000),
  reason: z.string().trim().min(5).max(500),
});

type ManualObsFormValues = z.infer<typeof manualObsSchema>;

export function WaterAvailabilityView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { numFmt, intFmt, dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const [selectedResId, setSelectedResId] = React.useState<string | null>(null);
  const [scenarioTab, setScenarioTab] = React.useState<"normal" | "dry" | "wet">("normal");
  const [canalSorting, setCanalSorting] = React.useState<SortingState>([]);
  const [saveNotice, setSaveNotice] = React.useState<string | null>(null);

  const canEnterManual = user?.role === "super_admin" || user?.role === "water_admin";

  const reservoirsQuery = useQuery({
    queryKey: ["water-reservoirs", scopeDistrictLgd],
    queryFn: () => apiClient.listReservoirGauges(scopeDistrictLgd),
  });

  const canalsQuery = useQuery({
    queryKey: ["water-canals"],
    queryFn: () => apiClient.listCanalFlowSummary(),
  });

  React.useEffect(() => {
    if (!selectedResId && reservoirsQuery.data && reservoirsQuery.data.length > 0) {
      setSelectedResId(reservoirsQuery.data[0].id);
    }
  }, [reservoirsQuery.data, selectedResId]);

  const detailQuery = useQuery({
    queryKey: ["water-reservoir-detail", selectedResId],
    queryFn: () => apiClient.getReservoirDetail(selectedResId!),
    enabled: Boolean(selectedResId),
  });

  const form = useForm<ManualObsFormValues>({
    resolver: zodResolver(manualObsSchema),
    defaultValues: {
      storage_mcm: 0,
      inflow_cusecs: 0,
      outflow_cusecs: 0,
      reason: "",
    },
  });

  React.useEffect(() => {
    if (detailQuery.data?.reservoir) {
      const r = detailQuery.data.reservoir;
      form.reset({
        storage_mcm: r.current_storage_mcm,
        water_level_m: r.water_level_m ?? undefined,
        inflow_cusecs: r.inflow_cusecs,
        outflow_cusecs: r.outflow_cusecs,
        reason: "",
      });
    }
  }, [detailQuery.data, form]);

  const manualMut = useMutation({
    mutationFn: (vals: ManualObsFormValues) =>
      apiClient.createManualReservoirObservation(selectedResId!, vals),
    onSuccess: async (res) => {
      setSaveNotice(t("water.manualSaved", { code: res.reservoir_code }));
      await queryClient.invalidateQueries({ queryKey: ["water-reservoirs"] });
      await queryClient.invalidateQueries({ queryKey: ["water-reservoir-detail", selectedResId] });
      await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
  });

  const canalColumns = React.useMemo<LegacyColumnDef<CanalFlowSummaryItem>[]>(
    () => [
      {
        accessorKey: "name_en",
        header: t("water.canalNameCol"),
        cell: ({ row }) => (
          <div>
            <p className="font-medium text-[#ECF6FA]">{row.original.name_en}</p>
            <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
              {row.original.code} · {row.original.hierarchy_type}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "design_capacity_cumecs",
        header: t("water.designCapCol"),
        cell: ({ row }) => (
          <span className="font-mono-tech">{numFmt.format(row.original.design_capacity_cumecs)} m³/s</span>
        ),
      },
      {
        accessorKey: "observed_flow_cumecs",
        header: t("water.observedFlowCol"),
        cell: ({ row }) => (
          <span className="font-mono-tech">
            {row.original.observed_flow_cumecs != null
              ? `${numFmt.format(row.original.observed_flow_cumecs)} m³/s`
              : "—"}
          </span>
        ),
      },
      {
        accessorKey: "utilization_pct",
        header: t("water.utilizationCol"),
        cell: ({ row }) =>
          row.original.utilization_pct != null
            ? `${numFmt.format(row.original.utilization_pct)}%`
            : "—",
      },
      {
        accessorKey: "anomaly_flag",
        header: t("water.statusCol"),
        cell: ({ row }) => {
          const flag = row.original.anomaly_flag;
          if (!flag) {
            return (
              <span className="rounded-full bg-[#7BD389]/15 px-2 py-0.5 font-mono-tech text-[10px] text-[#7BD389]">
                {t("water.normalFlow")}
              </span>
            );
          }
          return (
            <span className="rounded-full bg-[#FFB454]/15 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
              {flag}
            </span>
          );
        },
      },
    ],
    [numFmt, t]
  );

  const canalTable = useLegacyTable({
    data: canalsQuery.data || [],
    columns: canalColumns,
    state: { sorting: canalSorting },
    onSortingChange: setCanalSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (reservoirsQuery.isLoading) {
    return <AdminLoadingSkeleton rows={4} />;
  }

  if (reservoirsQuery.isError) {
    return (
      <AdminErrorState
        error={(reservoirsQuery.error as Error).message}
        onRetry={() => void reservoirsQuery.refetch()}
      />
    );
  }

  const reservoirs = reservoirsQuery.data || [];
  const detail = detailQuery.data;
  const forecastMap = (detail?.scenario_forecast || {}) as Record<
    string,
    { projected_4w_live_mcm?: number; projected_fill_pct?: number; is_estimate?: boolean }
  >;
  const activeScenario = forecastMap[scenarioTab];

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("water.title")}</h1>
        <p className="mt-1 text-sm text-[#9BB4C7]">{t("water.subtitle")}</p>
      </div>

      {/* Reservoir Selector Grid */}
      {reservoirs.length === 0 ? (
        <AdminEmptyState title={t("water.emptyTitle")} description={t("water.emptyBody")} />
      ) : (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {reservoirs.map((r) => {
            const active = r.id === selectedResId;
            return (
              <button
                key={r.id}
                type="button"
                onClick={() => {
                  setSelectedResId(r.id);
                  setSaveNotice(null);
                }}
                className={`q-panel rounded-xl border p-4 text-left transition-colors ${
                  active
                    ? "border-[#2DE2E6] bg-[#0B243B]"
                    : "border-[#8FD6E8]/20 bg-[#071A2C]/80 hover:border-[#2DE2E6]/45"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-display text-base font-medium text-[#ECF6FA]">{r.name_en}</span>
                  <span className="font-mono-tech text-xs font-bold text-[#2DE2E6]">
                    {intFmt.format(r.live_fill_pct)}%
                  </span>
                </div>
                <p className="mt-1 font-mono-tech text-xs text-[#9BB4C7]">
                  {numFmt.format(r.current_storage_mcm)} MCM total ({numFmt.format(r.live_storage_mcm)} live)
                </p>
                <ProvenanceBadge isDemo={r.is_demo} quality={r.quality} className="mt-2" />
              </button>
            );
          })}
        </div>
      )}

      {/* Selected Reservoir Deep Dive + YoY Comparison + Manual Entry */}
      {detail ? (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="q-panel space-y-4 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Waves className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
                <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                  {detail.reservoir.name_en} — {t("water.historyHeading")}
                </h2>
              </div>
              <div className="inline-flex rounded-lg border border-[#8FD6E8]/20 bg-[#04121F] p-1">
                {(["dry", "normal", "wet"] as const).map((sc) => (
                  <button
                    key={sc}
                    type="button"
                    onClick={() => setScenarioTab(sc)}
                    className={`rounded-md px-2.5 py-1 font-mono-tech text-[11px] uppercase ${
                      scenarioTab === sc
                        ? "bg-[#2DE2E6]/20 text-[#2DE2E6]"
                        : "text-[#9BB4C7] hover:text-[#ECF6FA]"
                    }`}
                  >
                    {sc}
                  </button>
                ))}
              </div>
            </div>

            {activeScenario ? (
              <div className="rounded-xl border border-[#2DE2E6]/30 bg-[#2DE2E6]/10 p-3 text-xs">
                <p className="font-semibold text-[#ECF6FA]">
                  {t("water.forecast7d", {
                    scenario: scenarioTab.toUpperCase(),
                    mcm: numFmt.format(activeScenario.projected_4w_live_mcm ?? 0),
                  })}
                </p>
                <p className="mt-0.5 text-[11px] text-[#9BB4C7]">
                  Projected fill: {numFmt.format(activeScenario.projected_fill_pct ?? 0)}% (Estimated hydrology outlook)
                </p>
              </div>
            ) : null}

            {/* Recent Observations vs Last Year */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <h3 className="font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                  {t("water.recentReadings")}
                </h3>
                <div className="mt-2 space-y-2">
                  {(detail.observations ?? []).slice(-6).reverse().map((o, i) => (
                    <div
                      key={String(o.id || i)}
                      className="flex items-center justify-between rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-mono-tech font-medium text-[#ECF6FA]">
                          {numFmt.format(Number(o.storage_mcm || 0))} MCM
                        </span>
                        <span className="block font-mono-tech text-[10px] text-[#9BB4C7]">
                          {String(o.source || "")} · {String(o.quality || "")}
                        </span>
                      </div>
                      <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
                        {o.observed_at ? dateFmt.format(new Date(String(o.observed_at))) : ""}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                  {t("water.yoyHeading")}
                </h3>
                <div className="mt-2 space-y-2">
                  {(detail.historical_comparison ?? []).length === 0 ? (
                    <p className="text-xs text-[#9BB4C7]">{t("water.noYoyData")}</p>
                  ) : (
                    (detail.historical_comparison ?? []).slice(-6).reverse().map((o, i) => (
                      <div
                        key={String(o.year || i)}
                        className="flex items-center justify-between rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2 text-xs"
                      >
                        <span className="font-mono-tech text-[#FFB454]">
                          {numFmt.format(Number(o.mean_storage_mcm || 0))} MCM
                        </span>
                        <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
                          {String(o.year || "")} ({String(o.observations || 0)} obs)
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Audited Manual Telemetry Form */}
          <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-5">
            <div className="flex items-center gap-2">
              <PlusCircle className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
              <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                {t("water.manualFormTitle")}
              </h2>
            </div>
            <p className="mt-1 text-xs text-[#9BB4C7]">{t("water.manualFormSubtitle")}</p>

            {canEnterManual ? (
              <form
                onSubmit={form.handleSubmit((vals) => manualMut.mutate(vals))}
                className="mt-4 space-y-3"
              >
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="manual-storage" className="block text-xs text-[#9BB4C7]">
                      {t("water.storageMcmLabel")}
                    </label>
                    <input
                      id="manual-storage"
                      type="number"
                      step="0.01"
                      {...form.register("storage_mcm", { valueAsNumber: true })}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#ECF6FA]"
                    />
                    {form.formState.errors.storage_mcm ? (
                      <p className="mt-1 text-[11px] text-red-300">
                        {form.formState.errors.storage_mcm.message}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <label htmlFor="manual-level" className="block text-xs text-[#9BB4C7]">
                      {t("water.waterLevelLabel")}
                    </label>
                    <input
                      id="manual-level"
                      type="number"
                      step="0.01"
                      {...form.register("water_level_m", {
                        setValueAs: (v) => (v === "" || v === null || v === undefined ? undefined : Number(v)),
                      })}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#ECF6FA]"
                    />
                  </div>
                  <div>
                    <label htmlFor="manual-inflow" className="block text-xs text-[#9BB4C7]">
                      {t("water.inflowCusecsLabel")}
                    </label>
                    <input
                      id="manual-inflow"
                      type="number"
                      step="1"
                      {...form.register("inflow_cusecs", { valueAsNumber: true })}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#ECF6FA]"
                    />
                  </div>
                  <div>
                    <label htmlFor="manual-outflow" className="block text-xs text-[#9BB4C7]">
                      {t("water.outflowCusecsLabel")}
                    </label>
                    <input
                      id="manual-outflow"
                      type="number"
                      step="1"
                      {...form.register("outflow_cusecs", { valueAsNumber: true })}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#ECF6FA]"
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="manual-reason" className="block text-xs text-[#9BB4C7]">
                    {t("water.reasonLabel")}
                  </label>
                  <textarea
                    id="manual-reason"
                    rows={2}
                    {...form.register("reason")}
                    placeholder={t("water.reasonPlaceholder")}
                    className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                  />
                  {form.formState.errors.reason ? (
                    <p className="mt-1 text-[11px] text-red-300">
                      {form.formState.errors.reason.message}
                    </p>
                  ) : null}
                </div>

                {manualMut.isError ? (
                  <p className="text-xs text-red-300">{(manualMut.error as Error).message}</p>
                ) : null}
                {saveNotice ? <p className="text-xs text-[#7BD389]">{saveNotice}</p> : null}

                <Button type="submit" disabled={manualMut.isPending} className="w-full">
                  <Droplets className="mr-2 h-4 w-4" aria-hidden="true" />
                  {manualMut.isPending ? t("actions.saving") : t("water.submitManualBtn")}
                </Button>
              </form>
            ) : (
              <p className="mt-4 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 p-3 text-xs text-[#9BB4C7]">
                {t("water.readOnlyManualNotice")}
              </p>
            )}
          </div>
        </div>
      ) : null}

      {/* Canal Flows vs Design Capacity Table */}
      <section className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
        <div className="mb-3 flex items-center gap-2">
          <Gauge className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
          <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
            {t("water.canalsTableHeading")}
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead>
              {canalTable.getHeaderGroups().map((hg) => (
                <tr key={hg.id} className="border-b border-[#8FD6E8]/15 text-[#9BB4C7]">
                  {hg.headers.map((header) => (
                    <th key={header.id} className="px-3 py-2.5 font-mono-tech text-[11px] uppercase">
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className="inline-flex items-center gap-1 hover:text-[#ECF6FA]"
                      >
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10">
              {canalTable.getRowModel().rows.map((row) => (
                <tr key={row.id} className="hover:bg-[#0B243B]/50">
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3 py-2.5">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
