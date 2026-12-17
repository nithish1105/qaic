"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import { CalendarClock, Download, FileSpreadsheet, Mail, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminErrorState,
  AdminLoadingSkeleton,
  useLocaleFormatters,
} from "./AdminUiPrimitives";

const scheduleSchema = z.object({
  name: z.string().trim().min(3).max(160),
  template_id: z.enum([
    "season_summary",
    "village_allocation",
    "head_tail_fairness",
    "request_statistics",
    "reservoir_status",
    "optimizer_benchmark",
    "data_quality",
  ]),
  format: z.enum(["pdf", "xlsx", "csv"]),
  season: z.enum(["kharif", "rabi", "zaid"]),
  scenario: z.enum(["dry", "normal", "wet"]),
  cron_expr: z.string().trim().min(5),
  recipients_raw: z.string().trim().min(5),
});

type ScheduleValues = z.infer<typeof scheduleSchema>;

export function ReportsBuilderView() {
  const { user, scopeDistrictLgd } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();
  const queryClient = useQueryClient();

  const [season, setSeason] = React.useState<"kharif" | "rabi" | "zaid">("kharif");
  const [scenario, setScenario] = React.useState<"dry" | "normal" | "wet">("normal");
  const [dispatchMsg, setDispatchMsg] = React.useState<string | null>(null);
  const [downloadErr, setDownloadErr] = React.useState<string | null>(null);

  const canSchedule = user?.role === "super_admin" || user?.role === "water_admin";

  const templatesQuery = useQuery({
    queryKey: ["report-templates"],
    queryFn: () => apiClient.listReportTemplates(),
  });

  const schedulesQuery = useQuery({
    queryKey: ["report-schedules"],
    queryFn: () => apiClient.listScheduledReports(),
  });

  const form = useForm<ScheduleValues>({
    resolver: zodResolver(scheduleSchema),
    defaultValues: {
      name: "Weekly Allocation Compliance Digest",
      template_id: "village_allocation",
      format: "pdf",
      season: "kharif",
      scenario: "normal",
      cron_expr: "0 7 * * 1",
      recipients_raw: "water_admin@qwater-ap.demo, auditor@qwater-ap.demo",
    },
  });

  const createMut = useMutation({
    mutationFn: (vals: ScheduleValues) =>
      apiClient.createScheduledReport({
        name: vals.name,
        template_id: vals.template_id,
        format: vals.format,
        scope_district_lgd: scopeDistrictLgd ?? null,
        season: vals.season,
        scenario: vals.scenario,
        cron_expr: vals.cron_expr,
        recipients: vals.recipients_raw
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      }),
    onSuccess: async () => {
      setDispatchMsg(t("reports.scheduleCreated"));
      await queryClient.invalidateQueries({ queryKey: ["report-schedules"] });
    },
  });

  const triggerMut = useMutation({
    mutationFn: (id: string) => apiClient.triggerScheduledReport(id),
    onSuccess: async () => {
      setDispatchMsg(t("reports.dispatchedConsole"));
      await queryClient.invalidateQueries({ queryKey: ["report-schedules"] });
    },
  });

  async function handleDownload(templateId: string, fmt: "pdf" | "xlsx" | "csv") {
    setDownloadErr(null);
    try {
      await apiClient.downloadBinary(
        apiClient.reportDownloadUrl({
          template_id: templateId,
          format: fmt,
          district_lgd: scopeDistrictLgd,
          season,
          scenario,
        }),
        `qwater_${templateId}.${fmt}`
      );
    } catch (err) {
      setDownloadErr((err as Error).message);
    }
  }

  if (templatesQuery.isLoading) return <AdminLoadingSkeleton rows={4} />;
  if (templatesQuery.isError) {
    return (
      <AdminErrorState
        error={(templatesQuery.error as Error).message}
        onRetry={() => void templatesQuery.refetch()}
      />
    );
  }

  const templates = templatesQuery.data || [];
  const schedules = schedulesQuery.data || [];

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("reports.title")}</h1>
          <p className="mt-1 text-sm text-[#9BB4C7]">{t("reports.subtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            value={season}
            onChange={(e) => setSeason(e.target.value as "kharif" | "rabi" | "zaid")}
            aria-label={t("reports.seasonLabel")}
            className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
          >
            <option value="kharif">kharif</option>
            <option value="rabi">rabi</option>
            <option value="zaid">zaid</option>
          </select>
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value as "dry" | "normal" | "wet")}
            aria-label={t("reports.scenarioLabel")}
            className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
          >
            <option value="normal">normal</option>
            <option value="dry">dry</option>
            <option value="wet">wet</option>
          </select>
        </div>
      </div>

      {downloadErr ? <p className="text-xs text-red-300">{downloadErr}</p> : null}

      {/* Official Report Templates */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {templates.map((tpl) => (
          <div
            key={tpl.id}
            className="q-panel flex flex-col justify-between rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5"
          >
            <div>
              <div className="flex items-center gap-2 text-[#2DE2E6]">
                <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
                <span className="font-mono-tech text-[10px] uppercase">{tpl.id}</span>
              </div>
              <h2 className="mt-2 font-display text-base font-medium text-[#ECF6FA]">{tpl.name}</h2>
              <p className="mt-1 text-xs text-[#9BB4C7]">{tpl.description}</p>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {(["pdf", "xlsx", "csv"] as const).map((fmt) => (
                <Button
                  key={fmt}
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void handleDownload(tpl.id, fmt)}
                >
                  <Download className="mr-1.5 h-3 w-3" aria-hidden="true" />
                  {fmt.toUpperCase()}
                </Button>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Scheduled Email Dispatches */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-7">
          <div className="flex items-center gap-2">
            <CalendarClock className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
            <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
              {t("reports.schedulesHeading")}
            </h2>
          </div>
          {dispatchMsg ? <p className="mt-2 text-xs text-[#7BD389]">{dispatchMsg}</p> : null}
          <div className="mt-4 space-y-3">
            {schedules.map((sch) => (
              <div
                key={sch.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3.5 text-xs"
              >
                <div>
                  <p className="font-medium text-[#ECF6FA]">{sch.name}</p>
                  <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                    {sch.template_id} · {sch.format.toUpperCase()} · {sch.cron_expr} ·{" "}
                    {sch.recipients.join(", ")}
                  </p>
                  {sch.last_run_at ? (
                    <p className="mt-0.5 font-mono-tech text-[10px] text-[#7BD389]">
                      {t("reports.lastSent")}: {dateFmt.format(new Date(sch.last_run_at))}
                    </p>
                  ) : null}
                </div>
                {canSchedule ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={triggerMut.isPending}
                    onClick={() => triggerMut.mutate(sch.id)}
                  >
                    <Send className="mr-1.5 h-3 w-3" aria-hidden="true" />
                    {t("reports.triggerNowBtn")}
                  </Button>
                ) : null}
              </div>
            ))}
          </div>
        </div>

        <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-5">
          <div className="flex items-center gap-2">
            <Mail className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
            <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
              {t("reports.createScheduleTitle")}
            </h2>
          </div>
          {canSchedule ? (
            <form
              onSubmit={form.handleSubmit((vals) => createMut.mutate(vals))}
              className="mt-4 space-y-3"
            >
              <div>
                <label htmlFor="sch-name" className="block text-xs text-[#9BB4C7]">
                  {t("reports.scheduleNameLabel")}
                </label>
                <input
                  id="sch-name"
                  type="text"
                  {...form.register("name")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="sch-tpl" className="block text-xs text-[#9BB4C7]">
                    {t("reports.templateLabel")}
                  </label>
                  <select
                    id="sch-tpl"
                    {...form.register("template_id")}
                    className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-2 text-xs text-[#ECF6FA]"
                  >
                    {templates.map((tp) => (
                      <option key={tp.id} value={tp.id}>
                        {tp.id}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="sch-fmt" className="block text-xs text-[#9BB4C7]">
                    {t("reports.formatLabel")}
                  </label>
                  <select
                    id="sch-fmt"
                    {...form.register("format")}
                    className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-2 text-xs text-[#ECF6FA]"
                  >
                    <option value="pdf">PDF</option>
                    <option value="xlsx">XLSX</option>
                    <option value="csv">CSV</option>
                  </select>
                </div>
              </div>
              <div>
                <label htmlFor="sch-cron" className="block text-xs text-[#9BB4C7]">
                  {t("reports.cronLabel")}
                </label>
                <input
                  id="sch-cron"
                  type="text"
                  {...form.register("cron_expr")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#ECF6FA]"
                />
              </div>
              <div>
                <label htmlFor="sch-rec" className="block text-xs text-[#9BB4C7]">
                  {t("reports.recipientsLabel")}
                </label>
                <input
                  id="sch-rec"
                  type="text"
                  {...form.register("recipients_raw")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                />
              </div>
              <Button type="submit" disabled={createMut.isPending} className="w-full">
                {createMut.isPending ? t("actions.saving") : t("reports.saveScheduleBtn")}
              </Button>
            </form>
          ) : (
            <p className="mt-4 text-xs text-[#9BB4C7]">{t("reports.scheduleRestricted")}</p>
          )}
        </div>
      </div>
    </div>
  );
}
