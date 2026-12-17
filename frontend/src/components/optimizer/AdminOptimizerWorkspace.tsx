"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  GitCompare,
  Play,
  Scale,
  ShieldCheck,
  Sliders,
  Waves,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { PortalNavBar } from "@/components/portal/PortalNavBar";
import { AllocationSankeyFlow } from "@/components/optimizer/AllocationSankeyFlow";
import { FairnessAndScenarioPanel } from "@/components/optimizer/FairnessAndScenarioPanel";
import { QuantumLabPanel } from "@/components/optimizer/QuantumLabPanel";
import { BenchmarkPanel } from "@/components/optimizer/BenchmarkPanel";
import { ApprovalPanel } from "@/components/optimizer/ApprovalPanel";
import {
  ApiError,
  apiClient,
  type AuthUserSummary,
  type OptimizerComparisonResponse,
  type OptimizerConstraintsResponse,
  type OptimizerFairnessResponse,
  type OptimizerFlowsResponse,
  type OptimizerResultsResponse,
  type OptimizerRunHeaderItem,
  type PreRunValidationResponse,
  type QuantumExperimentItem,
} from "@/lib/api";

type TabId = "studio" | "flow" | "fairness" | "quantum" | "benchmarks" | "approval";

function statusColor(status: string): string {
  switch (status) {
    case "approved":
      return "border-[#7BD389]/50 bg-[#7BD389]/15 text-[#7BD389]";
    case "completed_pending_approval":
    case "completed":
      return "border-[#2DE2E6]/50 bg-[#2DE2E6]/12 text-[#2DE2E6]";
    case "running":
    case "queued":
      return "border-[#FFB454]/50 bg-[#FFB454]/12 text-[#FFB454]";
    case "rejected":
    case "failed":
    case "cancelled":
      return "border-rose-400/50 bg-rose-500/12 text-rose-300";
    default:
      return "border-[#8FD6E8]/25 bg-[#071A2C] text-[#9BB4C7]";
  }
}

