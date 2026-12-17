"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { Database, Download, Play, Save, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type CropReferenceItem,
  type DataHealthResponse,
  type DemandJobStatusResponse,
} from "@/lib/api";

export function CropEditorPanel({
  crops,
  canEdit,
  onRefresh,
}: {
  crops: CropReferenceItem[];
  canEdit: boolean;
  onRefresh: () => Promise<void>;
}) {
  const [selectedCode, setSelectedCode] = React.useState(crops[0]?.crop_code ?? "");
  const activeCrop = crops.find((c) => c.crop_code === selectedCode) ?? crops[0] ?? null;

  const [eff, setEff] = React.useState("");
  const [puddling, setPuddling] = React.useState("");
  const [perc, setPerc] = React.useState("");
  const [stages, setStages] = React.useState<CropReferenceItem["stages"]>([]);
  const [csvText, setCsvText] = React.useState("");
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (activeCrop) {
      setEff(String(activeCrop.default_efficiency));
      setPuddling(String(activeCrop.puddling_mm));
      setPerc(String(activeCrop.percolation_mm_day));
      setStages(activeCrop.stages.map((s) => ({ ...s })));
    }
  }, [activeCrop?.crop_code, activeCrop]);

  async function handleSaveCrop(e: React.FormEvent) {
    e.preventDefault();
    if (!activeCrop) return;
    setErr(null);
    setStatusMsg(null);
    try {
      await apiClient.updateCrop(activeCrop.crop_code, {
        default_efficiency: Number(eff),
        puddling_mm: Number(puddling),
        percolation_mm_day: Number(perc),
        stages,
      });
      setStatusMsg(`Saved & audited FAO-56 parameters for ${activeCrop.crop_code}.`);
      await onRefresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Crop save failed.");
    }
  }

  async function handleImportCsv() {
    setErr(null);
    setStatusMsg(null);
    try {
      const rep = await apiClient.importCropsCsv(csvText, false);
      setStatusMsg(
        `CSV import: +${rep.inserted} inserted, ~${rep.updated} updated, errors=${rep.errors.length}.`
      );
      if (rep.errors.length > 0) {
        setErr(rep.errors.slice(0, 3).join(" | "));
      }
      await onRefresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "CSV import failed.");
    }
  }

  const templateUrl = `${(
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
  ).replace(/\/$/, "")}/demand/crops/template.csv`;

  return (
    <div className="space-y-6">
      {!canEdit ? (
        <div className="rounded-md border border-[#8FD6E8]/20 bg-[#071A2C]/70 px-4 py-2.5 text-xs text-[#9BB4C7]">
          Read-only view: Water Admin or Super Admin role required to edit FAO-56 Kc tables or upload crop acreage CSVs.
        </div>
      ) : null}

      {statusMsg ? (
        <div className="rounded border border-[#7BD389]/45 bg-[#7BD389]/10 p-3 text-xs text-[#9FE4AA]">
          {statusMsg}
        </div>
      ) : null}
      {err ? (
        <div role="alert" className="rounded border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
          {err}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <GlassPanel className="p-4 lg:col-span-4">
          <h3 className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
            Crop Catalog ({crops.length})
          </h3>
          <div className="mt-3 space-y-2">
            {crops.map((c) => (
              <button
                key={c.crop_code}
                type="button"
                onClick={() => setSelectedCode(c.crop_code)}
                className={`flex w-full items-center justify-between rounded-md border px-3 py-2 text-left text-xs ${
                  activeCrop?.crop_code === c.crop_code
                    ? "border-[#2DE2E6]/60 bg-[#2DE2E6]/12 text-[#ECF6FA]"
                    : "border-[#8FD6E8]/15 bg-[#04121F]/65 text-[#A5BED0]"
                }`}
              >
                <div>
                  <p className="font-medium">{c.name_en}</p>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {c.crop_code} · Ea={c.default_efficiency}
                  </p>
                </div>
                {c.is_paddy ? (
                  <span className="rounded bg-[#7BD389]/15 px-1.5 py-0.5 font-mono-tech text-[9px] text-[#7BD389]">
                    PADDY
                  </span>
                ) : null}
              </button>
            ))}
          </div>
        </GlassPanel>

        <GlassPanel className="p-5 lg:col-span-8">
          {activeCrop ? (
            <form onSubmit={handleSaveCrop} className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#8FD6E8]/15 pb-3">
                <div>
                  <h3 className="font-display text-xl text-[#ECF6FA]">
                    {activeCrop.name_en} ({activeCrop.crop_code})
                  </h3>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {activeCrop.source_reference}
                  </p>
                </div>
                {canEdit ? (
                  <Button type="submit" variant="aqua" size="sm">
                    <Save className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Save & Audit</span>
                  </Button>
                ) : null}
              </div>

              <div className="grid gap-3 sm:grid-cols-3 text-xs">
                <label className="space-y-1">
                  <span className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    Field Application Eff (Ea)
                  </span>
                  <input
                    type="number"
                    step="0.01"
                    min="0.25"
                    max="0.98"
                    disabled={!canEdit}
                    value={eff}
                    onChange={(e) => setEff(e.target.value)}
                    className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-[#ECF6FA]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    Puddling Prep (mm)
                  </span>
                  <input
                    type="number"
                    step="5"
                    min="0"
                    disabled={!canEdit}
                    value={puddling}
                    onChange={(e) => setPuddling(e.target.value)}
                    className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-[#ECF6FA]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                    Percolation (mm/day)
                  </span>
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    disabled={!canEdit}
                    value={perc}
                    onChange={(e) => setPerc(e.target.value)}
                    className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-[#ECF6FA]"
                  />
                </label>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {stages.map((st, idx) => (
                  <div
                    key={st.stage}
                    className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3 text-xs"
                  >
                    <p className="font-mono-tech text-[10px] uppercase text-[#2DE2E6]">
                      Stage: {st.stage}
                    </p>
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="text-[10px] text-[#9BB4C7]">Kc value</span>
                        <input
                          type="number"
                          step="0.01"
                          disabled={!canEdit}
                          value={st.kc_value}
                          onChange={(e) => {
                            const next = [...stages];
                            next[idx] = { ...st, kc_value: Number(e.target.value) };
                            setStages(next);
                          }}
                          className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1 text-[#ECF6FA]"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[10px] text-[#9BB4C7]">Duration (days)</span>
                        <input
                          type="number"
                          disabled={!canEdit}
                          value={st.duration_days}
                          onChange={(e) => {
                            const next = [...stages];
                            next[idx] = { ...st, duration_days: Number(e.target.value) };
                            setStages(next);
                          }}
                          className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1 text-[#ECF6FA]"
                        />
                      </label>
                    </div>
                  </div>
                ))}
              </div>
            </form>
          ) : null}

          <div className="mt-6 border-t border-[#8FD6E8]/15 pt-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono-tech text-[10px] uppercase text-[#7BD389]">
                Import Village Crop Acreage CSV
              </p>
              <a
                href={templateUrl}
                className="inline-flex items-center gap-1 rounded border border-[#2DE2E6]/35 px-2.5 py-1 font-mono-tech text-[10px] text-[#2DE2E6]"
              >
                <Download className="h-3 w-3" aria-hidden="true" />
                <span>Download Template CSV</span>
              </a>
            </div>
            <textarea
              rows={4}
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
              disabled={!canEdit}
              placeholder="village_lgd_code,season,crop_code,year,area_ha,irrigated_area_ha,source"
              className="mt-2 w-full rounded border border-[#8FD6E8]/20 bg-[#04121F] p-2.5 font-mono-tech text-[11px] text-[#ECF6FA]"
            />
            {canEdit ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="mt-2"
                onClick={() => void handleImportCsv()}
                disabled={!csvText.trim()}
              >
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Validate & Import CSV</span>
              </Button>
            ) : null}
          </div>
        </GlassPanel>
      </div>
    </div>
  );
}

export function DataHealthPanel({
  health,
  season,
  districtLgd,
  canRecompute,
  onCompleted,
}: {
  health: DataHealthResponse | null;
  season: "kharif" | "rabi" | "zaid";
  districtLgd: number | undefined;
  canRecompute: boolean;
  onCompleted: () => Promise<void>;
}) {
  const t = useTranslations("demandUi");
  const [rainMethod, setRainMethod] = React.useState<"usda_scs" | "fixed_percentage">("usda_scs");
  const [activeJob, setActiveJob] = React.useState<DemandJobStatusResponse | null>(null);
  const [trainingMsg, setTrainingMsg] = React.useState<string | null>(null);

  async function handleTriggerRecompute() {
    setTrainingMsg(null);
    const job = await apiClient.triggerDemandRecompute({
      season,
      year: 2025,
      district_lgd_code: districtLgd ?? null,
      effective_rain_method: rainMethod,
    });
    setActiveJob(job);
    for (let i = 0; i < 8; i++) {
      await new Promise((r) => setTimeout(r, 700));
      const latest = await apiClient.getDemandJobStatus(job.id);
      setActiveJob(latest);
      if (latest.status === "completed" || latest.status === "failed") {
        await onCompleted();
        break;
      }
    }
  }

  async function handleTrainCandidate() {
    setTrainingMsg("Training time-aware ML models...");
    const models = await apiClient.trainMlModels(season, 2025);
    setTrainingMsg(
      `Registered ${models.length} inactive candidate versions (${models.map((m) => m.model_key).join(", ")}). Inspect ML Registry to review metrics & activate.`
    );
    await onCompleted();
  }

  return (
    <div className="space-y-6">
      {canRecompute ? (
        <GlassPanel className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h3 className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
                FAO-56 Physics Recomputation & ML Training Queue
              </h3>
              <p className="mt-1 text-xs text-[#9BB4C7]">
                Queues a background Arq/async job recomputing ET₀, ETc, Dry/Normal/Wet scenarios & stress indices.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={rainMethod}
                onChange={(e) => setRainMethod(e.target.value as "usda_scs" | "fixed_percentage")}
                className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-xs text-[#ECF6FA]"
              >
                <option value="usda_scs">Effective Rain: USDA SCS</option>
                <option value="fixed_percentage">Effective Rain: Fixed 70%</option>
              </select>
              <Button variant="aqua" size="sm" onClick={() => void handleTriggerRecompute()}>
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("recomputeBtn")}</span>
              </Button>
              <Button variant="ghost" size="sm" onClick={() => void handleTrainCandidate()}>
                <span>Train Candidate ML Version</span>
              </Button>
            </div>
          </div>
          {activeJob ? (
            <div className="mt-3 rounded border border-[#2DE2E6]/30 bg-[#04121F]/70 px-3 py-2 font-mono-tech text-xs text-[#2DE2E6]">
              Job {activeJob.id.slice(0, 8)} · Status: {activeJob.status} ({activeJob.progress_pct}%)
            </div>
          ) : null}
          {trainingMsg ? (
            <div className="mt-3 rounded border border-[#7BD389]/35 bg-[#7BD389]/10 px-3 py-2 text-xs text-[#7BD389]">
              {trainingMsg}
            </div>
          ) : null}
        </GlassPanel>
      ) : null}

      {health ? (
        <div className="space-y-4">
          {health.stale_warnings.length > 0 || health.missing_data_warnings.length > 0 ? (
            <div className="rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/10 p-4 text-xs text-[#FFD18C]">
              <p className="font-mono-tech uppercase">Ingestion Health Advisories</p>
              <ul className="mt-1.5 list-disc pl-4 space-y-1">
                {health.stale_warnings.map((w, i) => (
                  <li key={`s-${i}`}>{w}</li>
                ))}
                {health.missing_data_warnings.map((w, i) => (
                  <li key={`m-${i}`}>{w}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {health.connectors.map((c) => (
              <GlassPanel key={c.id} className="p-4 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 font-mono-tech uppercase text-[#2DE2E6]">
                    <Database className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{c.connector_key}</span>
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 font-mono-tech text-[10px] ${
                      c.is_demo ? "bg-[#FFB454]/15 text-[#FFB454]" : "bg-[#7BD389]/15 text-[#7BD389]"
                    }`}
                  >
                    {c.quality_badge}
                  </span>
                </div>
                <p className="mt-2 font-mono-tech text-[#ECF6FA]">Records: {c.records_ingested}</p>
                <p className="font-mono-tech text-[11px] text-[#9BB4C7]">
                  Missing fields: {c.missing_fields_count} · SHA {c.checksum_sha256?.slice(0, 10) ?? "-"}
                </p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">{c.notes}</p>
              </GlassPanel>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
