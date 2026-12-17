"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Gavel,
  Scale,
  Send,
  ShieldAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type LegalComplianceReport,
  type TransferRiskSummary,
  type TransferScenarioItem,
  type TransferScenarioSetItem,
} from "@/lib/api";

export function TransferComplianceAndBriefPanel({
  scenarioSet,
  scenario,
  userRole,
}: {
  scenarioSet: TransferScenarioSetItem;
  scenario: TransferScenarioItem;
  userRole: string;
}) {
  const t = useTranslations("transferModule");
  const queryClient = useQueryClient();

  const canGovern = userRole === "water_admin";
  const legal = (scenario.legal_compliance || {}) as unknown as LegalComplianceReport;
  const risk = (scenario.risk_summary || {}) as TransferRiskSummary;
  const expl = (scenario.explanations || {}) as {
    summary?: string;
    bullets?: string[];
    what_would_need_to_change?: string[];
  };
  const assumptions = (scenario.assumptions || []) as Array<Record<string, unknown>>;

  const [recommendOpen, setRecommendOpen] = React.useState(false);
  const [presentOpen, setPresentOpen] = React.useState(false);
  const [rationale, setRationale] = React.useState("");
  const [authorityName, setAuthorityName] = React.useState(
    "AP Water Resources Review Committee"
  );
  const [presentNotes, setPresentNotes] = React.useState("");
  const [actionSuccess, setActionSuccess] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const briefMutation = useMutation({
    mutationFn: () =>
      apiClient.downloadTransferBriefPdf(
        scenarioSet.id,
        `${scenarioSet.set_code}-decision-brief.pdf`
      ),
    onSuccess: () => {
      setActionError(null);
      setActionSuccess("1-page Decision Brief PDF downloaded.");
    },
    onError: (err: Error) => {
      setActionSuccess(null);
      setActionError(err.message || "Failed to generate Decision Brief PDF.");
    },
  });

  const recommendMutation = useMutation({
    mutationFn: () =>
      apiClient.markTransferScenarioRecommended(scenario.id, {
        rationale: rationale.trim(),
      }),
    onSuccess: () => {
      setActionError(null);
      setActionSuccess(
        `Scenario ${scenario.scenario_code} marked 'Recommended for Discussion' (audit logged).`
      );
      setRecommendOpen(false);
      setRationale("");
      void queryClient.invalidateQueries({ queryKey: ["transfer-sets"] });
      void queryClient.invalidateQueries({
        queryKey: ["transfer-set", scenarioSet.id],
      });
    },
    onError: (err: Error) => {
      setActionError(err.message || "Unable to mark recommended.");
    },
  });

  const presentMutation = useMutation({
    mutationFn: () =>
      apiClient.presentTransferScenarioToAuthority(scenario.id, {
        authority_name: authorityName.trim(),
        notes: presentNotes.trim(),
      }),
    onSuccess: () => {
      setActionError(null);
      setActionSuccess(
        `Scenario ${scenario.scenario_code} recorded as presented to ${authorityName.trim()}.`
      );
      setPresentOpen(false);
      setPresentNotes("");
      void queryClient.invalidateQueries({ queryKey: ["transfer-sets"] });
      void queryClient.invalidateQueries({
        queryKey: ["transfer-set", scenarioSet.id],
      });
    },
    onError: (err: Error) => {
      setActionError(err.message || "Unable to record presentation.");
    },
  });

  return (
    <div className="space-y-4">
      {/* Feedback Banners */}
      {actionSuccess ? (
        <div
          role="status"
          className="rounded-xl border border-[#7BD389]/45 bg-[#7BD389]/12 px-4 py-2.5 text-xs text-[#ECF6FA]"
        >
          <CheckCircle2 className="mr-1.5 inline h-4 w-4 text-[#7BD389]" aria-hidden="true" />
          {actionSuccess}
        </div>
      ) : null}
      {actionError ? (
        <div
          role="alert"
          className="rounded-xl border border-red-400/50 bg-red-950/35 px-4 py-2.5 text-xs text-red-100"
        >
          {actionError}
        </div>
      ) : null}

      {/* Governance & Decision Brief Bar */}
      <GlassPanel className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Gavel className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
            <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
              Governance Record & 1-Page Decision Brief
            </h3>
          </div>
          <p className="text-xs text-[#9BB4C7]">
            {canGovern
              ? "Recommendations require written rationale and are strictly audit-logged. No gate/pump hardware control exists."
              : userRole === "analyst"
              ? t("analystNoApprove")
              : t("readOnlyAuditor")}
          </p>
          {scenario.recommended_rationale ? (
            <p className="font-mono-tech text-[11px] text-[#2DE2E6]">
              Discussion Rationale: {scenario.recommended_rationale}
            </p>
          ) : null}
          {scenario.presented_authority_name ? (
            <p className="font-mono-tech text-[11px] text-[#8ED6FF]">
              Presented to: {scenario.presented_authority_name} — {scenario.presented_notes}
            </p>
          ) : null}
        </div>

        {canGovern ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={briefMutation.isPending}
              onClick={() => briefMutation.mutate()}
            >
              <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {briefMutation.isPending ? "Generating PDF..." : t("governance.downloadBrief")}
            </Button>

            <Button
              type="button"
              size="sm"
              disabled={scenario.feasibility_status !== "feasible"}
              onClick={() => {
                setActionError(null);
                setRecommendOpen(true);
              }}
            >
              <FileText className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {t("governance.markRecommended")}
            </Button>

            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={scenario.feasibility_status !== "feasible"}
              onClick={() => {
                setActionError(null);
                setPresentOpen(true);
              }}
            >
              <Send className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {t("governance.presentToAuthority")}
            </Button>
          </div>
        ) : null}
      </GlassPanel>

      {/* Modals for Mark Recommended & Present to Authority */}
      {recommendOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t("governance.markRecommended")}
          className="rounded-2xl border border-[#2DE2E6]/50 bg-[#04121F] p-4 shadow-xl"
        >
          <h4 className="font-display text-sm font-semibold text-[#ECF6FA]">
            {t("governance.markRecommended")} — {scenario.title}
          </h4>
          <label
            htmlFor="tr-rationale-input"
            className="mt-2 block text-xs text-[#B7CEDA]"
          >
            {t("governance.rationaleLabel")}
          </label>
          <textarea
            id="tr-rationale-input"
            rows={3}
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            placeholder={t("governance.rationalePlaceholder")}
            className="mt-1.5 w-full rounded-xl border border-[#8FD6E8]/25 bg-[#071A2C] p-2.5 text-xs text-[#ECF6FA]"
          />
          <div className="mt-3 flex justify-end gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setRecommendOpen(false)}
            >
              {t("governance.cancelBtn")}
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={rationale.trim().length < 5 || recommendMutation.isPending}
              onClick={() => recommendMutation.mutate()}
            >
              {recommendMutation.isPending ? "Saving..." : t("governance.submitBtn")}
            </Button>
          </div>
        </div>
      ) : null}

      {presentOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t("governance.presentToAuthority")}
          className="rounded-2xl border border-[#56B4E9]/50 bg-[#04121F] p-4 shadow-xl"
        >
          <h4 className="font-display text-sm font-semibold text-[#ECF6FA]">
            {t("governance.presentToAuthority")} — {scenario.title}
          </h4>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="tr-auth-name" className="block text-xs text-[#B7CEDA]">
                {t("governance.authorityLabel")}
              </label>
              <input
                id="tr-auth-name"
                type="text"
                value={authorityName}
                onChange={(e) => setAuthorityName(e.target.value)}
                placeholder={t("governance.authorityPlaceholder")}
                className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-2 text-xs text-[#ECF6FA]"
              />
            </div>
            <div>
              <label htmlFor="tr-auth-notes" className="block text-xs text-[#B7CEDA]">
                {t("governance.notesLabel")}
              </label>
              <input
                id="tr-auth-notes"
                type="text"
                value={presentNotes}
                onChange={(e) => setPresentNotes(e.target.value)}
                placeholder="Tabled for committee review..."
                className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-2 text-xs text-[#ECF6FA]"
              />
            </div>
          </div>
          <div className="mt-3 flex justify-end gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setPresentOpen(false)}
            >
              {t("governance.cancelBtn")}
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                authorityName.trim().length < 3 ||
                presentNotes.trim().length < 5 ||
                presentMutation.isPending
              }
              onClick={() => presentMutation.mutate()}
            >
              {presentMutation.isPending ? "Saving..." : t("governance.submitBtn")}
            </Button>
          </div>
        </div>
      ) : null}

      {/* Explanations & Infeasibility "What would need to change" */}
      <GlassPanel className="space-y-3 p-4">
        <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
          {t("compliance.explanationsHeading")}
        </h3>
        <ul className="list-disc space-y-1.5 pl-5 text-xs text-[#B7CEDA]">
          {(expl.bullets || []).map((b, i) => (
            <li key={i}>{b}</li>
          ))}
        </ul>

        {(expl.what_would_need_to_change || []).length > 0 ? (
          <div
            role="note"
            className="rounded-xl border border-[#FFB454]/45 bg-[#FFB454]/12 p-3 text-xs text-[#ECF6FA]"
          >
            <p className="flex items-center gap-1.5 font-mono-tech text-[11px] font-bold uppercase text-[#FFB454]">
              <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("compliance.whatNeedsToChange")}</span>
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[#ECF6FA]">
              {(expl.what_would_need_to_change || []).map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </GlassPanel>

      {/* Legal & Tribunal Compliance Table */}
      <GlassPanel className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Scale className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
            <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
              {t("compliance.heading")}
            </h3>
          </div>
          <span className="font-mono-tech text-[11px] uppercase text-[#9BB4C7]">
            Overall:{" "}
            <strong
              className={
                legal.overall_status === "pass" ? "text-[#7BD389]" : "text-[#FFB454]"
              }
            >
              {legal.overall_status || "unknown"}
            </strong>
          </span>
        </div>

        {(legal.missing_constraints || []).length > 0 ? (
          <div
            role="alert"
            className="rounded-xl border border-[#FFB454]/55 bg-[#FFB454]/15 p-3 text-xs text-[#ECF6FA]"
          >
            <p className="flex items-center gap-1.5 font-semibold text-[#FFB454]">
              <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{t("compliance.missingBlockedTitle")}</span>
            </p>
            <p className="mt-1 text-[#B7CEDA]">{t("compliance.missingBlockedBody")}</p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[#FFB454]">
              {legal.missing_constraints.map((mc, i) => (
                <li key={i}>
                  <span className="font-mono-tech uppercase">[{mc.status}]</span>{" "}
                  {mc.message}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#8FD6E8]/20 font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                <th className="py-2 pr-3">Rule</th>
                <th className="py-2 pr-3">{t("compliance.sourceDoc")}</th>
                <th className="py-2 pr-3">{t("compliance.limitSummary")}</th>
                <th className="py-2 pr-3">{t("compliance.observedSummary")}</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10">
              {(legal.checks || []).map((ck) => (
                <tr key={ck.code} className="text-[#B7CEDA]">
                  <td className="py-2 pr-3 font-medium text-[#ECF6FA]">
                    {ck.title}{" "}
                    <span className="block font-mono-tech text-[10px] text-[#9BB4C7]">
                      {ck.code} ({ck.period})
                    </span>
                  </td>
                  <td className="py-2 pr-3 font-mono-tech text-[11px]">{ck.source_document}</td>
                  <td className="py-2 pr-3">{ck.limit_summary}</td>
                  <td className="py-2 pr-3">{ck.observed_summary}</td>
                  <td className="py-2">
                    <span
                      className={`inline-block rounded-full border px-2 py-0.5 font-mono-tech text-[10px] uppercase ${
                        ck.status === "pass"
                          ? "border-[#7BD389]/50 bg-[#7BD389]/15 text-[#7BD389]"
                          : "border-[#D55E00]/60 bg-[#D55E00]/15 text-[#FF9B6A]"
                      }`}
                    >
                      {ck.status}
                    </span>
                  </td>
                </tr>
              ))}
              {(legal.checks || []).length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-[#9BB4C7]">
                    No active legal constraints attached to this scenario set.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </GlassPanel>

      {/* 3x3 Inflow Risk Matrix (when present) */}
      {(risk.matrix_cells || []).length > 0 ? (
        <GlassPanel className="space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
              {t("charts.matrixHeading")}
            </h3>
            <span className="font-mono-tech text-[11px] text-[#2DE2E6]">
              E[Transfer]: {Number(risk.expected_transfer_tmc ?? 0).toFixed(2)} TMC ·{" "}
              Range:{" "}
              {risk.transfer_range_tmc
                ? `${risk.transfer_range_tmc[0].toFixed(2)}–${risk.transfer_range_tmc[1].toFixed(2)} TMC`
                : "N/A"}{" "}
              · Feasible Prob: {Math.round(Number(risk.feasible_probability ?? 0) * 100)}%
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {(risk.matrix_cells || []).map((cell, i) => (
              <div
                key={i}
                className={`rounded-xl border p-2.5 text-xs ${
                  cell.feasible
                    ? "border-[#8FD6E8]/25 bg-[#04121F]/80"
                    : "border-[#D55E00]/45 bg-[#D55E00]/10"
                }`}
              >
                <div className="flex items-center justify-between font-mono-tech text-[10px]">
                  <span className="uppercase text-[#2DE2E6]">
                    GDV:{cell.godavari_inflow} × KRS:{cell.krishna_inflow}
                  </span>
                  <span className="text-[#9BB4C7]">
                    p={cell.prior_weight.toFixed(4)}
                  </span>
                </div>
                <p className="mt-1 font-display text-sm font-semibold text-[#ECF6FA]">
                  {cell.feasible ? `${cell.transfer_tmc.toFixed(2)} TMC` : "INFEASIBLE"}
                </p>
                <p className="font-mono-tech text-[10px] text-[#B7CEDA]">
                  GDV End: {cell.godavari_end_tmc.toFixed(2)} TMC · KRS Def:{" "}
                  {cell.krishna_deficit_mcm.toFixed(1)} MCM
                </p>
              </div>
            ))}
          </div>
        </GlassPanel>
      ) : null}

      {/* Assumptions & Provenance Ledger */}
      <GlassPanel className="space-y-2.5 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
            {t("compliance.assumptionsHeading")}
          </h3>
          <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
            Solver: {scenario.solver_version || "HiGHS"} · Seed: {scenario.random_seed} · Hash:{" "}
            {scenario.input_snapshot_hash?.slice(0, 12) || "N/A"}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {assumptions.map((a, idx) => (
            <div
              key={idx}
              className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5 text-[11px]"
            >
              <span className="font-medium text-[#ECF6FA]">
                {String(a.parameter || "Parameter")}
              </span>
              <p className="mt-0.5 font-mono-tech text-[#2DE2E6]">
                {String(a.value ?? "")} {String(a.unit ?? "")}
              </p>
              <p className="text-[10px] text-[#9BB4C7]">
                {String(a.source || "Demo")} ({String(a.quality || "estimated")})
              </p>
            </div>
          ))}
        </div>
      </GlassPanel>
    </div>
  );
}
