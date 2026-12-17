"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { flexRender } from "@tanstack/react-table";
import {
  getCoreRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import {
  AlertTriangle,
  BarChart3,
  CheckSquare,
  Clock,
  Inbox,
  MapPin,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type WaterRequestItem } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const reviewSchema = z.object({
  decision: z.enum(["under_review", "needs_more_info", "approved", "partially_approved", "rejected", "fulfilled"]),
  approved_volume_mcm: z.string().optional(),
  review_notes: z.string().trim().min(5).max(1000),
});

type ReviewValues = z.infer<typeof reviewSchema>;

interface EvidenceFactor {
  factor_key: string;
  label: string;
  verdict: "supports" | "neutral" | "does_not_support" | "unavailable";
  detail_neutral: string;
  source_label: string;
  is_demo?: boolean;
}

interface EvidenceSummary {
  is_assistive_only?: boolean;
  alignment_score?: number;
  summary_band?: string;
  narrative_neutral?: string;
  suggested_volume_mcm?: number | null;
  estimated_weekly_gap_m3?: number | null;
  cluster_siblings_count?: number;
  neutral_review_flags?: string[];
  factors?: EvidenceFactor[];
}

export function RequestsQueueView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { numFmt, dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = React.useState("");
  const [typeFilter, setTypeFilter] = React.useState("");
  const [searchQ, setSearchQ] = React.useState("");
  const [selectedIds, setSelectedIds] = React.useState<Record<string, boolean>>({});
  const [activeReq, setActiveReq] = React.useState<WaterRequestItem | null>(null);
  const [bulkNotes, setBulkNotes] = React.useState("");
  const [feedback, setFeedback] = React.useState<string | null>(null);
  const [showFairnessPanel, setShowFairnessPanel] = React.useState(false);

  const canReview = user?.role === "water_admin";

  const reqQuery = useQuery({
    queryKey: ["admin-requests", scopeDistrictLgd, statusFilter, typeFilter, searchQ],
    queryFn: () =>
      apiClient.listRequestsFiltered({
        district_lgd: scopeDistrictLgd,
        status: statusFilter || undefined,
        request_type: typeFilter || undefined,
        q: searchQ.trim() || undefined,
      }),
  });

  const clustersQuery = useQuery({
    queryKey: ["admin-requests-clusters"],
    queryFn: () => apiClient.getAdminClustersAndFairness(),
  });

  const [selectedDecision, setSelectedDecision] = React.useState<ReviewValues["decision"]>("approved");
  const form = useForm<ReviewValues>({
    resolver: zodResolver(reviewSchema),
    defaultValues: { decision: "approved", approved_volume_mcm: "", review_notes: "" },
  });

  React.useEffect(() => {
    if (!activeReq && reqQuery.data?.items.length) {
      setActiveReq(reqQuery.data.items[0]);
    }
  }, [activeReq, reqQuery.data]);

  const singleMut = useMutation({
    mutationFn: (vals: ReviewValues) => {
      const volNum =
        vals.approved_volume_mcm && vals.approved_volume_mcm.trim() !== ""
          ? Number(vals.approved_volume_mcm)
          : undefined;
      return apiClient.reviewRequest(activeReq!.id, vals.decision, vals.review_notes, volNum);
    },
    onSuccess: async (updated) => {
      setActiveReq(updated);
      setFeedback(t("requests.reviewSaved", { code: updated.reference_code }));
      form.reset({ decision: "approved", approved_volume_mcm: "", review_notes: "" });
      await queryClient.invalidateQueries({ queryKey: ["admin-requests"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-requests-clusters"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
  });

  const checkEvidenceMut = useMutation({
    mutationFn: (reqId: string) => apiClient.checkRequestEvidence(reqId),
    onSuccess: async (updated) => {
      setActiveReq(updated);
      await queryClient.invalidateQueries({ queryKey: ["admin-requests"] });
    },
  });

  const bulkMut = useMutation({
    mutationFn: (decision: "under_review" | "rejected" | "approved") => {
      const ids = Object.entries(selectedIds)
        .filter(([, v]) => v)
        .map(([k]) => k);
      return apiClient.bulkReviewRequests({
        request_ids: ids,
        decision,
        review_notes: bulkNotes.trim() || "Bulk reviewed by division administrator.",
      });
    },
    onSuccess: async (res) => {
      setSelectedIds({});
      setBulkNotes("");
      setFeedback(t("requests.bulkSaved", { count: res.total }));
      await queryClient.invalidateQueries({ queryKey: ["admin-requests"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
  });

  const columns = React.useMemo<LegacyColumnDef<WaterRequestItem>[]>(
    () => [
      {
        id: "select",
        header: () => <span className="sr-only">Select</span>,
        cell: ({ row }) =>
          canReview ? (
            <input
              type="checkbox"
              checked={Boolean(selectedIds[row.original.id])}
              onChange={(e) => {
                e.stopPropagation();
                setSelectedIds((prev) => ({ ...prev, [row.original.id]: e.target.checked }));
              }}
              aria-label={`Select ${row.original.reference_code}`}
            />
          ) : null,
      },
      {
        accessorKey: "reference_code",
        header: t("requests.colRef"),
        cell: ({ row }) => (
          <div>
            <p className="font-mono-tech text-xs font-semibold text-[#2DE2E6]">
              {row.original.reference_code}
            </p>
            <p className="text-[11px] text-[#ECF6FA]">
              {row.original.village_name_en || row.original.village_lgd_code}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "request_type",
        header: t("requests.colType"),
        cell: ({ row }) => (
          <div>
            <span className="block font-mono-tech text-[11px]">{row.original.request_type}</span>
            {row.original.crop_name ? (
              <span className="text-[10px] text-[#7BD389]">
                {row.original.crop_name}
                {row.original.affected_area_acres ? ` · ${row.original.affected_area_acres} ac` : ""}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "sla_hours_elapsed",
        header: t("requests.colSla"),
        cell: ({ row }) => (
          <span
            className={`inline-flex items-center gap-1 font-mono-tech text-[11px] ${
              row.original.sla_breached ? "font-bold text-[#FFB454]" : "text-[#9BB4C7]"
            }`}
          >
            <Clock className="h-3 w-3" aria-hidden="true" />
            {row.original.sla_hours_elapsed ?? 0}h
            {row.original.sla_breached ? ` · ${t("requests.slaBreach")}` : ""}
          </span>
        ),
      },
      {
        accessorKey: "status",
        header: t("requests.colStatus"),
        cell: ({ row }) => (
          <span className="rounded-full border border-[#8FD6E8]/30 px-2 py-0.5 font-mono-tech text-[10px]">
            {row.original.status}
          </span>
        ),
      },
    ],
    [canReview, selectedIds, t]
  );

  const items = reqQuery.data?.items || [];
  const table = useLegacyTable({
    data: items,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  if (reqQuery.isLoading) return <AdminLoadingSkeleton rows={4} />;
  if (reqQuery.isError) {
    return (
      <AdminErrorState
        error={(reqQuery.error as Error).message}
        onRetry={() => void reqQuery.refetch()}
      />
    );
  }

  const checkedCount = Object.values(selectedIds).filter(Boolean).length;
  const clusters = clustersQuery.data?.clusters || [];
  const fairness = clustersQuery.data?.fairness_audit;
  const activeEv = (activeReq?.evidence_summary || null) as EvidenceSummary | null;

  return (
    <div className="mx-auto max-w-[92rem] space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("requests.title")}</h1>
          <p className="mt-1 text-sm text-[#9BB4C7]">{t("requests.subtitle")}</p>
        </div>
        {fairness ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setShowFairnessPanel((p) => !p)}
          >
            <BarChart3 className="mr-1.5 h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
            {showFairnessPanel ? "Hide Fairness Audit" : `Queue Fairness Audit (${fairness.total_requests_evaluated})`}
          </Button>
        ) : null}
      </div>

      {/* Reach Cluster Patterns Alert */}
      {clusters.length > 0 ? (
        <div className="q-panel rounded-xl border border-[#2DE2E6]/35 bg-[#071A2C]/90 p-3.5 text-xs">
          <p className="flex items-center gap-1.5 font-mono-tech text-[11px] uppercase tracking-wider text-[#2DE2E6]">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            Reach-Level Clusters Detected ({clusters.length})
          </p>
          <div className="mt-2 grid gap-2 md:grid-cols-2">
            {clusters.slice(0, 4).map((cl) => (
              <div key={cl.cluster_key} className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                <p className="font-medium text-[#ECF6FA]">{cl.summary_note}</p>
                <p className="mt-0.5 text-[11px] text-[#9BB4C7]">Villages: {cl.villages.join(", ")}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {/* Expandable Fairness & Bias Audit Panel */}
      {showFairnessPanel && fairness ? (
        <div className="q-panel space-y-3 rounded-xl border border-[#7BD389]/35 bg-[#071A2C]/90 p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-semibold text-[#7BD389]">
              Assistive Queue Bias & Fairness Check
            </h2>
            <span className="text-[11px] text-[#9BB4C7]">{fairness.note}</span>
          </div>
          {fairness.disparity_alerts.length > 0 ? (
            <div className="rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/10 p-2.5 text-[#FFD89A]">
              {fairness.disparity_alerts.map((al, i) => (
                <p key={i}>• {al}</p>
              ))}
            </div>
          ) : null}
          <div className="grid gap-3 md:grid-cols-3">
            {[
              { title: "By Canal Reach", rows: fairness.by_reach },
              { title: "By Language", rows: fairness.by_language },
              { title: "By Village Size", rows: fairness.by_village_size },
            ].map((grp) => (
              <div key={grp.title} className="rounded-lg bg-[#04121F] p-3">
                <p className="font-mono-tech text-[10px] uppercase text-[#2DE2E6]">{grp.title}</p>
                <div className="mt-2 space-y-1">
                  {grp.rows.map((r) => (
                    <div key={r.group} className="flex items-center justify-between text-[11px]">
                      <span className="text-[#B7CEDA]">{r.group} ({r.total})</span>
                      <span className="font-mono-tech text-[#ECF6FA]">
                        {Math.round(r.approval_rate * 100)}% appr · score{" "}
                        {r.mean_evidence_score !== null ? r.mean_evidence_score.toFixed(2) : "—"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {/* Filters + Bulk Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <input
            type="search"
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder={t("requests.searchPlaceholder")}
            aria-label={t("requests.searchPlaceholder")}
            className="w-56 rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-xs text-[#ECF6FA]"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label={t("requests.filterStatusLabel")}
            className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
          >
            <option value="">{t("allocations.allStatuses")}</option>
            <option value="submitted">submitted</option>
            <option value="needs_more_info">needs_more_info</option>
            <option value="under_review">under_review</option>
            <option value="approved">approved</option>
            <option value="partially_approved">partially_approved</option>
            <option value="included_in_run">included_in_run</option>
            <option value="fulfilled">fulfilled</option>
            <option value="rejected">rejected</option>
            <option value="withdrawn">withdrawn</option>
          </select>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            aria-label={t("requests.filterTypeLabel")}
            className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
          >
            <option value="">{t("requests.allTypes")}</option>
            <option value="crop_stage_critical">crop_stage_critical</option>
            <option value="delayed_canal_supply">delayed_canal_supply</option>
            <option value="low_rainfall">low_rainfall</option>
            <option value="tail_end_deficit">tail_end_deficit</option>
            <option value="irrigation_release">irrigation_release</option>
            <option value="canal_repair">canal_repair</option>
            <option value="pump_failure">pump_failure</option>
            <option value="verification">verification</option>
          </select>
        </div>

        {canReview && checkedCount > 0 ? (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-3 py-2">
            <span className="font-mono-tech text-xs text-[#2DE2E6]">
              {t("requests.selectedCount", { count: checkedCount })}
            </span>
            <input
              type="text"
              value={bulkNotes}
              onChange={(e) => setBulkNotes(e.target.value)}
              placeholder={t("requests.bulkNotesPlaceholder")}
              className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1 text-xs text-[#ECF6FA]"
            />
            <Button
              type="button"
              size="sm"
              disabled={bulkMut.isPending}
              onClick={() => bulkMut.mutate("under_review")}
            >
              <CheckSquare className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
              {t("requests.bulkAckBtn")}
            </Button>
          </div>
        ) : null}
      </div>

      {feedback ? <p className="text-xs text-[#7BD389]">{feedback}</p> : null}

      {items.length === 0 ? (
        <AdminEmptyState title={t("requests.emptyTitle")} description={t("requests.emptyBody")} />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="q-panel overflow-x-auto rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4 lg:col-span-6">
            <table className="w-full min-w-[500px] text-left text-xs">
              <thead>
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id} className="border-b border-[#8FD6E8]/15 text-[#9BB4C7]">
                    {hg.headers.map((h) => (
                      <th key={h.id} className="px-2.5 py-2 font-mono-tech text-[10px] uppercase">
                        {flexRender(h.column.columnDef.header, h.getContext())}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody className="divide-y divide-[#8FD6E8]/10">
                {table.getRowModel().rows.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => setActiveReq(row.original)}
                    className={`cursor-pointer ${
                      activeReq?.id === row.original.id ? "bg-[#2DE2E6]/12" : "hover:bg-[#0B243B]/60"
                    }`}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="px-2.5 py-2.5">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Detail, Assistive Evidence Checker & Officer Decision Panel */}
          {activeReq ? (
            <div className="q-panel space-y-4 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-6">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-xs text-[#2DE2E6]">
                    {activeReq.reference_code} (v{activeReq.version ?? 1})
                  </span>
                  <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                    {activeReq.village_name_en || `Village ${activeReq.village_lgd_code}`}
                  </h2>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {dateFmt.format(new Date(activeReq.created_at))}
                    {activeReq.requested_volume_mcm ? ` · Requested ${activeReq.requested_volume_mcm} MCM` : ""}
                  </p>
                </div>
                {activeReq.sla_breached ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#FFB454]/20 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                    <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                    {t("requests.slaBreach")}
                  </span>
                ) : null}
              </div>

              <p className="text-xs leading-relaxed text-[#ECF6FA]">{activeReq.description}</p>

              {/* Village Demand vs Approved Plan */}
              <div className="grid grid-cols-2 gap-3 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs">
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">
                    {t("requests.villageDemandLabel")}
                  </span>
                  <span className="font-mono-tech font-semibold text-[#ECF6FA]">
                    {activeReq.current_village_demand_mcm !== null &&
                    activeReq.current_village_demand_mcm !== undefined
                      ? `${numFmt.format(activeReq.current_village_demand_mcm)} MCM`
                      : "—"}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] text-[#9BB4C7]">
                    {t("requests.villageApprovedLabel")}
                  </span>
                  <span className="font-mono-tech font-semibold text-[#2DE2E6]">
                    {activeReq.current_village_allocated_mcm !== null &&
                    activeReq.current_village_allocated_mcm !== undefined
                      ? `${numFmt.format(activeReq.current_village_allocated_mcm)} MCM`
                      : "—"}
                  </span>
                </div>
              </div>

              {/* Assistive Evidence Checker Card */}
              <div className="space-y-2.5 rounded-xl border border-[#2DE2E6]/25 bg-[#04121F]/75 p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono-tech text-[11px] font-semibold uppercase text-[#2DE2E6]">
                    Assistive Evidence Check (Officer Decides)
                  </span>
                  <div className="flex items-center gap-2">
                    {activeEv?.alignment_score !== undefined ? (
                      <span className="rounded-full bg-[#2DE2E6]/15 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#2DE2E6]">
                        Alignment {Math.round(activeEv.alignment_score * 100)}% ({activeEv.summary_band})
                      </span>
                    ) : null}
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={checkEvidenceMut.isPending}
                      onClick={() => checkEvidenceMut.mutate(activeReq.id)}
                    >
                      <RefreshCw className="mr-1 h-3 w-3" aria-hidden="true" />
                      Re-run
                    </Button>
                  </div>
                </div>

                {activeEv ? (
                  <>
                    <p className="text-[#ECF6FA]">{activeEv.narrative_neutral}</p>
                    {activeEv.neutral_review_flags && activeEv.neutral_review_flags.length > 0 ? (
                      <div className="rounded-lg border border-[#FFB454]/35 bg-[#FFB454]/10 p-2 text-[11px] text-[#FFD89A]">
                        <p className="mb-1 flex items-center gap-1 font-semibold">
                          <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                          Clarification Notes:
                        </p>
                        {activeEv.neutral_review_flags.map((flg, i) => (
                          <p key={i}>• {flg}</p>
                        ))}
                      </div>
                    ) : null}
                    <div className="space-y-1.5">
                      {(activeEv.factors || []).map((f) => (
                        <div key={f.factor_key} className="rounded-lg border border-[#8FD6E8]/10 bg-[#071A2C]/65 p-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-[#ECF6FA]">{f.label}</span>
                            <span
                              className={`rounded px-1.5 py-0.5 font-mono-tech text-[10px] ${
                                f.verdict === "supports"
                                  ? "bg-[#7BD389]/20 text-[#9FE4AA]"
                                  : f.verdict === "does_not_support"
                                    ? "bg-[#FFB454]/20 text-[#FFD89A]"
                                    : "bg-[#8FD6E8]/15 text-[#A5BED0]"
                              }`}
                            >
                              {f.verdict}
                            </span>
                          </div>
                          <p className="mt-0.5 text-[11px] text-[#9BB4C7]">{f.detail_neutral}</p>
                        </div>
                      ))}
                    </div>
                  </>
                ) : (
                  <p className="text-[#9BB4C7]">Click Re-run to compute FAO-56, EO moisture, canal reach & cluster context.</p>
                )}
              </div>

              {/* Attachments & Consented GPS */}
              {((activeReq.attachments || []).length > 0 || activeReq.evidence_gps) ? (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  {(activeReq.attachments || []).map((att) => (
                    <a
                      key={att.id}
                      href={apiClient.requestAttachmentFileUrl(att.id)}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[11px] text-[#2DE2E6] hover:underline"
                    >
                      {att.original_filename} ({att.scan_status})
                    </a>
                  ))}
                  {activeReq.evidence_gps ? (
                    <span className="inline-flex items-center gap-1 rounded-lg bg-[#04121F] px-2.5 py-1 font-mono-tech text-[10px] text-[#7BD389]">
                      <MapPin className="h-3 w-3" aria-hidden="true" />
                      GPS {String((activeReq.evidence_gps as { lat?: number }).lat)},{" "}
                      {String((activeReq.evidence_gps as { lon?: number }).lon)}
                    </span>
                  ) : null}
                </div>
              ) : null}

              <ProvenanceBadge isDemo={activeReq.is_demo} quality={activeReq.is_demo ? "demo_synthetic" : "measured"} />

              {canReview ? (
                <form
                  onSubmit={form.handleSubmit((vals) => singleMut.mutate(vals))}
                  className="space-y-3 border-t border-[#8FD6E8]/15 pt-4"
                >
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor="req-decision" className="block text-xs text-[#9BB4C7]">
                        {t("requests.decisionLabel")}
                      </label>
                      <select
                        id="req-decision"
                        {...form.register("decision", {
                          onChange: (e) => setSelectedDecision(e.target.value as ReviewValues["decision"]),
                        })}
                        className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                      >
                        <option value="approved">approved</option>
                        <option value="partially_approved">partially_approved</option>
                        <option value="needs_more_info">needs_more_info</option>
                        <option value="under_review">under_review</option>
                        <option value="rejected">rejected</option>
                        <option value="fulfilled">fulfilled</option>
                      </select>
                    </div>
                    {(selectedDecision === "approved" || selectedDecision === "partially_approved") ? (
                      <div>
                        <label htmlFor="req-app-vol" className="block text-xs text-[#9BB4C7]">
                          Approved Volume (MCM)
                        </label>
                        <input
                          id="req-app-vol"
                          type="number"
                          step="0.001"
                          min="0.001"
                          placeholder={String(activeEv?.suggested_volume_mcm ?? activeReq.requested_volume_mcm ?? "")}
                          {...form.register("approved_volume_mcm")}
                          className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                        />
                      </div>
                    ) : null}
                  </div>
                  <div>
                    <label htmlFor="req-notes" className="block text-xs text-[#9BB4C7]">
                      {t("requests.notesLabel")}
                    </label>
                    <textarea
                      id="req-notes"
                      rows={3}
                      {...form.register("review_notes")}
                      placeholder={t("requests.notesPlaceholder")}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                    />
                    {form.formState.errors.review_notes ? (
                      <p className="mt-1 text-[11px] text-red-300">
                        {form.formState.errors.review_notes.message}
                      </p>
                    ) : null}
                  </div>
                  <Button type="submit" disabled={singleMut.isPending} className="w-full">
                    <Inbox className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    {singleMut.isPending ? t("actions.saving") : t("requests.submitReviewBtn")}
                  </Button>
                </form>
              ) : (
                <p className="text-xs text-[#9BB4C7]">{t("requests.readOnlyNotice")}</p>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
