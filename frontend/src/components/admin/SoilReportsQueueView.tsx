"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import { AlertTriangle, FileImage, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type SoilReportItem } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const verifySchema = z.object({
  decision: z.enum(["verified", "rejected", "needs_resampling"]),
  review_notes: z.string().trim().min(5).max(1000),
});

type VerifyValues = z.infer<typeof verifySchema>;

interface OCRBoxItem {
  field: string;
  value: unknown;
  confidence: number;
  bbox: [number, number, number, number];
}

export function SoilReportsQueueView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const [selected, setSelected] = React.useState<SoilReportItem | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);
  const [showOverlay, setShowOverlay] = React.useState(true);

  const canVerify = user?.role === "water_admin";

  const reportsQuery = useQuery({
    queryKey: ["soil-reports", scopeDistrictLgd],
    queryFn: () => apiClient.listSoilReports({ district_lgd: scopeDistrictLgd }),
  });

  const benchmarkQuery = useQuery({
    queryKey: ["ocr-benchmark"],
    queryFn: () => apiClient.getOcrBenchmark().catch(() => null),
  });

  React.useEffect(() => {
    if (!selected && reportsQuery.data && reportsQuery.data.length > 0) {
      setSelected(reportsQuery.data[0]);
    }
  }, [reportsQuery.data, selected]);

  const form = useForm<VerifyValues>({
    resolver: zodResolver(verifySchema),
    defaultValues: { decision: "verified", review_notes: "" },
  });

  const verifyMut = useMutation({
    mutationFn: (vals: VerifyValues) => apiClient.verifySoilReport(selected!.id, vals),
    onSuccess: async (updated) => {
      setSelected(updated);
      setNotice(t("soil.verifiedSaved", { code: updated.reference_code }));
      form.reset({ decision: "verified", review_notes: "" });
      await queryClient.invalidateQueries({ queryKey: ["soil-reports"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
  });

  if (reportsQuery.isLoading) return <AdminLoadingSkeleton rows={4} />;
  if (reportsQuery.isError) {
    return (
      <AdminErrorState
        error={(reportsQuery.error as Error).message}
        onRetry={() => void reportsQuery.refetch()}
      />
    );
  }

  const items = reportsQuery.data || [];
  const boxes = ((selected?.ocr_boxes as OCRBoxItem[] | undefined) || []).filter(
    (b) => Array.isArray(b.bbox) && b.bbox.length === 4
  );
  const corrected = selected?.farmer_corrected_fields || null;
  const confMap = selected?.ocr_field_confidences || {};
  const bench = benchmarkQuery.data as {
    evaluation_label?: string;
    quality_gate_accuracy?: number;
    field_extraction_accuracy?: number;
  } | null;

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("soil.title")}</h1>
        <p className="mt-1 text-sm text-[#9BB4C7]">{t("soil.subtitle")}</p>
      </div>

      {items.length === 0 ? (
        <AdminEmptyState title={t("soil.emptyTitle")} description={t("soil.emptyBody")} />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-4">
            {items.map((rep) => (
              <button
                key={rep.id}
                type="button"
                onClick={() => {
                  setSelected(rep);
                  setNotice(null);
                }}
                className={`q-panel w-full rounded-xl border p-4 text-left transition-colors ${
                  selected?.id === rep.id
                    ? "border-[#2DE2E6] bg-[#0B243B]"
                    : "border-[#8FD6E8]/20 bg-[#071A2C]/80 hover:border-[#2DE2E6]/45"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-tech text-xs font-semibold text-[#2DE2E6]">
                    {rep.reference_code}
                  </span>
                  <span className="rounded-full border border-[#FFB454]/45 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                    {rep.status}
                  </span>
                </div>
                <p className="mt-1 text-xs font-medium text-[#ECF6FA]">
                  {rep.village_name_en || `Village ${rep.village_lgd_code}`}
                </p>
                <p className="mt-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                  {dateFmt.format(new Date(rep.sample_date))} · {rep.ocr_status}
                  {rep.ocr_confidence ? ` · ${Math.round(rep.ocr_confidence * 100)}%` : ""}
                </p>
                {rep.duplicate_warning ? (
                  <p className="mt-1 text-[10px] text-[#FFB454]">Duplicate check: {rep.duplicate_warning}</p>
                ) : null}
              </button>
            ))}
          </div>

          {selected ? (
            <div className="q-panel space-y-4 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-8">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-xs text-[#2DE2E6]">
                    {selected.reference_code}
                  </span>
                  <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                    {selected.village_name_en || `Village ${selected.village_lgd_code}`}
                  </h2>
                </div>
                <div className="flex items-center gap-2">
                  {boxes.length > 0 ? (
                    <Button type="button" size="sm" variant="outline" onClick={() => setShowOverlay((p) => !p)}>
                      {showOverlay ? "Hide OCR Boxes" : "Show OCR Boxes"}
                    </Button>
                  ) : null}
                  <ProvenanceBadge isDemo={selected.is_demo} quality={selected.ocr_status} />
                </div>
              </div>

              {selected.duplicate_warning || (selected.validation_warnings && selected.validation_warnings.length > 0) ? (
                <div className="rounded-xl border border-[#FFB454]/45 bg-[#FFB454]/10 p-3 text-xs text-[#FFD89A]">
                  <p className="flex items-center gap-1.5 font-semibold">
                    <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                    OCR / Validation Checks
                  </p>
                  {selected.duplicate_warning ? <p className="mt-1">• {selected.duplicate_warning}</p> : null}
                  {(selected.validation_warnings || []).map((w, i) => (
                    <p key={i} className="mt-0.5">• {w}</p>
                  ))}
                </div>
              ) : null}

              {/* Side-by-Side Soil Card Viewer + OCR Box Overlays vs Farmer Corrections */}
              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-[#8FD6E8]/25 bg-[#04121F]/80 p-3">
                  {selected.has_stored_file && selected.content_type !== "application/pdf" ? (
                    <div className="relative mx-auto overflow-hidden rounded-lg border border-[#8FD6E8]/20">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={apiClient.soilReportFileUrl(selected.id)}
                        alt={`Soil Health Card ${selected.reference_code}`}
                        className="block h-auto w-full"
                      />
                      {showOverlay
                        ? boxes.map((b, i) => (
                            <div
                              key={`${b.field}-${i}`}
                              title={`${b.field}: ${String(b.value)} (${Math.round(b.confidence * 100)}%)`}
                              className="pointer-events-none absolute border border-[#2DE2E6] bg-[#2DE2E6]/10"
                              style={{
                                left: `${b.bbox[0] * 100}%`,
                                top: `${b.bbox[1] * 100}%`,
                                width: `${Math.max(4, (b.bbox[2] - b.bbox[0]) * 100)}%`,
                                height: `${Math.max(2.5, (b.bbox[3] - b.bbox[1]) * 100)}%`,
                              }}
                            >
                              <span className="absolute -top-3.5 left-0 rounded bg-[#04121F]/90 px-1 font-mono-tech text-[9px] text-[#2DE2E6]">
                                {b.field}
                              </span>
                            </div>
                          ))
                        : null}
                    </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-6 text-center">
                      <FileImage className="h-9 w-9 text-[#2DE2E6]" aria-hidden="true" />
                      <p className="mt-2 font-mono-tech text-xs text-[#ECF6FA]">
                        {selected.attachment_filename || "soil_card_scan.png"}
                      </p>
                      <p className="mt-1 text-[11px] text-[#9BB4C7]">
                        {selected.preview_svg_note || t("soil.ocrPreviewNote")}
                      </p>
                      {selected.has_stored_file ? (
                        <a
                          href={apiClient.soilReportFileUrl(selected.id)}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-2 font-mono-tech text-xs text-[#2DE2E6] underline"
                        >
                          Open Uploaded PDF
                        </a>
                      ) : null}
                    </div>
                  )}
                </div>

                {/* Extracted Values vs Farmer Corrections + Confidence Badges */}
                <div className="space-y-2 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-4 text-xs">
                  <p className="font-mono-tech text-[10px] uppercase tracking-wider text-[#2DE2E6]">
                    {t("soil.extractedHeading")} (Raw OCR vs Farmer Confirmed)
                  </p>
                  {Object.entries(selected.extracted_fields || {}).map(([k, rawVal]) => {
                    const conf = confMap[k];
                    const corrVal = corrected?.[k];
                    const changed = corrVal !== undefined && String(corrVal) !== String(rawVal);
                    return (
                      <div key={k} className="border-b border-[#8FD6E8]/10 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-tech text-[#9BB4C7]">{k}</span>
                          <div className="flex items-center gap-2">
                            {typeof conf === "number" ? (
                              <span
                                className={`rounded px-1.5 py-0.5 font-mono-tech text-[10px] ${
                                  conf >= 0.8
                                    ? "bg-[#7BD389]/15 text-[#9FE4AA]"
                                    : "bg-[#FFB454]/15 text-[#FFD89A]"
                                }`}
                              >
                                {Math.round(conf * 100)}%
                              </span>
                            ) : null}
                            <span className="font-mono-tech font-medium text-[#ECF6FA]">{String(rawVal)}</span>
                          </div>
                        </div>
                        {changed ? (
                          <p className="mt-0.5 text-right font-mono-tech text-[11px] text-[#7BD389]">
                            Farmer edited → {String(corrVal)}
                          </p>
                        ) : null}
                      </div>
                    );
                  })}
                  {corrected
                    ? Object.entries(corrected)
                        .filter(([k]) => !(k in (selected.extracted_fields || {})))
                        .map(([k, val]) => (
                          <div key={k} className="flex items-center justify-between border-b border-[#8FD6E8]/10 py-1.5">
                            <span className="font-mono-tech text-[#7BD389]">{k} (farmer added)</span>
                            <span className="font-mono-tech font-medium text-[#7BD389]">{String(val)}</span>
                          </div>
                        ))
                    : null}
                  {selected.assist_note ? (
                    <p className="pt-1 text-[11px] text-[#FFB454]">{selected.assist_note}</p>
                  ) : null}
                </div>
              </div>

              {notice ? <p className="text-xs text-[#7BD389]">{notice}</p> : null}

              {canVerify ? (
                <form
                  onSubmit={form.handleSubmit((v) => verifyMut.mutate(v))}
                  className="space-y-3 border-t border-[#8FD6E8]/15 pt-4"
                >
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor="soil-dec" className="block text-xs text-[#9BB4C7]">
                        {t("requests.decisionLabel")}
                      </label>
                      <select
                        id="soil-dec"
                        {...form.register("decision")}
                        className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                      >
                        <option value="verified">verified</option>
                        <option value="needs_resampling">needs_resampling</option>
                        <option value="rejected">rejected</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label htmlFor="soil-notes" className="block text-xs text-[#9BB4C7]">
                      {t("requests.notesLabel")}
                    </label>
                    <textarea
                      id="soil-notes"
                      rows={2}
                      {...form.register("review_notes")}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                    />
                    {form.formState.errors.review_notes ? (
                      <p className="mt-1 text-[11px] text-red-300">
                        {form.formState.errors.review_notes.message}
                      </p>
                    ) : null}
                  </div>
                  <Button type="submit" disabled={verifyMut.isPending}>
                    <FlaskConical className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    {verifyMut.isPending ? t("actions.saving") : t("soil.verifySubmitBtn")}
                  </Button>
                </form>
              ) : (
                <p className="text-xs text-[#9BB4C7]">{t("requests.readOnlyNotice")}</p>
              )}

              {bench && bench.field_extraction_accuracy !== undefined ? (
                <div className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/60 px-3 py-2 font-mono-tech text-[10px] text-[#9BB4C7]">
                  {bench.evaluation_label}: Quality Gate{" "}
                  {Math.round((bench.quality_gate_accuracy || 0) * 100)}% · Field Accuracy{" "}
                  {Math.round((bench.field_extraction_accuracy || 0) * 100)}%
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
