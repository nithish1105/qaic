"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { CheckCircle2, Play, ShieldCheck, UserCheck, XCircle } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import { Button } from "@/components/ui/button";
import { PortalNavBar } from "@/components/portal/PortalNavBar";
import {
  ApiError,
  apiClient,
  type AllocationRunItem,
  type AuditLogListResponse,
  type AuthUserSummary,
  type WaterRequestItem,
} from "@/lib/api";

export function AdminPortalView() {
  const t = useTranslations("portal");
  const router = useRouter();

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [runs, setRuns] = React.useState<AllocationRunItem[]>([]);
  const [requests, setRequests] = React.useState<WaterRequestItem[]>([]);
  const [farmers, setFarmers] = React.useState<AuthUserSummary[]>([]);
  const [auditLogs, setAuditLogs] = React.useState<AuditLogListResponse["items"]>([]);
  const [justifications, setJustifications] = React.useState<Record<string, string>>({});
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  const loadDashboard = React.useCallback(async () => {
    setError(null);
    try {
      const me = await apiClient.getMe();
      if (me.role === "farmer") {
        router.replace("/farmer");
        return;
      }
      setUser(me);

      const allocRes = await apiClient.listAllocationRuns().catch(() => ({ items: [], total: 0 }));
      setRuns(allocRes.items);

      if (me.role === "super_admin" || me.role === "water_admin") {
        const reqRes = await apiClient.listRequests().catch(() => ({ items: [], total: 0 }));
        setRequests(reqRes.items);
        const usersRes = await apiClient.listUsers({ role: "farmer" }).catch(() => ({ users: [], total: 0 }));
        setFarmers(usersRes.users);
      }

      if (me.role === "super_admin" || me.role === "auditor") {
        const auditRes = await apiClient.listAuditLogs(25).catch(() => ({ items: [], total: 0 }));
        setAuditLogs(auditRes.items);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login?next=/admin");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load portal data.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  React.useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  async function handleRunScenario() {
    if (!user) return;
    try {
      await apiClient.createAllocationRun({
        title: `Interactive QAOA Scenario (${new Date().toISOString().slice(0, 10)})`,
        scope_district_lgd: user.district_scopes?.[0] ?? null,
        season: "kharif",
        solver_mode: "qaoa_sim",
      });
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch scenario.");
    }
  }

  async function handleApproval(runId: string, decision: "approved" | "rejected") {
    const justification = justifications[runId]?.trim();
    if (!justification || justification.length < 5) {
      setError("Please enter at least 5 characters of hydrology justification.");
      return;
    }
    try {
      await apiClient.approveAllocationRun(runId, { decision, justification });
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  }

  async function handleVerifyFarmer(farmerId: string, decision: "verified" | "rejected") {
    try {
      await apiClient.verifyFarmer(farmerId, decision, `Portal verification: ${decision}`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Farmer verification failed.");
    }
  }

  async function handleReviewRequest(reqId: string, decision: "approved" | "rejected") {
    try {
      await apiClient.reviewRequest(reqId, decision, `Official ${decision} in portal.`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request review failed.");
    }
  }

  const canApprove = user?.role === "water_admin";
  const canRunScenario =
    user?.role === "water_admin" || user?.role === "analyst" || user?.role === "super_admin";

  return (
    <div className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <div className="noise-overlay pointer-events-none fixed inset-0" />
      <PortalNavBar user={user} portalKind="admin" />

      <main className="relative z-10 mx-auto max-w-[84rem] space-y-8 px-5 py-10 sm:px-8 lg:px-12">
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#8FD6E8]/15 pb-6">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="rounded-full border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-3 py-0.5 font-mono-tech text-[11px] uppercase tracking-wider text-[#2DE2E6]">
                {user?.role ?? "..."}
              </span>
              <span className="rounded-full border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-0.5 font-mono-tech text-[11px] text-[#A5BED0]">
                {user?.district_scopes?.length
                  ? `${t("scopeDistricts")}: ${user.district_scopes.join(", ")}`
                  : t("scopeAll")}
              </span>
            </div>
            <h1 className="mt-3 font-display text-3xl text-[#ECF6FA] sm:text-4xl">
              {t("adminTitle")}
            </h1>
            <p className="mt-2 max-w-2xl text-sm text-[#A5BED0]">{t("adminSubtitle")}</p>
          </div>
          {canRunScenario ? (
            <Button type="button" variant="aqua" size="md" onClick={handleRunScenario}>
              <Play className="h-4 w-4" aria-hidden="true" />
              <span>Run Allocation Scenario</span>
            </Button>
          ) : null}
        </div>

        <p className="rounded-md border border-[#FFB454]/35 bg-[#FFB454]/10 px-4 py-2.5 text-xs text-[#FFD18C]">
          <ShieldCheck className="mr-2 inline h-4 w-4 align-text-bottom" aria-hidden="true" />
          {t("humanLoopNote")}
        </p>

        {error ? (
          <div role="alert" className="rounded-md border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
            {error}
          </div>
        ) : null}

        {loading ? (
          <GlassPanel className="p-8 text-sm text-[#9BB4C7]">Loading RBAC-scoped operational state...</GlassPanel>
        ) : (
          <div className="space-y-8">
            <GlassPanel className="p-6">
              <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
                {t("allocationsHeading")}
              </h2>
              <div className="mt-4 space-y-4">
                {runs.length === 0 ? (
                  <p className="text-sm text-[#9BB4C7]">No allocation runs in scope yet.</p>
                ) : (
                  runs.map((run) => (
                    <div key={run.id} className="rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/65 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-mono-tech text-xs text-[#2DE2E6]">{run.run_code}</span>
                          <h3 className="text-base font-medium text-[#ECF6FA]">{run.title}</h3>
                        </div>
                        <div className="flex items-center gap-2">
                          {run.is_demo ? (
                            <span className="rounded border border-[#FFB454]/40 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                              {t("demoBadge")}
                            </span>
                          ) : null}
                          <span className="rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1 font-mono-tech text-[11px] uppercase text-[#ECF6FA]">
                            {run.status}
                          </span>
                        </div>
                      </div>
                      {canApprove && run.status === "completed_pending_approval" ? (
                        <div className="mt-4 flex flex-col gap-2.5 sm:flex-row">
                          <input
                            type="text"
                            value={justifications[run.id] || ""}
                            onChange={(e) =>
                              setJustifications((prev) => ({ ...prev, [run.id]: e.target.value }))
                            }
                            placeholder={t("justificationPlaceholder")}
                            className="flex-1 rounded-md border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA] outline-none focus:border-[#2DE2E6]"
                          />
                          <Button type="button" variant="aqua" size="sm" onClick={() => handleApproval(run.id, "approved")}>
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{t("approveBtn")}</span>
                          </Button>
                          <Button type="button" variant="outline" size="sm" onClick={() => handleApproval(run.id, "rejected")}>
                            <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{t("rejectBtn")}</span>
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  ))
                )}
              </div>
            </GlassPanel>

            {(user?.role === "super_admin" || user?.role === "water_admin") && (
              <div className="grid gap-6 lg:grid-cols-2">
                <GlassPanel className="p-6">
                  <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#7BD389]">
                    {t("farmersHeading")}
                  </h2>
                  <div className="mt-4 space-y-3">
                    {farmers.length === 0 ? (
                      <p className="text-sm text-[#9BB4C7]">No farmers found within district scope.</p>
                    ) : (
                      farmers.map((f) => (
                        <div key={f.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3">
                          <div>
                            <p className="text-sm font-medium text-[#ECF6FA]">{f.full_name}</p>
                            <p className="font-mono-tech text-[11px] text-[#9BB4C7]">
                              {f.mobile_masked} • LGD {f.village_lgd_code} • {f.verification_status}
                            </p>
                          </div>
                          {f.verification_status === "pending" ? (
                            <div className="flex gap-2">
                              <Button type="button" size="sm" variant="aqua" onClick={() => handleVerifyFarmer(f.id, "verified")}>
                                <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{t("verifyFarmerBtn")}</span>
                              </Button>
                            </div>
                          ) : null}
                        </div>
                      ))
                    )}
                  </div>
                </GlassPanel>

                <GlassPanel className="p-6">
                  <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFB454]">
                    {t("requestsHeading")}
                  </h2>
                  <div className="mt-4 space-y-3">
                    {requests.length === 0 ? (
                      <p className="text-sm text-[#9BB4C7]">No requests submitted in scope.</p>
                    ) : (
                      requests.map((r) => (
                        <div key={r.id} className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-mono-tech text-[#2DE2E6]">{r.reference_code}</span>
                            <span className="uppercase text-[#A5BED0]">{r.status}</span>
                          </div>
                          <p className="mt-1 text-sm text-[#ECF6FA]">{r.description}</p>
                          {canApprove && r.status === "submitted" ? (
                            <div className="mt-2.5 flex gap-2">
                              <Button type="button" size="sm" variant="aqua" onClick={() => handleReviewRequest(r.id, "approved")}>
                                {t("approveBtn")}
                              </Button>
                              <Button type="button" size="sm" variant="outline" onClick={() => handleReviewRequest(r.id, "rejected")}>
                                {t("rejectBtn")}
                              </Button>
                            </div>
                          ) : null}
                        </div>
                      ))
                    )}
                  </div>
                </GlassPanel>
              </div>
            )}

            {(user?.role === "super_admin" || user?.role === "auditor") && (
              <GlassPanel className="p-6">
                <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
                  {t("auditHeading")}
                </h2>
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#8FD6E8]/15 font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                      <tr>
                        <th className="py-2 pr-3">ID</th>
                        <th className="py-2 pr-3">Action</th>
                        <th className="py-2 pr-3">Role</th>
                        <th className="py-2 pr-3">Outcome</th>
                        <th className="py-2">Hash</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#8FD6E8]/10">
                      {auditLogs.map((log) => (
                        <tr key={log.id}>
                          <td className="py-2 pr-3 font-mono-tech">{log.id}</td>
                          <td className="py-2 pr-3 text-[#ECF6FA]">{log.action}</td>
                          <td className="py-2 pr-3 text-[#A5BED0]">{log.actor_role ?? "-"}</td>
                          <td className="py-2 pr-3">{log.outcome}</td>
                          <td className="py-2 font-mono-tech text-[#7696AF]">
                            {log.entry_hash.slice(0, 14)}...
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassPanel>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
