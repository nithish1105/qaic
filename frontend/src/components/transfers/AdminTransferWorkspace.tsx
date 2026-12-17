"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  PlusCircle,
  RefreshCw,
  Scale,
  ShieldAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAdminPortal } from "@/components/admin/AdminPortalContext";
import {
  AdminEmptyState,
  AdminErrorState,
  AdminLoadingSkeleton,
  AdminPermissionDenied,
  ProvenanceBadge,
} from "@/components/admin/AdminUiPrimitives";
import { apiClient, type TransferScenarioSetItem } from "@/lib/api";
import { TransferSplitBasinHero } from "./TransferSplitBasinHero";
import { TransferComparisonBoard } from "./TransferComparisonBoard";
import {
  TransferParetoAndSensitivityD3,
  TransferWeeklyAndTrajectoriesD3,
} from "./TransferD3Charts";
import { TransferComplianceAndBriefPanel } from "./TransferComplianceAndBriefPanel";
import { TransferScenarioBuilder } from "./TransferScenarioBuilder";

export function AdminTransferWorkspace() {
  const { user, scopeDistrictLgd, authChecked } = useAdminPortal();
  const t = useTranslations("transferModule");
  const queryClient = useQueryClient();

  const [selectedSetId, setSelectedSetId] = React.useState<string>("");
  const [selectedScenarioId, setSelectedScenarioId] = React.useState<string>("");
  const [activeTab, setActiveTab] = React.useState<"overview" | "charts" | "compliance">(
    "overview"
  );
  const [builderOpen, setBuilderOpen] = React.useState(false);

  const canBuild =
    user?.role === "analyst" || user?.role === "water_admin" || user?.role === "super_admin";

  const setsQuery = useQuery<TransferScenarioSetItem[]>({
    queryKey: ["transfer-sets", scopeDistrictLgd],
    queryFn: () =>
      apiClient.listTransferScenarioSets({
        district_lgd: scopeDistrictLgd,
        limit: 20,
      }),
    enabled: authChecked && Boolean(user) && user?.role !== "farmer",
  });

  const networkQuery = useQuery({
    queryKey: ["transfer-network-graph", scopeDistrictLgd],
    queryFn: () => apiClient.getNetworkGraph({ district_lgd: scopeDistrictLgd }),
    enabled: authChecked && Boolean(user) && user?.role !== "farmer",
  });

  const sets = React.useMemo(() => setsQuery.data || [], [setsQuery.data]);

  React.useEffect(() => {
    if (sets.length > 0 && !sets.some((s) => s.id === selectedSetId)) {
      setSelectedSetId(sets[0].id);
    }
  }, [sets, selectedSetId]);

  const activeSetSummary = React.useMemo(
    () => sets.find((s) => s.id === selectedSetId) || sets[0] || null,
    [sets, selectedSetId]
  );

  // Fetch full scenario set (including trajectories) cleanly when activeSetSummary changes
  const detailQuery = useQuery<TransferScenarioSetItem>({
    queryKey: ["transfer-set", activeSetSummary?.id],
    queryFn: () => apiClient.getTransferScenarioSet(activeSetSummary!.id),
    enabled: Boolean(activeSetSummary?.id),
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      return st === "queued" || st === "running" ? 2000 : false;
    },
  });

  const activeSet = detailQuery.data || activeSetSummary;
  const scenarios = React.useMemo(() => activeSet?.scenarios || [], [activeSet]);

  React.useEffect(() => {
    if (scenarios.length === 0) {
      setSelectedScenarioId("");
      return;
    }
    if (!scenarios.some((sc) => sc.id === selectedScenarioId)) {
      const pref =
        scenarios.find((s) => s.family_type === "recommended") ||
        scenarios.find((s) => s.family_type === "no_transfer") ||
        scenarios[0];
      setSelectedScenarioId(pref.id);
    }
  }, [scenarios, selectedScenarioId]);

  const activeScenario =
    scenarios.find((s) => s.id === selectedScenarioId) || scenarios[0] || null;
  const baselineScenario =
    scenarios.find((s) => s.family_type === "no_transfer") || null;

  const rerunMutation = useMutation({
    mutationFn: (setId: string) => apiClient.runTransferScenarioSet(setId, true),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["transfer-sets"] });
      void queryClient.invalidateQueries({ queryKey: ["transfer-set", res.id] });
    },
  });

  if (authChecked && user?.role === "farmer") {
    return (
      <AdminPermissionDenied
        role={user.role}
        section="Inter-Basin Transfer Scenarios"
      />
    );
  }

  return (
    <div className="space-y-4 pb-8">
      {/* Persistent Governance Notice Banner */}
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#FFB454]/45 bg-[#FFB454]/12 px-4 py-2.5 text-xs text-[#ECF6FA]"
      >
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
          <strong className="font-semibold text-[#FFB454]">{t("persistentNotice")}</strong>
        </div>
        <div className="flex items-center gap-2">
          <ProvenanceBadge
            isDemo={activeSet?.is_demo ?? true}
            quality={activeSet?.is_demo ? "demo_synthetic" : "estimated"}
          />
        </div>
      </div>

      {/* Page Title + Controls */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-[#ECF6FA]">
            {t("title")}
          </h1>
          <p className="mt-1 max-w-3xl text-xs text-[#9BB4C7]">{t("subtitle")}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {sets.length > 0 ? (
            <div className="flex items-center gap-2">
              <label htmlFor="tr-set-select" className="sr-only">
                Scenario Set
              </label>
              <select
                id="tr-set-select"
                value={activeSet?.id || ""}
                onChange={(e) => setSelectedSetId(e.target.value)}
                className="min-w-[230px] rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
              >
                {sets.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} ({s.set_code}) [{s.status}]
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => {
              void setsQuery.refetch();
              void detailQuery.refetch();
            }}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>

          {canBuild ? (
            <Button
              type="button"
              size="sm"
              onClick={() => setBuilderOpen((v) => !v)}
            >
              <PlusCircle className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {builderOpen ? t("builder.closeBuilderBtn") : t("builder.newSetBtn")}
            </Button>
          ) : null}
        </div>
      </div>

      {/* Step Builder Drawer */}
      {builderOpen && canBuild ? (
        <TransferScenarioBuilder
          scopeDistrictLgd={scopeDistrictLgd}
          networkGraph={networkQuery.data || null}
          onCancel={() => setBuilderOpen(false)}
          onCreatedSet={(created) => {
            setBuilderOpen(false);
            queryClient.setQueryData<TransferScenarioSetItem[]>(
              ["transfer-sets", scopeDistrictLgd],
              (old) => [created, ...(old || []).filter((x) => x.id !== created.id)]
            );
            queryClient.setQueryData(["transfer-set", created.id], created);
            setSelectedSetId(created.id);
            setSelectedScenarioId("");
            void queryClient.invalidateQueries({ queryKey: ["transfer-sets"] });
            void queryClient.invalidateQueries({ queryKey: ["transfer-set", created.id] });
          }}
        />
      ) : null}

      {/* Loading & Error */}
      {setsQuery.isLoading ? (
        <AdminLoadingSkeleton rows={4} />
      ) : setsQuery.isError ? (
        <AdminErrorState
          error={(setsQuery.error as Error)?.message || "Failed to load transfer scenario sets."}
          onRetry={() => void setsQuery.refetch()}
        />
      ) : !activeSet ? (
        <AdminEmptyState
          title="No Inter-Basin Transfer Scenario Sets Found"
          description="Create a dual-basin transfer scenario set to compare Conservative, Moderate, Recommended, and custom schedules against a first-class No Transfer baseline."
          action={
            canBuild ? (
              <Button type="button" size="sm" onClick={() => setBuilderOpen(true)}>
                <PlusCircle className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                {t("builder.newSetBtn")}
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="space-y-4">
          {/* Missing-constraints / warning banner if set completed_with_warnings or draft */}
          {activeSet.status === "completed_with_warnings" ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-[#FFB454]/50 bg-[#FFB454]/12 px-4 py-2.5 text-xs text-[#ECF6FA]"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
              <div>
                <strong className="text-[#FFB454]">Constraint Warning:</strong> One or more scenarios in{" "}
                <span className="font-mono-tech">{activeSet.set_code}</span> are blocked from Feasible status due to missing legal/environmental/drinking constraints.
              </div>
            </div>
          ) : null}

          {scenarios.length === 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#8FD6E8]/25 bg-[#071A2C]/80 p-5 text-xs text-[#B7CEDA]">
              <span>
                Scenario set <strong>{activeSet.title}</strong> is currently{" "}
                <strong className="font-mono-tech text-[#2DE2E6]">{activeSet.status}</strong> (
                {activeSet.progress_pct}%).
              </span>
              {canBuild ? (
                <Button
                  type="button"
                  size="sm"
                  disabled={rerunMutation.isPending}
                  onClick={() => rerunMutation.mutate(activeSet.id)}
                >
                  {rerunMutation.isPending ? "Running..." : "Solve All 5 Scenarios Now"}
                </Button>
              ) : null}
            </div>
          ) : activeScenario ? (
            <>
              {/* Split-Screen Symmetric Dual-Basin Hero */}
              <TransferSplitBasinHero
                scenario={activeScenario}
                baseline={baselineScenario}
                networkGraph={networkQuery.data || null}
              />

              {/* Sub-Navigation Tabs for Deep Exploration */}
              <div
                role="tablist"
                aria-label="Transfer scenario inspection tabs"
                className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-2"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "overview"}
                  onClick={() => setActiveTab("overview")}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 font-mono-tech text-xs transition-colors ${
                    activeTab === "overview"
                      ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                      : "border border-[#8FD6E8]/20 bg-[#04121F] text-[#B7CEDA] hover:text-[#ECF6FA]"
                  }`}
                >
                  <ArrowLeftRight className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("tabs.overview")}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "charts"}
                  onClick={() => setActiveTab("charts")}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 font-mono-tech text-xs transition-colors ${
                    activeTab === "charts"
                      ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                      : "border border-[#8FD6E8]/20 bg-[#04121F] text-[#B7CEDA] hover:text-[#ECF6FA]"
                  }`}
                >
                  <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("tabs.charts")}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "compliance"}
                  onClick={() => setActiveTab("compliance")}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 font-mono-tech text-xs transition-colors ${
                    activeTab === "compliance"
                      ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                      : "border border-[#8FD6E8]/20 bg-[#04121F] text-[#B7CEDA] hover:text-[#ECF6FA]"
                  }`}
                >
                  <Scale className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("tabs.compliance")}</span>
                </button>
              </div>

              {activeTab === "overview" ? (
                <div className="space-y-4">
                  <TransferComparisonBoard
                    scenarios={scenarios}
                    selectedScenarioId={activeScenario.id}
                    onSelectScenario={setSelectedScenarioId}
                  />
                  <TransferComplianceAndBriefPanel
                    scenarioSet={activeSet}
                    scenario={activeScenario}
                    userRole={user?.role || "auditor"}
                  />
                </div>
              ) : null}

              {activeTab === "charts" ? (
                <div className="space-y-4">
                  <TransferWeeklyAndTrajectoriesD3 scenario={activeScenario} />
                  <TransferParetoAndSensitivityD3
                    scenarios={scenarios}
                    selectedScenario={activeScenario}
                    onSelectScenario={setSelectedScenarioId}
                  />
                </div>
              ) : null}

              {activeTab === "compliance" ? (
                <TransferComplianceAndBriefPanel
                  scenarioSet={activeSet}
                  scenario={activeScenario}
                  userRole={user?.role || "auditor"}
                />
              ) : null}
            </>
          ) : null}
        </div>
      )}
    </div>
  );
}
