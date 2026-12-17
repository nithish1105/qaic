"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { AlertTriangle, CheckCircle2, Crosshair, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { HeadTailResponse, ValidationReportResponse } from "@/lib/api";

interface ValidationReportPanelProps {
  validation: ValidationReportResponse | null;
  headTail: HeadTailResponse | null;
  onZoomToLocation: (lon: number, lat: number) => void;
}

export function ValidationReportPanel({
  validation,
  headTail,
  onZoomToLocation,
}: ValidationReportPanelProps) {
  const t = useTranslations("networkUi");
  const [page, setPage] = React.useState(0);
  const pageSize = 20;

  const reaches = headTail?.items ?? [];
  const totalPages = Math.max(1, Math.ceil(reaches.length / pageSize));
  const visibleReaches = reaches.slice(page * pageSize, (page + 1) * pageSize);

  return (
    <div className="space-y-6">
      {validation ? (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <GlassPanel className="p-4">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Graph Status</p>
              <div className="mt-2 flex items-center gap-2 text-base font-medium">
                {validation.is_valid ? (
                  <>
                    <CheckCircle2 className="h-5 w-5 text-[#7BD389]" aria-hidden="true" />
                    <span className="text-[#7BD389]">Valid Directed Graph</span>
                  </>
                ) : (
                  <>
                    <XCircle className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
                    <span className="text-[#FFB454]">Validation Errors</span>
                  </>
                )}
              </div>
            </GlassPanel>
            <GlassPanel className="p-4">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Topology Size</p>
              <p className="mt-2 font-mono-tech text-lg text-[#ECF6FA]">
                {validation.summary.nodes ?? 0} nodes · {validation.summary.edges ?? 0} edges
              </p>
            </GlassPanel>
            <GlassPanel className="p-4">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Errors / Warnings</p>
              <p className="mt-2 font-mono-tech text-lg text-[#FFB454]">
                {validation.errors.length} err · {validation.warnings.length} warn
              </p>
            </GlassPanel>
            <GlassPanel className="p-4">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Unserved Villages</p>
              <p className="mt-2 font-mono-tech text-lg text-[#2DE2E6]">
                {validation.unserved_villages.length}
              </p>
            </GlassPanel>
          </div>

          <GlassPanel className="space-y-4 p-6">
            <h3 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
              Validation Findings
            </h3>
            {validation.errors.length === 0 && validation.warnings.length === 0 ? (
              <p className="text-sm text-[#7BD389]">
                All graph invariants passed: every village is reachable from an active source, no illegal cycles, geometries snapped, and mass balances satisfied.
              </p>
            ) : (
              <div className="space-y-2.5">
                {[...validation.errors, ...validation.warnings].map((issue, idx) => (
                  <div
                    key={`${issue.code}-${issue.entity_id}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3 text-xs"
                  >
                    <div className="flex items-start gap-2.5">
                      {issue.severity === "error" ? (
                        <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
                      ) : (
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#FFD18C]" aria-hidden="true" />
                      )}
                      <div>
                        <p className="font-mono-tech text-[11px] text-[#ECF6FA]">
                          {issue.code} · {issue.entity_type} {issue.entity_code || issue.entity_id}
                        </p>
                        <p className="mt-0.5 text-[#A5BED0]">{issue.message}</p>
                      </div>
                    </div>
                    {issue.lon !== null && issue.lon !== undefined && issue.lat !== null && issue.lat !== undefined ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => onZoomToLocation(issue.lon!, issue.lat!)}
                      >
                        <Crosshair className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{t("validationZoomBtn")}</span>
                      </Button>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </GlassPanel>
        </>
      ) : null}

      <GlassPanel className="space-y-4 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#7BD389]">
            Head / Middle / Tail Reach Classification ({reaches.length} villages)
          </h3>
          {headTail ? (
            <div className="flex gap-2 font-mono-tech text-[11px]">
              <span className="text-[#2DE2E6]">Head: {headTail.counts_by_reach.head ?? 0}</span>
              <span className="text-[#7BD389]">Middle: {headTail.counts_by_reach.middle ?? 0}</span>
              <span className="text-[#FFB454]">Tail: {headTail.counts_by_reach.tail ?? 0}</span>
            </div>
          ) : null}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#8FD6E8]/15 font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
              <tr>
                <th className="py-2 pr-3">Village</th>
                <th className="py-2 pr-3">LGD</th>
                <th className="py-2 pr-3">Reach</th>
                <th className="py-2 pr-3">Feeder Canal</th>
                <th className="py-2 pr-3">Distance</th>
                <th className="py-2">Cum. Loss</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10">
              {visibleReaches.map((r) => (
                <tr key={r.village_lgd_code}>
                  <td className="py-2 pr-3 text-[#ECF6FA]">{r.village_name_en}</td>
                  <td className="py-2 pr-3 font-mono-tech text-[#9BB4C7]">{r.village_lgd_code}</td>
                  <td className="py-2 pr-3 font-mono-tech uppercase">
                    <span
                      className={
                        r.reach_position === "head"
                          ? "text-[#2DE2E6]"
                          : r.reach_position === "middle"
                            ? "text-[#7BD389]"
                            : "text-[#FFB454]"
                      }
                    >
                      {r.reach_position}
                    </span>
                  </td>
                  <td className="py-2 pr-3 text-[#A5BED0]">{r.canal_name || r.canal_code || "-"}</td>
                  <td className="py-2 pr-3 font-mono-tech">{r.distance_from_source_km} km</td>
                  <td className="py-2 font-mono-tech text-[#FFB454]">
                    {(r.cumulative_loss * 100).toFixed(1)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {totalPages > 1 ? (
          <div className="flex items-center justify-between text-xs text-[#9BB4C7]">
            <span>
              Page {page + 1} / {totalPages}
            </span>
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                Prev
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={page >= totalPages - 1}
                onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              >
                Next
              </Button>
            </div>
          </div>
        ) : null}
      </GlassPanel>
    </div>
  );
}