export function AdminOptimizerWorkspace() {
  const t = useTranslations("optimizerUi");
  const router = useRouter();

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [tab, setTab] = React.useState<TabId>("studio");
  const [districtLgd, setDistrictLgd] = React.useState<number>(510);
  const [season, setSeason] = React.useState<"kharif" | "rabi" | "zaid">("kharif");
  const [horizonWeeks, setHorizonWeeks] = React.useState(4);
  const [solverMode, setSolverMode] = React.useState<"milp_highs" | "lp_highs" | "qaoa_sim">("milp_highs");
  const [uncertaintyMode, setUncertaintyMode] = React.useState<"single" | "robust">("single");
  const [scenario, setScenario] = React.useState<"dry" | "normal" | "wet">("normal");
  const [fairnessMetric, setFairnessMetric] = React.useState<
    "max_min" | "head_tail_gap" | "gini" | "proportional_fair"
  >("max_min");
  const [objectiveMode, setObjectiveMode] = React.useState<"weighted" | "lexicographic">("weighted");
  const [wDeficit, setWDeficit] = React.useState(1.0);
  const [wFairness, setWFairness] = React.useState(0.35);
  const [wLoss, setWLoss] = React.useState(0.08);
  const [wStorage, setWStorage] = React.useState(0.05);
  const [carryOver, setCarryOver] = React.useState(0.15);
  const [enableRotation, setEnableRotation] = React.useState(false);
  const [hardDrinking, setHardDrinking] = React.useState(false);
  const [seed, setSeed] = React.useState(42);
  const [title, setTitle] = React.useState("Krishna Canal Equity Plan");

  const [precheck, setPrecheck] = React.useState<PreRunValidationResponse | null>(null);
  const [runs, setRuns] = React.useState<OptimizerRunHeaderItem[]>([]);
  const [activeRunId, setActiveRunId] = React.useState<string | null>(null);
  const [compareIds, setCompareIds] = React.useState<string[]>([]);
  const [comparison, setComparison] = React.useState<OptimizerComparisonResponse | null>(null);

  const [results, setResults] = React.useState<OptimizerResultsResponse | null>(null);
  const [flows, setFlows] = React.useState<OptimizerFlowsResponse | null>(null);
  const [flowPeriod, setFlowPeriod] = React.useState(1);
  const [fairness, setFairness] = React.useState<OptimizerFairnessResponse | null>(null);
  const [constraints, setConstraints] = React.useState<OptimizerConstraintsResponse | null>(null);
  const [experiments, setExperiments] = React.useState<QuantumExperimentItem[]>([]);
  const [benchmarkRows, setBenchmarkRows] = React.useState<Array<Record<string, unknown>>>([]);

  const [busy, setBusy] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const activeRun = React.useMemo(
    () => runs.find((r) => r.id === activeRunId) ?? runs[0] ?? null,
    [runs, activeRunId]
  );

  const loadWorkspace = React.useCallback(async () => {
    setError(null);
    try {
      const me = await apiClient.getMe();
      if (me.role === "farmer") {
        router.replace("/farmer");
        return;
      }
      setUser(me);
      const targetDist = me.district_scopes?.[0] ?? 510;
      setDistrictLgd(targetDist);

      const [preRes, runsRes, expRes, benchRes] = await Promise.all([
        apiClient.precheckOptimizer(targetDist, season, 2025).catch(() => null),
        apiClient.listOptimizerRuns(targetDist),
        apiClient.listQuantumExperiments().catch(() => []),
        apiClient.listBenchmarks().catch(() => ({ rows: [] })),
      ]);
      setPrecheck(preRes);
      setRuns(runsRes);
      setExperiments(expRes);
      setBenchmarkRows(benchRes.rows ?? []);
      if (runsRes.length > 0 && !activeRunId) {
        setActiveRunId(runsRes[0].id);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        router.replace("/login?next=/admin/optimizer");
        return;
      }
      setError(e instanceof Error ? e.message : "Failed to load optimizer workspace.");
    } finally {
      setLoading(false);
    }
  }, [router, season, activeRunId]);

  React.useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const loadRunDetails = React.useCallback(
    async (runId: string, week: number) => {
      try {
        const [rRes, fRes, eqRes, cRes] = await Promise.all([
          apiClient.getOptimizerResults(runId),
          apiClient.getOptimizerFlows(runId, week),
          apiClient.getOptimizerFairness(runId),
          apiClient.getOptimizerConstraints(runId),
        ]);
        setResults(rRes);
        setFlows(fRes);
        setFairness(eqRes);
        setConstraints(cRes);
      } catch {
        // Pending or queued run without persisted output yet
      }
    },
    []
  );

  React.useEffect(() => {
    if (
      activeRun &&
      ["completed", "completed_pending_approval", "approved", "rejected", "superseded"].includes(
        activeRun.status
      )
    ) {
      void loadRunDetails(activeRun.id, flowPeriod);
    }
  }, [activeRun, flowPeriod, loadRunDetails]);

  // Poll live status while any visible run is queued/running
  React.useEffect(() => {
    const hasInflight = runs.some((r) => r.status === "queued" || r.status === "running");
    if (!hasInflight) return;
    const timer = setInterval(() => {
      void apiClient.listOptimizerRuns(districtLgd).then(setRuns).catch(() => undefined);
    }, 1800);
    return () => clearInterval(timer);
  }, [runs, districtLgd]);

  async function handleLaunchRun(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await apiClient.createOptimizerRun({
        title: title.trim() || "Krishna Allocation Optimization",
        scope_district_lgd: districtLgd,
        season,
        year: 2025,
        horizon_weeks: horizonWeeks,
        solver_mode: solverMode,
        uncertainty_mode: uncertaintyMode,
        scenario,
        fairness_metric: fairnessMetric,
        objective_mode: objectiveMode,
        weights: {
          deficit: wDeficit,
          fairness: wFairness,
          loss: wLoss,
          storage: wStorage,
          transfer: 0.04,
        },
        carry_over_fraction: carryOver,
        enable_warabandi_rotation: enableRotation,
        enable_transfer_binary: false,
        enforce_hard_drinking: hardDrinking,
        random_seed: seed,
        reduced_instance:
          solverMode === "qaoa_sim"
            ? {
                n_villages: 4,
                n_levels: 2,
                n_periods: 1,
                p_depth: 2,
                optimizer_name: "COBYLA",
                max_iter: 30,
                n_restarts: 1,
                mode: "statevector",
                shots: 256,
                noise_enabled: false,
              }
            : null,
      });
      setActiveRunId(created.id);
      const updated = await apiClient.listOptimizerRuns(districtLgd);
      setRuns(updated);
      const exps = await apiClient.listQuantumExperiments().catch(() => []);
      setExperiments(exps);
    } catch (e2) {
      setError(e2 instanceof ApiError ? e2.message : "Failed to launch optimization run.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelRun(runId: string) {
    try {
      await apiClient.cancelOptimizerRun(runId);
      setRuns(await apiClient.listOptimizerRuns(districtLgd));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to cancel run.");
    }
  }

  async function handleCompareSelected() {
    if (compareIds.length < 2) return;
    try {
      setComparison(await apiClient.compareOptimizerRuns(compareIds));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to compare selected runs.");
    }
  }

  const tabs: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: "studio", label: t("tabs.studio"), icon: <Sliders className="h-3.5 w-3.5" /> },
    { id: "flow", label: t("tabs.flow"), icon: <Waves className="h-3.5 w-3.5" /> },
    { id: "fairness", label: t("tabs.fairness"), icon: <Scale className="h-3.5 w-3.5" /> },
    { id: "quantum", label: t("tabs.quantum"), icon: <Cpu className="h-3.5 w-3.5" /> },
    { id: "benchmarks", label: t("tabs.benchmarks"), icon: <BarChart3 className="h-3.5 w-3.5" /> },
    { id: "approval", label: t("tabs.approval"), icon: <ShieldCheck className="h-3.5 w-3.5" /> },
  ];

  const isDemo = Boolean(activeRun?.is_demo ?? true);

  return (
    <div className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <div className="noise-overlay pointer-events-none fixed inset-0" />
      <PortalNavBar user={user} portalKind="admin" />

      <main className="relative z-10 mx-auto max-w-[92rem] space-y-6 px-5 py-8 sm:px-8 lg:px-10">
        {/* Persistent Advisory / Human-Control Banner */}
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#2DE2E6]/40 bg-[#071A2C]/90 px-4 py-2.5 text-xs text-[#D3E6F2]"
        >
          <span className="flex items-center gap-2 font-medium text-[#ECF6FA]">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[#2DE2E6]" aria-hidden="true" />
            {t("recommendationNotice")}
          </span>
          {isDemo ? (
            <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/12 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#FFB454]">
              {t("demoBanner")}
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#8FD6E8]/15 pb-5">
          <div>
            <p className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#2DE2E6]">
              {t("eyebrow")}
            </p>
            <h1 className="mt-1.5 font-display text-3xl text-[#ECF6FA] sm:text-4xl">
              {t("title")}
            </h1>
            <p className="mt-1.5 max-w-3xl text-sm text-[#9BB4C7]">{t("subtitle")}</p>
          </div>
          {precheck ? (
            <div
              className={`rounded-md border px-3 py-2 font-mono-tech text-[11px] ${
                precheck.can_run
                  ? "border-[#7BD389]/40 bg-[#7BD389]/10 text-[#9FE4AA]"
                  : "border-[#FFB454]/50 bg-[#FFB454]/10 text-[#FFD18C]"
              }`}
            >
              Pre-check: {precheck.can_run ? "READY" : "BLOCKED"} · {precheck.villages_with_demand} villages ·{" "}
              {precheck.active_edges} edges · {precheck.constraints_loaded} legal rules
            </div>
          ) : null}
        </div>

        {/* Workspace Tab Navigation */}
        <div className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-3">
          {tabs.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3.5 py-2 text-xs font-medium transition ${
                tab === item.id
                  ? "border-[#2DE2E6] bg-[#2DE2E6]/15 text-[#2DE2E6]"
                  : "border-[#8FD6E8]/15 bg-[#071A2C]/60 text-[#A5BED0] hover:border-[#2DE2E6]/40 hover:text-[#ECF6FA]"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </div>

        {error ? (
          <div role="alert" className="flex items-center gap-2 rounded-md border border-[#FFB454]/60 bg-[#FFB454]/15 px-4 py-2.5 text-xs text-[#FFD18C]">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        ) : null}

        {loading ? (
          <GlassPanel className="p-8 text-sm text-[#9BB4C7]">Loading optimizer workspace...</GlassPanel>
        ) : null}

        {!loading && tab === "studio" ? (
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Left column: Problem Builder */}
            <GlassPanel className="p-5 lg:col-span-4 space-y-4">
              <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
                1. PROBLEM & OBJECTIVE CONFIGURATOR
              </p>
              <form onSubmit={handleLaunchRun} className="space-y-3 text-xs">
                <label className="block space-y-1">
                  <span className="text-[#9BB4C7]">Run Title</span>
                  <input
                    type="text"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    required
                    minLength={3}
                    className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 text-[#ECF6FA]"
                  />
                </label>

                <div className="grid grid-cols-2 gap-2.5">
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Season</span>
                    <select
                      value={season}
                      onChange={(e) => setSeason(e.target.value as "kharif" | "rabi" | "zaid")}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
                    >
                      <option value="kharif">Kharif</option>
                      <option value="rabi">Rabi</option>
                      <option value="zaid">Zaid</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Horizon Weeks</span>
                    <input
                      type="number"
                      min={1}
                      max={12}
                      value={horizonWeeks}
                      onChange={(e) => setHorizonWeeks(Number(e.target.value))}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Primary Engine</span>
                    <select
                      value={solverMode}
                      onChange={(e) =>
                        setSolverMode(e.target.value as "milp_highs" | "lp_highs" | "qaoa_sim")
                      }
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
                    >
                      <option value="milp_highs">MILP (HiGHS Core)</option>
                      <option value="lp_highs">LP Relaxation (HiGHS)</option>
                      <option value="qaoa_sim">MILP + Reduced QAOA Sim</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Fairness Metric</span>
                    <select
                      value={fairnessMetric}
                      onChange={(e) =>
                        setFairnessMetric(
                          e.target.value as "max_min" | "head_tail_gap" | "gini" | "proportional_fair"
                        )
                      }
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
                    >
                      <option value="max_min">Max–Min Satisfaction</option>
                      <option value="head_tail_gap">Head–Tail Gap</option>
                      <option value="gini">Linear Gini Parity</option>
                      <option value="proportional_fair">Proportional Fair</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Uncertainty</span>
                    <select
                      value={uncertaintyMode}
                      onChange={(e) => setUncertaintyMode(e.target.value as "single" | "robust")}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
                    >
                      <option value="single">Single Scenario</option>
                      <option value="robust">Minimax Robust (Dry/Norm/Wet)</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Scenario</span>
                    <select
                      value={scenario}
                      disabled={uncertaintyMode === "robust"}
                      onChange={(e) => setScenario(e.target.value as "dry" | "normal" | "wet")}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA] disabled:opacity-50"
                    >
                      <option value="dry">Dry</option>
                      <option value="normal">Normal</option>
                      <option value="wet">Wet</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Objective Mode</span>
                    <select
                      value={objectiveMode}
                      onChange={(e) => setObjectiveMode(e.target.value as "weighted" | "lexicographic")}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-1.5 font-mono-tech text-[#ECF6FA]"
                    >
                      <option value="weighted">Weighted Multi-Obj</option>
                      <option value="lexicographic">Lexicographic Stages</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#9BB4C7]">Seed</span>
                    <input
                      type="number"
                      value={seed}
                      onChange={(e) => setSeed(Number(e.target.value))}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 py-1.5 font-mono-tech text-[#ECF6FA]"
                    />
                  </label>
                </div>

                <div className="space-y-2 rounded border border-[#8FD6E8]/15 bg-[#04121F]/60 p-3">
                  <div className="flex justify-between">
                    <span>Deficit weight: {wDeficit.toFixed(2)}</span>
                    <input
                      type="range"
                      min={0.1}
                      max={3}
                      step={0.05}
                      value={wDeficit}
                      onChange={(e) => setWDeficit(Number(e.target.value))}
                    />
                  </div>
                  <div className="flex justify-between">
                    <span>Fairness weight: {wFairness.toFixed(2)}</span>
                    <input
                      type="range"
                      min={0}
                      max={2}
                      step={0.05}
                      value={wFairness}
                      onChange={(e) => setWFairness(Number(e.target.value))}
                    />
                  </div>
                  <div className="flex justify-between">
                    <span>Conveyance loss: {wLoss.toFixed(2)}</span>
                    <input
                      type="range"
                      min={0}
                      max={0.5}
                      step={0.01}
                      value={wLoss}
                      onChange={(e) => setWLoss(Number(e.target.value))}
                    />
                  </div>
                  <div className="flex justify-between">
                    <span>Storage incentive: {wStorage.toFixed(2)}</span>
                    <input
                      type="range"
                      min={0}
                      max={0.5}
                      step={0.01}
                      value={wStorage}
                      onChange={(e) => setWStorage(Number(e.target.value))}
                    />
                  </div>
                  <div className="flex justify-between">
                    <span>Carry-over min: {(carryOver * 100).toFixed(0)}%</span>
                    <input
                      type="range"
                      min={0}
                      max={0.5}
                      step={0.05}
                      value={carryOver}
                      onChange={(e) => setCarryOver(Number(e.target.value))}
                    />
                  </div>
                </div>

                <div className="space-y-1.5 text-xs text-[#D3E6F2]">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={enableRotation}
                      onChange={(e) => setEnableRotation(e.target.checked)}
                    />
                    <span>Enable discrete Warabandi canal rotation binaries</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={hardDrinking}
                      onChange={(e) => setHardDrinking(e.target.checked)}
                    />
                    <span>Enforce hard zero-deficit drinking water gate</span>
                  </label>
                </div>

                <Button
                  type="submit"
                  className="w-full"
                  disabled={busy || Boolean(precheck && !precheck.can_run)}
                >
                  <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {busy ? "Solving..." : t("launchBtn")}
                </Button>
              </form>
            </GlassPanel>

            {/* Center column: Run Queue & Side-by-Side Comparison */}
            <GlassPanel className="p-5 lg:col-span-4 space-y-4">
              <div className="flex items-center justify-between">
                <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#7BD389]">
                  2. RUN HISTORY & COMPARISON
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={compareIds.length < 2}
                  onClick={handleCompareSelected}
                >
                  <GitCompare className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {t("compareBtn")} ({compareIds.length})
                </Button>
              </div>

              <div className="max-h-[26rem] space-y-2 overflow-auto pr-1">
                {runs.map((r) => {
                  const selected = activeRun?.id === r.id;
                  const checked = compareIds.includes(r.id);
                  return (
                    <div
                      key={r.id}
                      className={`rounded-md border p-3 text-xs transition ${
                        selected
                          ? "border-[#2DE2E6] bg-[#2DE2E6]/10"
                          : "border-[#8FD6E8]/15 bg-[#04121F]/70 hover:border-[#2DE2E6]/40"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setActiveRunId(r.id)}
                          className="text-left flex-1"
                        >
                          <p className="font-medium text-[#ECF6FA]">{r.title}</p>
                          <p className="mt-0.5 font-mono-tech text-[10px] text-[#8FD6E8]">
                            {r.run_code} · {r.solver_mode} · {r.fairness_metric}
                          </p>
                        </button>
                        <input
                          type="checkbox"
                          checked={checked}
                          aria-label={`Select ${r.run_code} for comparison`}
                          onChange={(ev) => {
                            setCompareIds((prev) =>
                              ev.target.checked
                                ? [...prev.slice(-3), r.id]
                                : prev.filter((id) => id !== r.id)
                            );
                          }}
                        />
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <span
                          className={`rounded border px-2 py-0.5 font-mono-tech text-[10px] uppercase ${statusColor(
                            r.status
                          )}`}
                        >
                          {r.status}
                        </span>
                        <span className="font-mono-tech text-[11px] text-[#9BB4C7]">
                          {r.execution_time_ms ? `${r.execution_time_ms.toFixed(0)} ms` : `${r.progress_pct}%`}
                        </span>
                        {(r.status === "queued" || r.status === "running") ? (
                          <button
                            type="button"
                            onClick={() => handleCancelRun(r.id)}
                            className="font-mono-tech text-[10px] text-rose-300 hover:underline"
                          >
                            {t("cancelBtn")}
                          </button>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>

              {comparison ? (
                <div className="rounded-md border border-[#2DE2E6]/35 bg-[#04121F]/80 p-3 text-xs space-y-2">
                  <p className="font-mono-tech text-[11px] uppercase text-[#2DE2E6]">
                    SIDE-BY-SIDE DELTA VS {comparison.runs[0]?.run_code}
                  </p>
                  {comparison.deltas.map((d, idx) => (
                    <div key={idx} className="border-t border-[#8FD6E8]/10 pt-1.5 font-mono-tech text-[11px]">
                      <p className="text-[#ECF6FA]">{String(d.run_code)} ({String(d.fairness_metric)})</p>
                      <p className="text-[#9BB4C7]">
                        ΔObj: {Number(d.objective_delta).toFixed(3)} · ΔGini:{" "}
                        {Number(d.gini_delta).toFixed(4)} · ΔMinSat:{" "}
                        {Number(d.min_satisfaction_delta_pct).toFixed(1)}%
                      </p>
                    </div>
                  ))}
                </div>
              ) : null}
            </GlassPanel>

            {/* Right column: Selected Run Summary */}
            <GlassPanel className="p-5 lg:col-span-4 space-y-4">
              <p className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.16em] text-[#FFB454]">
                <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                <span>3. SELECTED RECOMMENDATION SUMMARY</span>
              </p>

              {activeRun ? (
                <div className="space-y-3 text-xs">
                  <div className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3 space-y-1.5">
                    <p className="text-sm font-medium text-[#ECF6FA]">{activeRun.title}</p>
                    <p className="font-mono-tech text-[11px] text-[#8FD6E8]">
                      Hash: {activeRun.input_snapshot_hash?.slice(0, 16) ?? "—"} · Seed {activeRun.random_seed}
                    </p>
                    <p className="font-mono-tech text-[11px] text-[#9BB4C7]">
                      Solver: {activeRun.solver_version ?? activeRun.solver_mode}
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Objective</p>
                      <p className="mt-0.5 font-display text-xl text-[#2DE2E6]">
                        {activeRun.objective_value !== null && activeRun.objective_value !== undefined
                          ? activeRun.objective_value.toFixed(4)
                          : "—"}
                      </p>
                    </div>
                    <div className="rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5">
                      <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Gini Parity</p>
                      <p className="mt-0.5 font-display text-xl text-[#7BD389]">
                        {activeRun.fairness_gini !== null && activeRun.fairness_gini !== undefined
                          ? activeRun.fairness_gini.toFixed(4)
                          : "—"}
                      </p>
                    </div>
                  </div>

                  {Array.isArray((activeRun.metrics as Record<string, unknown>)?.explanations) ? (
                    <div className="space-y-1.5 rounded border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                      <p className="font-mono-tech text-[10px] uppercase text-[#8FD6E8]">
                        Key Rule-Based Explanations
                      </p>
                      <ul className="space-y-1 text-[11px] text-[#D3E6F2]">
                        {((activeRun.metrics as Record<string, unknown>).explanations as string[])
                          .slice(0, 4)
                          .map((line, i) => (
                            <li key={i}>• {line}</li>
                          ))}
                      </ul>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button type="button" size="sm" variant="outline" onClick={() => setTab("flow")}>
                      Inspect Sankey
                    </Button>
                    <Button type="button" size="sm" variant="outline" onClick={() => setTab("fairness")}>
                      Fairness Audit
                    </Button>
                    <Button type="button" size="sm" onClick={() => setTab("approval")}>
                      Review & Approve
                    </Button>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-[#9BB4C7]">No runs yet. Configure parameters and click Run Optimization.</p>
              )}
            </GlassPanel>
          </div>
        ) : null}

        {!loading && tab === "flow" ? (
          <AllocationSankeyFlow
            flows={flows}
            horizonWeeks={activeRun?.horizon_weeks ?? 4}
            periodIndex={flowPeriod}
            onChangePeriod={setFlowPeriod}
          />
        ) : null}

        {!loading && tab === "fairness" ? (
          <FairnessAndScenarioPanel results={results} fairness={fairness} />
        ) : null}

        {!loading && tab === "quantum" ? (
          <QuantumLabPanel
            districtLgd={districtLgd}
            experiments={experiments}
            disclaimerText={t("quantumDisclaimer")}
            onExperimentCreated={async () => {
              setExperiments(await apiClient.listQuantumExperiments());
            }}
          />
        ) : null}

        {!loading && tab === "benchmarks" ? (
          <BenchmarkPanel
            initialRows={benchmarkRows}
            onSuiteCompleted={async () => {
              const res = await apiClient.listBenchmarks();
              setBenchmarkRows(res.rows ?? []);
            }}
          />
        ) : null}

        {!loading && tab === "approval" ? (
          <ApprovalPanel
            user={user}
            activeRun={activeRun}
            constraints={constraints}
            approveBtnLabel={t("approveBtn")}
            rejectBtnLabel={t("rejectBtn")}
            onDecisionDone={async () => {
              setRuns(await apiClient.listOptimizerRuns(districtLgd));
            }}
          />
        ) : null}
      </main>
    </div>
  );
}
