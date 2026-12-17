"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  FileUp,
  RotateCcw,
  UploadCloud,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type ImportWizardJobItem } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminErrorState,
  AdminLoadingSkeleton,
  ProvenanceBadge,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const EXPECTED_COLS: Record<
  "groundwater_csv" | "reservoir_observations_csv" | "crops_csv" | "network_csv",
  string[]
> = {
  groundwater_csv: ["village_lgd_code", "station_code", "depth_to_water_m"],
  reservoir_observations_csv: ["reservoir_code", "storage_mcm", "inflow_cusecs", "outflow_cusecs"],
  crops_csv: ["village_lgd_code", "crop_code", "season", "year", "area_ha"],
  network_csv: ["canal_code", "design_capacity_cumecs"],
};

const SAMPLE_CSVS: Record<string, string> = {
  groundwater_csv:
    "village_lgd_code,station_code,depth_to_water_m\n589072,PZ-KRISHNA-101,6.85\n",
  reservoir_observations_csv:
    "reservoir_code,storage_mcm,inflow_cusecs,outflow_cusecs\nPRAKASAM_DEMO,72.4,13800,11900\n",
  crops_csv:
    "village_lgd_code,crop_code,season,year,area_ha\n589072,PADDY_KHARIF,kharif,2025,180.5\n",
  network_csv: "canal_code,design_capacity_cumecs\nKEB_MAIN_DEMO,265.0\n",
};

