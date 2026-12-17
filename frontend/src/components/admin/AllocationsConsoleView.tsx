"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { flexRender } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getPaginationRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import {
  CheckCircle2,
  Cpu,
  Download,
  GitCompareArrows,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type OptimizerRunHeaderItem } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const approvalActionSchema = z.object({
  comment: z.string().trim().min(5).max(1000),
});

type ApprovalActionValues = z.infer<typeof approvalActionSchema>;

export function AllocationsConsoleView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { numFmt, dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = React.useState<string>("");
  const [searchQ, setSearchQ] = React.useState("");
  const [selectedRunId, setSelectedRunId] = React.useState<string | null>(null);
  const [detailTab, setDetailTab] = React.useState<"villages" | "diff" | "approvals">("villages");
  const [actionMsg, setActionMsg] = React.useState<string | null>(null);
  const [actionErr, setActionErr] = React.useState<string | null>(null);

  const runsQuery = useQuery({
    queryKey: ["alloc-runs", scopeDistrictLgd, statusFilter],
    queryFn: () => apiClient.listOptimizerRuns(scopeDistrictLgd, statusFilter || undefined),
  });

  const filteredRuns = React.useMemo(() => {
    const list = runsQuery.data || [];
    const q = searchQ.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (r) =>
        r.title.toLowerCase().includes(q) ||
        r.run_code.toLowerCase().includes(q) ||
        r.solver_mode.toLowerCase().includes(q)
    );
  }, [runsQuery.data, searchQ]);

  const approvedBaseline = React.useMemo(
    () => (runsQuery.data || []).find((r) => r.status === "approved") || null,
    [runsQuery.data]
  );

  React.useEffect(() => {
    if (filteredRuns.length > 0 && !filteredRuns.some((r) => r.id === selectedRunId)) {
      setSelectedRunId(filteredRuns[0].id);
    }
  }, [filteredRuns, selectedRunId]);

  const selectedRun = React.useMemo(
    () => (runsQuery.data || []).find((r) => r.id === selectedRunId) || null,
    [runsQuery.data, selectedRunId]
  );

  const resultsQuery = useQuery({
    queryKey: ["alloc-results", selectedRunId],
    queryFn: () => apiClient.getOptimizerResults(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const approvalsQuery = useQuery({
    queryKey: ["alloc-approvals", selectedRunId],
    queryFn: () => apiClient.getOptimizerRunApprovals(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const baselineResultsQuery = useQuery({
    queryKey: ["alloc-results", approvedBaseline?.id],
    queryFn: () => apiClient.getOptimizerResults(approvedBaseline!.id),
    enabled: Boolean(
      detailTab === "diff" && approvedBaseline && approvedBaseline.id !== selectedRunId
    ),
  });

  const compareQuery = useQuery({
    queryKey: ["alloc-compare", selectedRunId, approvedBaseline?.id],
    queryFn: () =>
      apiClient.compareOptimizerRuns([selectedRunId!, approvedBaseline!.id]),
    enabled: Boolean(
      detailTab === "diff" &&
        selectedRunId &&
        approvedBaseline &&
        approvedBaseline.id !== selectedRunId
    ),
  });

  const form = useForm<ApprovalActionValues>({
    resolver: zodResolver(approvalActionSchema),
    defaultValues: { comment: "" },
  });

  const scopes = user?.district_scopes ?? [];
  const canApprove =
    user?.role === "water_admin" &&
    (scopes.length === 0 ||
      selectedRun?.scope_district_lgd === null ||
      scopes.includes(selectedRun?.scope_district_lgd ?? -1));

  async function refreshRuns() {
    await queryClient.invalidateQueries({ queryKey: ["alloc-runs"] });
    await queryClient.invalidateQueries({ queryKey: ["alloc-approvals", selectedRunId] });
    await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
  }

  const approveMut = useMutation({
    mutationFn: (vals: ApprovalActionValues) =>
      apiClient.approveOptimizerRun(selectedRunId!, {
        comment: vals.comment,
        allow_drinking_override: false,
      }),
    onSuccess: async (updated) => {
      setActionErr(null);
      setActionMsg(t("allocations.statusUpdated", { status: updated.status }));
      form.reset({ comment: "" });
      await refreshRuns();
    },
    onError: (err) => setActionErr((err as Error).message),
  });

  const rejectMut = useMutation({
    mutationFn: (vals: ApprovalActionValues) =>
      apiClient.rejectOptimizerRun(selectedRunId!, {
        comment: vals.comment,
        allow_drinking_override: false,
      }),
    onSuccess: async (updated) => {
      setActionErr(null);
      setActionMsg(t("allocations.statusUpdated", { status: updated.status }));
      form.reset({ comment: "" });
      await refreshRuns();
    },
    onError: (err) => setActionErr((err as Error).message),
  });

  const withdrawMut = useMutation({
    mutationFn: (vals: ApprovalActionValues) =>
      apiClient.withdrawOptimizerRun(selectedRunId!, {
        comment: vals.comment,
        allow_drinking_override: false,
      }),
    onSuccess: async (updated) => {
      setActionErr(null);
      setActionMsg(t("allocations.statusUpdated", { status: updated.status }));
      form.reset({ comment: "" });
      await refreshRuns();
    },
    onError: (err) => setActionErr((err as Error).message),
  });

  const columns = React.useMemo<LegacyColumnDef<OptimizerRunHeaderItem>[]>(
    () => [
      {
        accessorKey: "run_code",
        header: t("allocations.colCode"),
        cell: ({ row }) => (
          <div>
            <p className="font-mono-tech text-xs font-semibold text-[#2DE2E6]">
              {row.original.run_code}
            </p>
            <p className="max-w-[220px] truncate text-xs text-[#ECF6FA]">{row.original.title}</p>
          </div>
        ),
      },
      {
        accessorKey: "scenario",
        header: t("allocations.colScenario"),
        cell: ({ row }) => (
          <span className="font-mono-tech text-[11px] uppercase text-[#9BB4C7]">
            {row.original.season} / {row.original.scenario} · {row.original.solver_mode}
          </span>
        ),
      },
      {
        accessorKey: "total_allocated_mcm",
        header: t("allocations.colVolume"),
        cell: ({ row }) => (
          <span className="font-mono-tech text-xs">
            {numFmt.format(row.original.total_allocated_mcm ?? 0)} MCM
            {row.original.requires_two_person_approval ? (
              <span className="ml-1.5 rounded border border-[#FFB454]/45 px-1 font-mono-tech text-[9px] text-[#FFB454]">
                2-SIGN
              </span>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "status",
        header: t("allocations.colStatus"),
        cell: ({ row }) => {
          const st = row.original.status;
          const badge =
            st === "approved"
              ? "border-[#7BD389]/45 bg-[#7BD389]/10 text-[#7BD389]"
              : st === "awaiting_second_approval"
              ? "border-[#FFB454]/50 bg-[#FFB454]/15 text-[#FFB454]"
              : st === "withdrawn" || st === "rejected"
              ? "border-red-400/45 bg-red-950/30 text-red-200"
              : "border-[#2DE2E6]/40 bg-[#2DE2E6]/10 text-[#2DE2E6]";
          return (
            <span className={`rounded-full border px-2 py-0.5 font-mono-tech text-[10px] ${badge}`}>
              {st}
            </span>
          );
        },
      },
    ],
    [numFmt, t]
  );

  const table = useLegacyTable({
    data: filteredRuns,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageIndex: 0, pageSize: 8 } },
  });

  if (runsQuery.isLoading) return <AdminLoadingSkeleton rows={4} />;
  if (runsQuery.isError) {
    return (
      <AdminErrorState
        error={(runsQuery.error as Error).message}
        onRetry={() => void runsQuery.refetch()}
      />
    );
  }

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">
            {t("allocations.title")}
          </h1>
          <p className="mt-1 text-sm text-[#9BB4C7]">{t("allocations.subtitle")}</p>
        </div>
        <Link
          href="/admin/optimizer"
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-3 py-2 text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
        >
          <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t("allocations.openOptimizerBtn")}</span>
        </Link>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={searchQ}
          onChange={(e) => setSearchQ(e.target.value)}
          placeholder={t("allocations.searchPlaceholder")}
          aria-label={t("allocations.searchPlaceholder")}
          className="w-64 rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-xs text-[#ECF6FA]"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label={t("allocations.filterStatusLabel")}
          className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
        >
          <option value="">{t("allocations.allStatuses")}</option>
          <option value="completed_pending_approval">completed_pending_approval</option>
          <option value="awaiting_second_approval">awaiting_second_approval</option>
          <option value="approved">approved</option>
          <option value="rejected">rejected</option>
          <option value="withdrawn">withdrawn</option>
        </select>
      </div>

      {filteredRuns.length === 0 ? (
        <AdminEmptyState
          title={t("allocations.emptyTitle")}
          description={t("allocations.emptyBody")}
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Plan List Table */}
          <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4 lg:col-span-5">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id} className="border-b border-[#8FD6E8]/15 text-[#9BB4C7]">
                      {hg.headers.map((h) => (
                        <th key={h.id} className="px-2 py-2 font-mono-tech text-[10px] uppercase">
                          {flexRender(h.column.columnDef.header, h.getContext())}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-[#8FD6E8]/10">
                  {table.getRowModel().rows.map((row) => {
                    const active = row.original.id === selectedRunId;
                    return (
                      <tr
                        key={row.id}
                        onClick={() => {
                          setSelectedRunId(row.original.id);
                          setActionMsg(null);
                          setActionErr(null);
                        }}
                        className={`cursor-pointer transition-colors ${
                          active ? "bg-[#2DE2E6]/12" : "hover:bg-[#0B243B]/60"
                        }`}
                      >
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="px-2 py-2.5">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex items-center justify-between text-xs text-[#9BB4C7]">
              <span>
                {t("common.pageOf", {
                  page: table.getState().pagination.pageIndex + 1,
                  total: Math.max(1, table.getPageCount()),
                })}
              </span>
              <div className="flex gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={!table.getCanPreviousPage()}
                  onClick={() => table.previousPage()}
                >
                  {t("actions.back")}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={!table.getCanNextPage()}
                  onClick={() => table.nextPage()}
                >
                  {t("actions.next")}
                </Button>
              </div>
            </div>
          </div>

          {/* Selected Plan Inspector + Two-Person Sign-off */}
          {selectedRun ? (
            <div className="q-panel space-y-5 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-7">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <span className="font-mono-tech text-[11px] text-[#2DE2E6]">
                    {selectedRun.run_code} · {dateFmt.format(new Date(selectedRun.created_at))}
                  </span>
                  <h2 className="mt-0.5 font-display text-xl font-semibold text-[#ECF6FA]">
                    {selectedRun.title}
                  </h2>
                  <ProvenanceBadge
                    isDemo={selectedRun.is_demo}
                    quality={selectedRun.is_demo ? "demo_synthetic" : "estimated"}
                    className="mt-2"
                  />
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void apiClient.downloadBinary(
                      apiClient.optimizerPlanPdfUrl(selectedRun.id),
                      `${selectedRun.run_code}_allocation_plan.pdf`
                    )
                  }
                >
                  <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {t("allocations.exportPdfBtn")}
                </Button>
              </div>

              {/* Governance Summary Banner */}
              <div className="grid grid-cols-2 gap-3 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs sm:grid-cols-4">
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("allocations.colStatus")}</span>
                  <span className="font-mono-tech font-semibold text-[#2DE2E6]">
                    {selectedRun.status}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("allocations.colVolume")}</span>
                  <span className="font-mono-tech">
                    {numFmt.format(selectedRun.total_allocated_mcm ?? 0)} MCM
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("allocations.twoPersonReq")}</span>
                  <span className="font-mono-tech text-[#FFB454]">
                    {selectedRun.requires_two_person_approval
                      ? `${selectedRun.approval_count ?? 0} / 2`
                      : `${selectedRun.approval_count ?? 0} / 1`}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">{t("overview.farmerVisibility")}</span>
                  <span className={selectedRun.is_visible_to_farmers ? "text-[#7BD389]" : "text-[#9BB4C7]"}>
                    {selectedRun.is_visible_to_farmers ? t("common.published") : t("common.hidden")}
                  </span>
                </div>
              </div>

              {/* Tabs */}
              <div className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-2">
                {(["villages", "diff", "approvals"] as const).map((tabKey) => (
                  <button
                    key={tabKey}
                    type="button"
                    onClick={() => setDetailTab(tabKey)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                      detailTab === tabKey
                        ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                        : "text-[#9BB4C7] hover:text-[#ECF6FA]"
                    }`}
                  >
                    {t(`allocations.tabs.${tabKey}`)}
                  </button>
                ))}
              </div>

              {detailTab === "villages" ? (
                <div className="max-h-72 overflow-auto rounded-lg border border-[#8FD6E8]/15">
                  <table className="w-full min-w-[540px] text-left text-xs">
                    <thead className="sticky top-0 bg-[#04121F] text-[#9BB4C7]">
                      <tr>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">LGD</th>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">Village</th>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">Reach</th>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">Demand</th>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">Allocated</th>
                        <th className="px-3 py-2 font-mono-tech text-[10px] uppercase">Satisfied</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#8FD6E8]/10">
                      {(resultsQuery.data?.villages || []).map((v) => (
                        <tr key={v.village_lgd_code}>
                          <td className="px-3 py-2 font-mono-tech text-[#9BB4C7]">{v.village_lgd_code}</td>
                          <td className="px-3 py-2 text-[#ECF6FA]">{v.village_name_en || "-"}</td>
                          <td className="px-3 py-2 font-mono-tech uppercase">{v.reach_position || "-"}</td>
                          <td className="px-3 py-2 font-mono-tech">{numFmt.format(v.demand_mcm)}</td>
                          <td className="px-3 py-2 font-mono-tech text-[#2DE2E6]">
                            {numFmt.format(v.allocated_mcm)}
                          </td>
                          <td className="px-3 py-2 font-mono-tech">{numFmt.format(v.satisfaction_pct)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}

              {detailTab === "diff" ? (
                <div className="space-y-3 text-xs">
                  {!approvedBaseline || approvedBaseline.id === selectedRun.id ? (
                    <p className="text-[#9BB4C7]">{t("allocations.noBaselineDiff")}</p>
                  ) : compareQuery.data ? (
                    <>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {compareQuery.data.deltas.map((d, idx) => (
                          <div
                            key={idx}
                            className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 font-mono-tech text-[11px]"
                          >
                            <p className="font-semibold text-[#2DE2E6]">{String(d.run_code)}</p>
                            <p className="mt-1 text-[#9BB4C7]">
                              Obj Δ: {String(d.objective_delta)} · Gini Δ: {String(d.gini_delta)} · Min-Sat Δ:{" "}
                              {String(d.min_satisfaction_delta_pct)}%
                            </p>
                          </div>
                        ))}
                      </div>
                      <div className="max-h-64 overflow-auto rounded-lg border border-[#8FD6E8]/15">
                        <table className="w-full text-left text-xs">
                          <thead className="sticky top-0 bg-[#04121F] text-[#9BB4C7]">
                            <tr>
                              <th className="px-3 py-2">Village</th>
                              <th className="px-3 py-2">{selectedRun.run_code}</th>
                              <th className="px-3 py-2">{approvedBaseline.run_code}</th>
                              <th className="px-3 py-2">Delta</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[#8FD6E8]/10">
                            {(resultsQuery.data?.villages || []).slice(0, 35).map((v) => {
                              const baseMap = new Map(
                                (baselineResultsQuery.data?.villages || []).map((bv) => [
                                  bv.village_lgd_code,
                                  bv.allocated_mcm,
                                ])
                              );
                              const bVal = baseMap.get(v.village_lgd_code) ?? 0;
                              const delta = v.allocated_mcm - bVal;
                              return (
                                <tr key={v.village_lgd_code}>
                                  <td className="px-3 py-2">
                                    {v.village_name_en || v.village_lgd_code}
                                  </td>
                                  <td className="px-3 py-2 font-mono-tech">
                                    {numFmt.format(v.allocated_mcm)}
                                  </td>
                                  <td className="px-3 py-2 font-mono-tech">{numFmt.format(bVal)}</td>
                                  <td
                                    className={`px-3 py-2 font-mono-tech ${
                                      delta >= 0 ? "text-[#7BD389]" : "text-[#FFB454]"
                                    }`}
                                  >
                                    {delta >= 0 ? "+" : ""}
                                    {numFmt.format(delta)}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </>
                  ) : (
                    <p className="text-[#9BB4C7]">{t("allocations.loadingDiff")}</p>
                  )}
                </div>
              ) : null}

              {detailTab === "approvals" ? (
                <div className="space-y-2">
                  {(approvalsQuery.data?.items || []).length === 0 ? (
                    <p className="text-xs text-[#9BB4C7]">{t("allocations.noSignaturesYet")}</p>
                  ) : (
                    (approvalsQuery.data?.items || []).map((ap, i) => (
                      <div
                        key={String(ap.id || i)}
                        className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-tech font-semibold uppercase text-[#7BD389]">
                            {String(ap.decision)} · {String(ap.approver_name || ap.approved_by)}
                          </span>
                          <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
                            {ap.decided_at ? dateFmt.format(new Date(String(ap.decided_at))) : ""}
                          </span>
                        </div>
                        <p className="mt-1 text-[#ECF6FA]">{String(ap.justification || "")}</p>
                        <p className="mt-1 truncate font-mono-tech text-[10px] text-[#9BB4C7]">
                          SHA-256: {String(ap.signature_hash || "")}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              ) : null}

              {/* Human Approval / Reject / Withdraw Controls (water_admin only) */}
              {canApprove ? (
                <form
                  onSubmit={(e) => e.preventDefault()}
                  className="space-y-3 rounded-xl border border-[#2DE2E6]/25 bg-[#04121F]/65 p-4"
                >
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
                    <span className="text-xs font-semibold text-[#ECF6FA]">
                      {t("allocations.humanSignOffHeading")}
                    </span>
                  </div>
                  <textarea
                    rows={2}
                    {...form.register("comment")}
                    placeholder={t("allocations.commentPlaceholder")}
                    aria-label={t("allocations.commentPlaceholder")}
                    className="w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-2 text-xs text-[#ECF6FA]"
                  />
                  {form.formState.errors.comment ? (
                    <p className="text-[11px] text-red-300">
                      {form.formState.errors.comment.message}
                    </p>
                  ) : null}
                  {actionErr ? <p className="text-xs text-red-300">{actionErr}</p> : null}
                  {actionMsg ? <p className="text-xs text-[#7BD389]">{actionMsg}</p> : null}

                  <div className="flex flex-wrap gap-2">
                    {(selectedRun.status === "completed_pending_approval" ||
                      selectedRun.status === "completed" ||
                      selectedRun.status === "awaiting_second_approval") ? (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          disabled={approveMut.isPending}
                          onClick={form.handleSubmit((v) => approveMut.mutate(v))}
                        >
                          <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          {selectedRun.status === "awaiting_second_approval"
                            ? t("allocations.secondSignOffBtn")
                            : t("allocations.approveBtn")}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={rejectMut.isPending}
                          onClick={form.handleSubmit((v) => rejectMut.mutate(v))}
                        >
                          <XCircle className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          {t("allocations.rejectBtn")}
                        </Button>
                      </>
                    ) : null}

                    {(selectedRun.status === "approved" ||
                      selectedRun.status === "awaiting_second_approval") ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={withdrawMut.isPending}
                        onClick={form.handleSubmit((v) => withdrawMut.mutate(v))}
                        className="border-[#FFB454]/50 text-[#FFB454]"
                      >
                        <RotateCcw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                        {t("allocations.withdrawBtn")}
                      </Button>
                    ) : null}
                  </div>
                </form>
              ) : (
                <p className="flex items-center gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 px-3 py-2 text-xs text-[#9BB4C7]">
                  <GitCompareArrows className="h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
                  <span>{t("allocations.waterAdminOnlyNotice")}</span>
                </p>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
