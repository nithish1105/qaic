"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { flexRender } from "@tanstack/react-table";
import {
  getCoreRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { useTranslations } from "next-intl";
import { CheckCircle2, Download, FileCheck2, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type Schemas } from "@/lib/api";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

type AuditLogItem = Schemas["AuditLogItem"];

export function AuditLogsView() {
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();

  const [page, setPage] = React.useState(1);
  const [q, setQ] = React.useState("");
  const [outcome, setOutcome] = React.useState("");
  const [actorRole, setActorRole] = React.useState("");
  const [selectedRow, setSelectedRow] = React.useState<AuditLogItem | null>(null);

  const logsQuery = useQuery({
    queryKey: ["audit-logs", page, q, outcome, actorRole],
    queryFn: () =>
      apiClient.listAuditLogs({
        page,
        page_size: 25,
        q: q.trim() || undefined,
        outcome: outcome || undefined,
        actor_role: actorRole || undefined,
      }),
  });

  const chainQuery = useQuery({
    queryKey: ["audit-chain-verify"],
    queryFn: () => apiClient.verifyAuditChain(),
  });

  const columns = React.useMemo<LegacyColumnDef<AuditLogItem>[]>(
    () => [
      {
        accessorKey: "id",
        header: "ID",
        cell: ({ row }) => <span className="font-mono-tech text-[#9BB4C7]">#{row.original.id}</span>,
      },
      {
        accessorKey: "event_time",
        header: t("audit.colTime"),
        cell: ({ row }) => (
          <span className="font-mono-tech text-[11px]">
            {dateFmt.format(new Date(row.original.event_time))}
          </span>
        ),
      },
      {
        accessorKey: "action",
        header: t("audit.colAction"),
        cell: ({ row }) => (
          <span className="font-mono-tech font-medium text-[#2DE2E6]">{row.original.action}</span>
        ),
      },
      {
        accessorKey: "actor_role",
        header: t("audit.colActor"),
        cell: ({ row }) => (
          <span className="font-mono-tech text-[11px]">{row.original.actor_role || "system"}</span>
        ),
      },
      {
        accessorKey: "outcome",
        header: t("audit.colOutcome"),
        cell: ({ row }) => (
          <span
            className={`rounded-full px-2 py-0.5 font-mono-tech text-[10px] ${
              row.original.outcome === "allowed"
                ? "bg-[#7BD389]/15 text-[#7BD389]"
                : "bg-red-500/20 text-red-300"
            }`}
          >
            {row.original.outcome}
          </span>
        ),
      },
    ],
    [dateFmt, t]
  );

  const items = logsQuery.data?.items || [];
  const table = useLegacyTable({
    data: items,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  if (logsQuery.isLoading) return <AdminLoadingSkeleton rows={5} />;
  if (logsQuery.isError) {
    return (
      <AdminErrorState
        error={(logsQuery.error as Error).message}
        onRetry={() => void logsQuery.refetch()}
      />
    );
  }

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("audit.title")}</h1>
          <p className="mt-1 text-sm text-[#9BB4C7]">{t("audit.subtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() =>
              void apiClient.downloadBinary(apiClient.auditExportUrl("csv"), "qwater_audit_logs.csv")
            }
          >
            <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            CSV
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() =>
              void apiClient.downloadBinary(apiClient.auditExportUrl("json"), "qwater_audit_logs.json")
            }
          >
            <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            JSON
          </Button>
        </div>
      </div>

      {/* Hash Chain Verifier Card */}
      {chainQuery.data ? (
        <div
          className={`q-panel flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-xs ${
            chainQuery.data.intact
              ? "border-[#7BD389]/40 bg-[#7BD389]/10"
              : "border-red-400/45 bg-red-950/30"
          }`}
        >
          <div className="flex items-center gap-2.5">
            {chainQuery.data.intact ? (
              <CheckCircle2 className="h-5 w-5 text-[#7BD389]" aria-hidden="true" />
            ) : (
              <ShieldAlert className="h-5 w-5 text-red-300" aria-hidden="true" />
            )}
            <div>
              <p className="font-semibold text-[#ECF6FA]">
                {chainQuery.data.intact
                  ? t("audit.chainIntact", { count: chainQuery.data.checked_entries })
                  : t("audit.chainBroken", { entryId: chainQuery.data.broken_entry_id ?? 0 })}
              </p>
              <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                {t("audit.latestHash")}: {chainQuery.data.latest_hash || "—"}
              </p>
            </div>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void chainQuery.refetch()}>
            <FileCheck2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            {t("audit.reverifyBtn")}
          </Button>
        </div>
      ) : null}

      {/* Filters */}
      <div className="flex flex-wrap gap-2">
        <input
          type="search"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          placeholder={t("audit.searchPlaceholder")}
          aria-label={t("audit.searchPlaceholder")}
          className="w-60 rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-xs text-[#ECF6FA]"
        />
        <select
          value={outcome}
          onChange={(e) => {
            setOutcome(e.target.value);
            setPage(1);
          }}
          aria-label={t("audit.colOutcome")}
          className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
        >
          <option value="">{t("audit.allOutcomes")}</option>
          <option value="allowed">allowed</option>
          <option value="denied">denied</option>
        </select>
        <select
          value={actorRole}
          onChange={(e) => {
            setActorRole(e.target.value);
            setPage(1);
          }}
          aria-label={t("audit.colActor")}
          className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
        >
          <option value="">{t("audit.allRoles")}</option>
          <option value="super_admin">super_admin</option>
          <option value="water_admin">water_admin</option>
          <option value="analyst">analyst</option>
          <option value="auditor">auditor</option>
          <option value="farmer">farmer</option>
        </select>
      </div>

      {items.length === 0 ? (
        <AdminEmptyState title={t("audit.emptyTitle")} description={t("audit.emptyBody")} />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="q-panel overflow-x-auto rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4 lg:col-span-8">
            <table className="w-full min-w-[580px] text-left text-xs">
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
                    onClick={() => setSelectedRow(row.original)}
                    className={`cursor-pointer ${
                      selectedRow?.id === row.original.id ? "bg-[#2DE2E6]/12" : "hover:bg-[#0B243B]/60"
                    }`}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="px-2.5 py-2">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3 flex items-center justify-between text-xs text-[#9BB4C7]">
              <span>
                {t("audit.showingCount", { count: items.length, total: logsQuery.data?.total ?? 0 })}
              </span>
              <div className="flex gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  {t("actions.back")}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={items.length < 25}
                  onClick={() => setPage((p) => p + 1)}
                >
                  {t("actions.next")}
                </Button>
              </div>
            </div>
          </div>

          {/* Detail & Before/After JSON Diff Drawer */}
          <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-4">
            <h2 className="font-display text-base font-medium text-[#ECF6FA]">
              {t("audit.detailDrawerTitle")}
            </h2>
            {selectedRow ? (
              <div className="mt-3 space-y-2.5 text-xs">
                <p className="font-mono-tech text-[#2DE2E6]">{selectedRow.action}</p>
                <p className="font-mono-tech text-[11px] text-[#9BB4C7]">
                  {selectedRow.resource_type}: {selectedRow.resource_id || "—"}
                </p>
                <p className="font-mono-tech text-[10px] break-all text-[#9BB4C7]">
                  prev: {selectedRow.prev_hash}
                </p>
                <p className="font-mono-tech text-[10px] break-all text-[#7BD389]">
                  hash: {selectedRow.entry_hash}
                </p>
                <pre className="max-h-72 overflow-auto rounded-lg border border-[#8FD6E8]/15 bg-[#04121F] p-3 font-mono-tech text-[11px] text-[#ECF6FA]">
                  {JSON.stringify(selectedRow.details_json || {}, null, 2)}
                </pre>
              </div>
            ) : (
              <p className="mt-3 text-xs text-[#9BB4C7]">{t("audit.selectRowPrompt")}</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