export function DataImportsView() {
  const { user } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const canImport = user?.role === "super_admin" || user?.role === "water_admin";

  const [step, setStep] = React.useState<1 | 2 | 3>(1);
  const [datasetType, setDatasetType] = React.useState<
    "groundwater_csv" | "reservoir_observations_csv" | "crops_csv" | "network_csv"
  >("groundwater_csv");
  const [filename, setFilename] = React.useState("sample_groundwater.csv");
  const [csvText, setCsvText] = React.useState(SAMPLE_CSVS.groundwater_csv);
  const [isDemo, setIsDemo] = React.useState(true);
  const [mapping, setMapping] = React.useState<Record<string, string>>({});
  const [activeJob, setActiveJob] = React.useState<ImportWizardJobItem | null>(null);
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);

  const sourcesQuery = useQuery({
    queryKey: ["imports-sources"],
    queryFn: () => apiClient.listImportSources(),
  });

  const jobsQuery = useQuery({
    queryKey: ["imports-jobs"],
    queryFn: () => apiClient.listImportWizardJobs(),
  });

  const detectedHeaders = React.useMemo(() => {
    const firstLine = csvText.trim().split(/\r?\n/)[0] || "";
    return firstLine
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }, [csvText]);

  React.useEffect(() => {
    const next: Record<string, string> = {};
    const expected = EXPECTED_COLS[datasetType];
    for (const h of detectedHeaders) {
      if (expected.includes(h)) next[h] = h;
    }
    setMapping(next);
  }, [datasetType, detectedHeaders]);

  const previewMut = useMutation({
    mutationFn: () =>
      apiClient.previewImportWizard({
        dataset_type: datasetType,
        filename: filename.trim() || "upload.csv",
        csv_text: csvText,
        column_mapping: mapping,
        is_demo: isDemo,
      }),
    onSuccess: async (job) => {
      setActiveJob(job);
      setStep(3);
      setStatusMsg(null);
      await queryClient.invalidateQueries({ queryKey: ["imports-jobs"] });
    },
  });

  const commitMut = useMutation({
    mutationFn: (id: string) => apiClient.commitImportWizard(id),
    onSuccess: async (job) => {
      setActiveJob(job);
      setStatusMsg(t("imports.commitSuccess", { inserted: job.rows_inserted, updated: job.rows_updated }));
      await queryClient.invalidateQueries({ queryKey: ["imports-jobs"] });
      await queryClient.invalidateQueries({ queryKey: ["imports-sources"] });
    },
  });

  const rollbackMut = useMutation({
    mutationFn: (id: string) => apiClient.rollbackImportWizard(id),
    onSuccess: async (job) => {
      setActiveJob(job);
      setStatusMsg(t("imports.rollbackSuccess", { file: job.filename }));
      await queryClient.invalidateQueries({ queryKey: ["imports-jobs"] });
    },
  });

  function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    const reader = new FileReader();
    reader.onload = () => {
      setCsvText(String(reader.result || ""));
    };
    reader.readAsText(file);
  }

  if (sourcesQuery.isLoading) return <AdminLoadingSkeleton rows={4} />;
  if (sourcesQuery.isError) {
    return (
      <AdminErrorState
        error={(sourcesQuery.error as Error).message}
        onRetry={() => void sourcesQuery.refetch()}
      />
    );
  }

  const runs = sourcesQuery.data?.ingestion_runs || [];
  const jobs = jobsQuery.data || [];

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("imports.title")}</h1>
        <p className="mt-1 text-sm text-[#9BB4C7]">{t("imports.subtitle")}</p>
      </div>

      {/* Data Health & Ingestion Connectors */}
      <section className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
        <div className="flex items-center gap-2">
          <Database className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
          <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
            {t("imports.healthHeading")}
          </h2>
        </div>
        <div className="mt-3 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {runs.slice(0, 6).map((r, i) => (
            <div
              key={String(r.id || i)}
              className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3.5 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono-tech font-semibold text-[#2DE2E6]">
                  {String(r.connector_key)}
                </span>
                <span className="rounded-full border border-[#7BD389]/40 px-2 py-0.5 font-mono-tech text-[10px] text-[#7BD389]">
                  {String(r.status)}
                </span>
              </div>
              <p className="mt-1 text-[#ECF6FA]">
                {t("imports.recordsIngested", {
                  records: Number(r.records_ingested || 0),
                  missing: Number(r.missing_fields_count || 0),
                })}
              </p>
              <ProvenanceBadge
                isDemo={Boolean(r.is_demo)}
                quality={String(r.quality_badge || "demo_synthetic")}
                observedAt={r.finished_at ? String(r.finished_at) : null}
                className="mt-2"
              />
            </div>
          ))}
        </div>
      </section>

      {/* Guided Multi-Step Import Wizard */}
      <section className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <UploadCloud className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
            <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
              {t("imports.wizardTitle")}
            </h2>
          </div>
          <div className="flex gap-1.5 font-mono-tech text-[11px]">
            {[1, 2, 3].map((s) => (
              <span
                key={s}
                className={`rounded-full px-2.5 py-0.5 ${
                  step === s
                    ? "bg-[#2DE2E6]/20 text-[#2DE2E6]"
                    : "bg-[#04121F] text-[#9BB4C7]"
                }`}
              >
                {t(`imports.step${s}`)}
              </span>
            ))}
          </div>
        </div>

        {!canImport ? (
          <p className="mt-4 text-xs text-[#9BB4C7]">{t("imports.readOnlyWizard")}</p>
        ) : (
          <div className="mt-4 space-y-4">
            {step === 1 ? (
              <div className="space-y-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label htmlFor="imp-type" className="block text-[#9BB4C7]">
                      {t("imports.datasetTypeLabel")}
                    </label>
                    <select
                      id="imp-type"
                      value={datasetType}
                      onChange={(e) => {
                        const dt = e.target.value as typeof datasetType;
                        setDatasetType(dt);
                        setFilename(`sample_${dt}.csv`);
                        setCsvText(SAMPLE_CSVS[dt]);
                      }}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                    >
                      <option value="groundwater_csv">groundwater_csv</option>
                      <option value="reservoir_observations_csv">reservoir_observations_csv</option>
                      <option value="crops_csv">crops_csv</option>
                      <option value="network_csv">network_csv</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="imp-file-name" className="block text-[#9BB4C7]">
                      {t("imports.filenameLabel")}
                    </label>
                    <input
                      id="imp-file-name"
                      type="text"
                      value={filename}
                      onChange={(e) => setFilename(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                    />
                  </div>
                  <div>
                    <label htmlFor="imp-upload" className="block text-[#9BB4C7]">
                      {t("imports.uploadCsvLabel")}
                    </label>
                    <input
                      id="imp-upload"
                      type="file"
                      accept=".csv,text/csv"
                      onChange={handleFileUpload}
                      className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 text-[11px] text-[#ECF6FA]"
                    />
                  </div>
                </div>
                <textarea
                  rows={5}
                  value={csvText}
                  onChange={(e) => setCsvText(e.target.value)}
                  aria-label="CSV content"
                  className="w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] p-3 font-mono-tech text-xs text-[#ECF6FA]"
                />
                <label className="flex items-center gap-2 text-[#9BB4C7]">
                  <input
                    type="checkbox"
                    checked={isDemo}
                    onChange={(e) => setIsDemo(e.target.checked)}
                  />
                  <span>{t("imports.markIsDemo")}</span>
                </label>
                <Button type="button" size="sm" onClick={() => setStep(2)}>
                  <FileUp className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {t("imports.nextMapBtn")}
                </Button>
              </div>
            ) : null}

            {step === 2 ? (
              <div className="space-y-3 text-xs">
                <p className="text-[#9BB4C7]">{t("imports.mapColumnsBody")}</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {detectedHeaders.map((hdr) => (
                    <div
                      key={hdr}
                      className="flex items-center justify-between gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2"
                    >
                      <span className="font-mono-tech text-[#ECF6FA]">{hdr}</span>
                      <select
                        value={mapping[hdr] || ""}
                        onChange={(e) =>
                          setMapping((prev) => ({ ...prev, [hdr]: e.target.value }))
                        }
                        aria-label={`Map ${hdr}`}
                        className="rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 font-mono-tech text-[11px]"
                      >
                        <option value="">{t("imports.ignoreColumn")}</option>
                        {EXPECTED_COLS[datasetType].map((target) => (
                          <option key={target} value={target}>
                            {target}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
                {previewMut.isError ? (
                  <p className="text-red-300">{(previewMut.error as Error).message}</p>
                ) : null}
                <div className="flex gap-2">
                  <Button type="button" size="sm" variant="outline" onClick={() => setStep(1)}>
                    {t("actions.back")}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={previewMut.isPending}
                    onClick={() => previewMut.mutate()}
                  >
                    {previewMut.isPending ? t("actions.saving") : t("imports.validateDryRunBtn")}
                  </Button>
                </div>
              </div>
            ) : null}

            {step === 3 && activeJob ? (
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#8FD6E8]/20 bg-[#04121F]/65 p-3">
                  <div>
                    <span className="font-mono-tech text-[#2DE2E6]">{activeJob.filename}</span>
                    <p className="text-[#ECF6FA]">
                      {t("imports.previewCounts", {
                        valid: activeJob.rows_valid,
                        total: activeJob.rows_total,
                        errors: activeJob.errors.length,
                      })}
                    </p>
                  </div>
                  <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    SHA-256: {activeJob.checksum_sha256.slice(0, 16)}...
                  </span>
                </div>

                {activeJob.errors.length > 0 ? (
                  <div className="rounded-lg border border-red-400/35 bg-red-950/25 p-3">
                    <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-red-200">
                      <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                      {t("imports.validationErrorsHeading")}
                    </p>
                    <ul className="space-y-1 font-mono-tech text-[11px] text-red-200/90">
                      {activeJob.errors.slice(0, 8).map((er, idx) => (
                        <li key={idx}>
                          Row {String(er.row)} ({String(er.column)}): {String(er.message)}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {statusMsg ? <p className="text-[#7BD389]">{statusMsg}</p> : null}

                <div className="flex flex-wrap gap-2">
                  <Button type="button" size="sm" variant="outline" onClick={() => setStep(1)}>
                    {t("imports.startNewBtn")}
                  </Button>
                  {activeJob.status === "previewed" && activeJob.rows_valid > 0 ? (
                    <Button
                      type="button"
                      size="sm"
                      disabled={commitMut.isPending}
                      onClick={() => commitMut.mutate(activeJob.id)}
                    >
                      <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      {t("imports.confirmCommitBtn")}
                    </Button>
                  ) : null}
                </div>
              </div>
            ) : null}
          </div>
        )}
      </section>

      {/* Import Wizard Job History & Rollback */}
      <section className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
        <h2 className="font-display text-base font-medium text-[#ECF6FA]">
          {t("imports.jobHistoryTitle")}
        </h2>
        <div className="mt-3 space-y-2">
          {jobs.map((j) => (
            <div
              key={j.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2.5 text-xs"
            >
              <div>
                <p className="font-medium text-[#ECF6FA]">
                  {j.filename} ({j.dataset_type})
                </p>
                <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                  {j.status} · +{j.rows_inserted} inserted · {j.rows_updated} updated ·{" "}
                  {dateFmt.format(new Date(j.created_at))}
                </p>
              </div>
              {canImport && j.status === "committed" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={rollbackMut.isPending}
                  onClick={() => rollbackMut.mutate(j.id)}
                  className="border-[#FFB454]/45 text-[#FFB454]"
                >
                  <RotateCcw className="mr-1.5 h-3 w-3" aria-hidden="true" />
                  {t("imports.rollbackBtn")}
                </Button>
              ) : null}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
