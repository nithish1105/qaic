"use client";

import * as React from "react";
import { CheckCircle2, Lock, ShieldCheck, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  ApiError,
  apiClient,
  type AuthUserSummary,
  type OptimizerConstraintsResponse,
  type OptimizerRunHeaderItem,
} from "@/lib/api";

export function ApprovalPanel({
  user,
  activeRun,
  constraints,
  approveBtnLabel,
  rejectBtnLabel,
  onDecisionDone,
}: {
  user: AuthUserSummary | null;
  activeRun: OptimizerRunHeaderItem | null;
  constraints: OptimizerConstraintsResponse | null;
  approveBtnLabel: string;
  rejectBtnLabel: string;
  onDecisionDone: () => Promise<void>;
}) {
  const [comment, setComment] = React.useState("");
  const [allowOverride, setAllowOverride] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const [okMsg, setOkMsg] = React.useState<string | null>(null);

  if (!activeRun) {
    return (
      <GlassPanel className="p-8 text-center text-xs text-[#9BB4C7]">
        Select a completed optimization run to inspect binding constraints, LP shadow prices, and approval gates.
      </GlassPanel>
    );
  }

  const safety = (activeRun.safety_checks ?? {}) as Record<string, unknown>;
  const canDecideRole = user?.role === "water_admin";
  const isDecidable =
    activeRun.status === "completed" || activeRun.status === "completed_pending_approval";
  const approvalReady = Boolean(safety.approval_ready ?? true);

  async function handleAction(kind: "approve" | "reject") {
    if (!activeRun || comment.trim().length < 5) return;
    setBusy(true);
    setErr(null);
    setOkMsg(null);
    try {
      if (kind === "approve") {
        await apiClient.approveOptimizerRun(activeRun.id, {
          comment: comment.trim(),
          allow_drinking_override: allowOverride,
        });
        setOkMsg(`Run ${activeRun.run_code} approved immutably and linked farmers notified.`);
      } else {
        await apiClient.rejectOptimizerRun(activeRun.id, {
          comment: comment.trim(),
          allow_drinking_override: false,
        });
        setOkMsg(`Run ${activeRun.run_code} rejected and logged immutably.`);
      }
      setComment("");
      await onDecisionDone();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Decision failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-5 lg:grid-cols-12">
        <GlassPanel className="p-5 lg:col-span-5 space-y-4">
          <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            <span>SAFETY CHECK GATE ({activeRun.run_code})</span>
          </p>
          <div className="space-y-2 text-xs">
            {[
              ["No negative / sub-dead reservoir storage", Boolean(safety.no_negative_storage)],
              ["No canal or link capacity violation", Boolean(safety.no_capacity_violation)],
              [
                `Drinking-water reserve satisfied (${String(safety.drinking_satisfaction_pct ?? 100)}%)`,
                Boolean(safety.drinking_tier_met),
              ],
            ].map(([label, ok], idx) => (
              <div
                key={idx}
                className="flex items-center justify-between rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 px-3 py-2"
              >
                <span className="text-[#D3E6F2]">{label as string}</span>
                {ok ? (
                  <span className="inline-flex items-center gap-1 font-mono-tech text-[#7BD389]">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> PASS
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 font-mono-tech text-[#FFB454]">
                    <XCircle className="h-3.5 w-3.5" aria-hidden="true" /> WARN
                  </span>
                )}
              </div>
            ))}
          </div>

          {err ? (
            <div role="alert" className="rounded border border-[#FFB454]/60 bg-[#FFB454]/15 px-3 py-2 text-xs text-[#FFD18C]">
              {err}
            </div>
          ) : null}
          {okMsg ? (
            <div className="rounded border border-[#7BD389]/50 bg-[#7BD389]/15 px-3 py-2 text-xs text-[#9FE4AA]">
              {okMsg}
            </div>
          ) : null}

          {!canDecideRole ? (
            <div className="flex items-center gap-2 rounded border border-[#8FD6E8]/20 bg-[#04121F] px-3 py-2.5 text-xs text-[#9BB4C7]">
              <Lock className="h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
              <span>
                Only authenticated <span className="font-mono-tech text-[#ECF6FA]">water_admin</span> accounts can sign off or reject recommendations.
              </span>
            </div>
          ) : isDecidable ? (
            <div className="space-y-3 pt-1">
              <textarea
                rows={3}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="Official approval/rejection justification (minimum 5 characters)..."
                className="w-full rounded-md border border-[#8FD6E8]/25 bg-[#04121F] p-2.5 text-xs text-[#ECF6FA] placeholder:text-[#6D8BA0]"
              />
              {!approvalReady ? (
                <label className="flex items-center gap-2 text-xs text-[#FFB454]">
                  <input
                    type="checkbox"
                    checked={allowOverride}
                    onChange={(e) => setAllowOverride(e.target.checked)}
                  />
                  <span>Explicitly override drinking-tier warning with documented justification</span>
                </label>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  size="sm"
                  disabled={busy || comment.trim().length < 5 || (!approvalReady && !allowOverride)}
                  onClick={() => handleAction("approve")}
                >
                  {approveBtnLabel}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy || comment.trim().length < 5}
                  onClick={() => handleAction("reject")}
                >
                  {rejectBtnLabel}
                </Button>
              </div>
            </div>
          ) : (
            <p className="rounded border border-[#8FD6E8]/15 bg-[#04121F] px-3 py-2 font-mono-tech text-xs text-[#8FD6E8]">
              Run status is currently <span className="text-[#ECF6FA] uppercase">{activeRun.status}</span> (already decided or incomplete).
            </p>
          )}
        </GlassPanel>

        <GlassPanel className="p-5 lg:col-span-7">
          <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#7BD389]">
            RESERVOIR STORAGE & CARRY-OVER TRAJECTORIES (M³)
          </p>
          <div className="mt-3 max-h-72 overflow-auto rounded-md border border-[#8FD6E8]/15">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[10px] uppercase text-[#8FD6E8]">
                <tr>
                  <th className="px-3 py-2">Reservoir</th>
                  <th className="px-3 py-2">Week</th>
                  <th className="px-3 py-2 text-right">Start (MCM)</th>
                  <th className="px-3 py-2 text-right">Inflow (MCM)</th>
                  <th className="px-3 py-2 text-right">Release (MCM)</th>
                  <th className="px-3 py-2 text-right">End (MCM)</th>
                  <th className="px-3 py-2 text-right">Dead Floor</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#8FD6E8]/10 font-mono-tech text-[11px] text-[#D3E6F2]">
                {(constraints?.reservoir_trajectories ?? []).map((rt, idx) => (
                  <tr key={idx}>
                    <td className="px-3 py-1.5 text-[#ECF6FA]">{rt.reservoir_code}</td>
                    <td className="px-3 py-1.5">W{String(rt.period_index).padStart(2, "0")}</td>
                    <td className="px-3 py-1.5 text-right">{(rt.start_storage_m3 / 1e6).toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right text-[#7BD389]">+{(rt.inflow_m3 / 1e6).toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right text-[#FFB454]">-{(rt.release_m3 / 1e6).toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right text-[#2DE2E6]">{(rt.end_storage_m3 / 1e6).toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right text-[#9BB4C7]">{(rt.dead_storage_m3 / 1e6).toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </GlassPanel>
      </div>

      <GlassPanel className="p-5">
        <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#FFB454]">
          BINDING CONSTRAINTS & LP DUAL SHADOW PRICES (MARGINAL OBJECTIVE VALUE / +1 MCM)
        </p>
        <div className="mt-3 max-h-72 overflow-auto rounded-md border border-[#8FD6E8]/15">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[10px] uppercase text-[#8FD6E8]">
              <tr>
                <th className="px-3 py-2">Constraint</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Week</th>
                <th className="px-3 py-2 text-right">Limit (m³)</th>
                <th className="px-3 py-2 text-right">Slack (m³)</th>
                <th className="px-3 py-2 text-right">Shadow Value</th>
                <th className="px-3 py-2">Plain Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#8FD6E8]/10 text-[#D3E6F2]">
              {(constraints?.binding_and_shadow ?? []).slice(0, 40).map((s, idx) => (
                <tr key={idx} className="hover:bg-[#0B253C]/50">
                  <td className="px-3 py-1.5 font-mono-tech text-[#ECF6FA]">{s.entity_code}</td>
                  <td className="px-3 py-1.5 font-mono-tech text-[11px]">{s.constraint_type}</td>
                  <td className="px-3 py-1.5 font-mono-tech">W{s.period_index}</td>
                  <td className="px-3 py-1.5 text-right font-mono-tech">{Math.round(s.limit_value_m3).toLocaleString()}</td>
                  <td className="px-3 py-1.5 text-right font-mono-tech">{Math.round(s.slack_m3).toLocaleString()}</td>
                  <td className="px-3 py-1.5 text-right font-mono-tech text-[#2DE2E6]">
                    {s.shadow_price.toFixed(4)}
                  </td>
                  <td className="px-3 py-1.5 text-[11px] text-[#A5BED0]">{s.explanation_text}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassPanel>
    </div>
  );
}
