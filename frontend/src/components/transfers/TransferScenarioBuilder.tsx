"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { AlertTriangle, CheckCircle2, Play, Save, SlidersHorizontal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type NetworkGraphResponse,
  type TransferPresetItem,
  type TransferScenarioSetItem,
  type TransferWeightsSchema,
} from "@/lib/api";

const DEFAULT_WEIGHTS: TransferWeightsSchema = {
  deficit: 1.0,
  fairness: 0.4,
  loss: 0.1,
  storage: 0.05,
  transfer: 0.12,
  protect_godavari: 0.45,
  energy: 0.05,
  future_storage_godavari: 0.18,
  future_storage_krishna: 0.15,
};

export function TransferScenarioBuilder({
  scopeDistrictLgd,
  networkGraph,
  onCreatedSet,
  onCancel,
}: {
  scopeDistrictLgd?: number;
  networkGraph: NetworkGraphResponse | null;
  onCreatedSet: (sset: TransferScenarioSetItem) => void;
  onCancel: () => void;
}) {
  const t = useTranslations("transferModule");

  const presetsQuery = useQuery<TransferPresetItem[]>({
    queryKey: ["transfer-presets"],
    queryFn: () => apiClient.listTransferPresets(),
  });

  const [title, setTitle] = React.useState(
    "Kharif Inter-Basin Contingency (Godavari Normal / Krishna Dry)"
  );
  const [season, setSeason] = React.useState<"kharif" | "rabi" | "zaid">("kharif");
  const [year, setYear] = React.useState(2025);
  const [horizonWeeks, setHorizonWeeks] = React.useState(8);
  const [inflowMode, setInflowMode] = React.useState<
    "single_pair" | "matrix_3x3" | "robust"
  >("single_pair");
  const [godavariInflow, setGodavariInflow] = React.useState<"dry" | "normal" | "wet">("normal");
  const [krishnaInflow, setKrishnaInflow] = React.useState<"dry" | "normal" | "wet">("dry");
  const [objectivePreset, setObjectivePreset] = React.useState<
    "balanced" | "protect_source_basin" | "maximize_shortage_relief" | "low_transfer_cost" | "custom"
  >("balanced");
  const [objectiveMode, setObjectiveMode] = React.useState<"weighted" | "lexicographic">("weighted");
  const [weights, setWeights] = React.useState<TransferWeightsSchema>(DEFAULT_WEIGHTS);
  const [donorProtectionPct, setDonorProtectionPct] = React.useState(20);
  const [carryOverPct, setCarryOverPct] = React.useState(15);
  const [opHours, setOpHours] = React.useState(168);
  const [enforceMinRun, setEnforceMinRun] = React.useState(false);
  const [minRunWeeks, setMinRunWeeks] = React.useState(2);
  const [userProfileText, setUserProfileText] = React.useState("");

  const availableLinks = React.useMemo(
    () => networkGraph?.transfer_links || [],
    [networkGraph]
  );
  const availableConstraints = React.useMemo(
    () => networkGraph?.constraints || [],
    [networkGraph]
  );

  const [selectedLinkIds, setSelectedLinkIds] = React.useState<string[] | null>(null);
  const [selectedConstraintIds, setSelectedConstraintIds] = React.useState<string[] | null>(null);

  React.useEffect(() => {
    if (selectedLinkIds === null && availableLinks.length > 0) {
      setSelectedLinkIds(availableLinks.map((lk) => lk.id));
    }
  }, [availableLinks, selectedLinkIds]);

  React.useEffect(() => {
    if (selectedConstraintIds === null && availableConstraints.length > 0) {
      setSelectedConstraintIds(availableConstraints.map((lc) => lc.id));
    }
  }, [availableConstraints, selectedConstraintIds]);

  const precheckQuery = useQuery({
    queryKey: ["transfer-precheck", scopeDistrictLgd, season, year],
    queryFn: () =>
      apiClient.getTransferPrecheck({
        district_lgd: scopeDistrictLgd ?? 510,
        season,
        year,
      }),
  });

  const activePresetMeta = React.useMemo(
    () => (presetsQuery.data || []).find((p) => p.key === objectivePreset) || null,
    [presetsQuery.data, objectivePreset]
  );

  // Sync preset default weights cleanly when user changes preset
  const handleSelectPreset = (
    nextKey:
      | "balanced"
      | "protect_source_basin"
      | "maximize_shortage_relief"
      | "low_transfer_cost"
      | "custom"
  ) => {
    setObjectivePreset(nextKey);
    const match = (presetsQuery.data || []).find((p) => p.key === nextKey);
    if (match?.weights && nextKey !== "custom") {
      setWeights({
        deficit: Number(match.weights.deficit ?? 1.0),
        fairness: Number(match.weights.fairness ?? 0.4),
        loss: Number(match.weights.loss ?? 0.1),
        storage: Number(match.weights.storage ?? 0.05),
        transfer: Number(match.weights.transfer ?? 0.12),
        protect_godavari: Number(match.weights.protect_godavari ?? 0.45),
        energy: Number(match.weights.energy ?? 0.05),
        future_storage_godavari: Number(match.weights.future_storage_godavari ?? 0.18),
        future_storage_krishna: Number(match.weights.future_storage_krishna ?? 0.15),
      });
    }
  };

  const [submitError, setSubmitError] = React.useState<string | null>(null);

  const createMutation = useMutation({
    mutationFn: async (runImmediately: boolean) => {
      let parsedProfile: number[] | null = null;
      if (userProfileText.trim()) {
        const vals = userProfileText
          .split(",")
          .map((s) => Number(s.trim()))
          .filter((n) => Number.isFinite(n) && n >= 0);
        if (vals.length === 0) {
          throw new Error("Manual weekly profile must be comma-separated non-negative MCM numbers.");
        }
        parsedProfile = vals;
      }

      const created = await apiClient.createTransferScenarioSet({
        title: title.trim(),
        scope_district_lgd: scopeDistrictLgd ?? 510,
        season,
        year,
        horizon_weeks: horizonWeeks,
        inflow_mode: inflowMode,
        godavari_inflow_scenario: godavariInflow,
        krishna_inflow_scenario: krishnaInflow,
        link_ids: selectedLinkIds && selectedLinkIds.length > 0 ? selectedLinkIds : null,
        legal_constraint_ids: selectedConstraintIds ?? [],
        constraint_set_version: "active-v1",
        objective_preset: objectivePreset,
        objective_mode: objectiveMode,
        custom_weights: objectivePreset === "custom" ? weights : null,
        carry_over_fraction: carryOverPct / 100,
        donor_protection_fraction: donorProtectionPct / 100,
        operating_hours_per_week: opHours,
        enforce_min_run_length: enforceMinRun,
        min_run_weeks: minRunWeeks,
        user_defined_profile_mcm: parsedProfile,
        random_seed: 42,
      });
      if (runImmediately) {
        await apiClient.runTransferScenarioSet(created.id, true);
        return apiClient.getTransferScenarioSet(created.id);
      }
      return created;
    },
    onSuccess: (created) => {
      setSubmitError(null);
      onCreatedSet(created);
    },
    onError: (err: Error) => {
      setSubmitError(err.message || "Failed to create scenario set.");
    },
  });

  const pre = precheckQuery.data;
  const missingLocalConstraints =
    selectedConstraintIds !== null && selectedConstraintIds.length < 3;

  return (
    <GlassPanel className="space-y-4 border-[#2DE2E6]/35 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#8FD6E8]/15 pb-3">
        <div className="flex items-center gap-2">
          <SlidersHorizontal className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
          <h2 className="font-display text-base font-semibold text-[#ECF6FA]">
            {t("builder.heading")}
          </h2>
        </div>
        <Button type="button" size="sm" variant="outline" onClick={onCancel}>
          {t("builder.closeBuilderBtn")}
        </Button>
      </div>

      {/* Live Precheck Status */}
      {pre ? (
        <div
          className={`rounded-xl border p-3 text-xs ${
            !pre.can_run
              ? "border-red-400/50 bg-red-950/30 text-red-100"
              : !pre.constraints_defined || missingLocalConstraints
              ? "border-[#FFB454]/50 bg-[#FFB454]/12 text-[#ECF6FA]"
              : "border-[#7BD389]/45 bg-[#7BD389]/10 text-[#ECF6FA]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 font-medium">
              {!pre.can_run || !pre.constraints_defined || missingLocalConstraints ? (
                <AlertTriangle className="h-4 w-4 text-[#FFB454]" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="h-4 w-4 text-[#7BD389]" aria-hidden="true" />
              )}
              {!pre.can_run
                ? t("builder.precheckBlocked")
                : !pre.constraints_defined || missingLocalConstraints
                ? t("builder.precheckMissingConstraints")
                : t("builder.precheckReady")}
            </span>
            <span className="font-mono-tech text-[10px] text-[#B7CEDA]">
              GDV Res: {pre.godavari_reservoirs} · KRS Res: {pre.krishna_reservoirs} · Links:{" "}
              {pre.transfer_links_count} · Constraints: {selectedConstraintIds?.length ?? pre.constraints_count}
            </span>
          </div>
        </div>
      ) : null}

      {submitError ? (
        <div role="alert" className="rounded-xl border border-red-400/50 bg-red-950/35 p-3 text-xs text-red-100">
          {submitError}
        </div>
      ) : null}

      {/* Step 1: Scenario Scope & Hydrology */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2">
          <label htmlFor="tb-title" className="block text-xs text-[#B7CEDA]">
            {t("builder.titleLabel")}
          </label>
          <input
            id="tb-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          />
        </div>

        <div>
          <label htmlFor="tb-season" className="block text-xs text-[#B7CEDA]">
            {t("builder.seasonLabel")}
          </label>
          <select
            id="tb-season"
            value={season}
            onChange={(e) => setSeason(e.target.value as "kharif" | "rabi" | "zaid")}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          >
            <option value="kharif">Kharif</option>
            <option value="rabi">Rabi</option>
            <option value="zaid">Zaid</option>
          </select>
        </div>

        <div>
          <label htmlFor="tb-horizon" className="block text-xs text-[#B7CEDA]">
            {t("builder.horizonLabel")}
          </label>
          <input
            id="tb-horizon"
            type="number"
            min={1}
            max={24}
            value={horizonWeeks}
            onChange={(e) => setHorizonWeeks(Math.max(1, Math.min(24, Number(e.target.value) || 4)))}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          />
        </div>

        <div>
          <label htmlFor="tb-inflow-mode" className="block text-xs text-[#B7CEDA]">
            {t("builder.inflowModeLabel")}
          </label>
          <select
            id="tb-inflow-mode"
            value={inflowMode}
            onChange={(e) =>
              setInflowMode(e.target.value as "single_pair" | "matrix_3x3" | "robust")
            }
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          >
            <option value="single_pair">Single Pair (Fast)</option>
            <option value="matrix_3x3">3×3 Dual-Basin Matrix (Risk Bounds)</option>
            <option value="robust">Robust Multi-Scenario</option>
          </select>
        </div>

        <div>
          <label htmlFor="tb-gdv-inf" className="block text-xs text-[#B7CEDA]">
            {t("builder.godavariInflowLabel")}
          </label>
          <select
            id="tb-gdv-inf"
            value={godavariInflow}
            onChange={(e) => setGodavariInflow(e.target.value as "dry" | "normal" | "wet")}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          >
            <option value="dry">Dry</option>
            <option value="normal">Normal</option>
            <option value="wet">Wet</option>
          </select>
        </div>

        <div>
          <label htmlFor="tb-krs-inf" className="block text-xs text-[#B7CEDA]">
            {t("builder.krishnaInflowLabel")}
          </label>
          <select
            id="tb-krs-inf"
            value={krishnaInflow}
            onChange={(e) => setKrishnaInflow(e.target.value as "dry" | "normal" | "wet")}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          >
            <option value="dry">Dry</option>
            <option value="normal">Normal</option>
            <option value="wet">Wet</option>
          </select>
        </div>

        <div>
          <label htmlFor="tb-year" className="block text-xs text-[#B7CEDA]">
            {t("builder.yearLabel")}
          </label>
          <input
            id="tb-year"
            type="number"
            min={2020}
            max={2035}
            value={year}
            onChange={(e) => setYear(Number(e.target.value) || 2025)}
            className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
          />
        </div>
      </div>

      {/* Step 2: Policy Objective Preset & Judgment Disclosure */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="space-y-2 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/75 p-3">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <label htmlFor="tb-preset" className="block text-xs text-[#B7CEDA]">
                {t("builder.presetLabel")}
              </label>
              <select
                id="tb-preset"
                value={objectivePreset}
                onChange={(e) =>
                  handleSelectPreset(
                    e.target.value as
                      | "balanced"
                      | "protect_source_basin"
                      | "maximize_shortage_relief"
                      | "low_transfer_cost"
                      | "custom"
                  )
                }
                className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-2 text-xs text-[#ECF6FA]"
              >
                <option value="balanced">Balanced Two-Basin</option>
                <option value="protect_source_basin">Protect Godavari Source Basin</option>
                <option value="maximize_shortage_relief">Maximize Krishna Shortage Relief</option>
                <option value="low_transfer_cost">Low Transfer & Pumping Cost</option>
                <option value="custom">Custom Objective Weights</option>
              </select>
            </div>
            <div>
              <label htmlFor="tb-obj-mode" className="block text-xs text-[#B7CEDA]">
                {t("builder.objectiveModeLabel")}
              </label>
              <select
                id="tb-obj-mode"
                value={objectiveMode}
                onChange={(e) =>
                  setObjectiveMode(e.target.value as "weighted" | "lexicographic")
                }
                className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-2 text-xs text-[#ECF6FA]"
              >
                <option value="weighted">Weighted Multi-Objective</option>
                <option value="lexicographic">Lexicographic Priority Tiers</option>
              </select>
            </div>
          </div>

          <div className="rounded-lg border border-[#2DE2E6]/25 bg-[#071A2C] p-2.5 text-[11px]">
            <span className="font-mono-tech text-[10px] font-bold uppercase text-[#2DE2E6]">
              {t("builder.policyDisclosure")}:
            </span>{" "}
            <span className="text-[#B7CEDA]">
              {activePresetMeta?.policy_disclosure ||
                "Objective weights reflect policy judgment rather than hydrological fact. Inspect every preset against the No Transfer baseline."}
            </span>
          </div>

          {objectivePreset === "custom" ? (
            <div className="grid grid-cols-2 gap-2 pt-1 text-[11px] sm:grid-cols-3">
              {(
                [
                  ["protect_godavari", "GDV Protect"],
                  ["deficit", "Deficit Weight"],
                  ["fairness", "Fairness Weight"],
                  ["future_storage_godavari", "GDV Future Sto"],
                  ["future_storage_krishna", "KRS Future Sto"],
                  ["energy", "Pump Energy"],
                ] as const
              ).map(([field, lbl]) => (
                <label key={field} className="block text-[#B7CEDA]">
                  <span>
                    {lbl}: {Number(weights[field] ?? 0).toFixed(2)}
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={2}
                    step={0.05}
                    value={Number(weights[field] ?? 0)}
                    onChange={(e) =>
                      setWeights((prev) => ({ ...prev, [field]: Number(e.target.value) }))
                    }
                    className="mt-0.5 w-full accent-[#2DE2E6]"
                  />
                </label>
              ))}
            </div>
          ) : null}
        </div>

        {/* Legal Constraints & Physical Links */}
        <div className="space-y-3 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/75 p-3">
          <div>
            <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
              {t("builder.legalLabel")}
            </p>
            <div className="mt-1.5 max-h-28 space-y-1 overflow-y-auto pr-1 text-xs">
              {availableConstraints.map((lc) => {
                const checked = (selectedConstraintIds || []).includes(lc.id);
                return (
                  <label key={lc.id} className="flex items-start gap-2 text-[#B7CEDA]">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) =>
                        setSelectedConstraintIds((prev) => {
                          const cur = prev || [];
                          return e.target.checked
                            ? Array.from(new Set([...cur, lc.id]))
                            : cur.filter((x) => x !== lc.id);
                        })
                      }
                      className="mt-0.5 accent-[#2DE2E6]"
                    />
                    <span>
                      <strong className="text-[#ECF6FA]">{lc.title}</strong>{" "}
                      <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
                        ({lc.source_document})
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <label className="text-[#B7CEDA]">
              <span className="block text-[11px]">{t("builder.donorFloorLabel")} (%)</span>
              <input
                type="number"
                min={0}
                max={80}
                value={donorProtectionPct}
                onChange={(e) => setDonorProtectionPct(Number(e.target.value) || 0)}
                className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
              />
            </label>
            <label className="text-[#B7CEDA]">
              <span className="block text-[11px]">{t("builder.carryOverLabel")} (%)</span>
              <input
                type="number"
                min={0}
                max={80}
                value={carryOverPct}
                onChange={(e) => setCarryOverPct(Number(e.target.value) || 0)}
                className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
              />
            </label>
            <label className="text-[#B7CEDA]">
              <span className="block text-[11px]">{t("builder.opHoursLabel")}</span>
              <input
                type="number"
                min={1}
                max={168}
                value={opHours}
                onChange={(e) => setOpHours(Number(e.target.value) || 168)}
                className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
              />
            </label>
            <div className="flex flex-col justify-end">
              <label className="flex items-center gap-1.5 text-[11px] text-[#B7CEDA]">
                <input
                  type="checkbox"
                  checked={enforceMinRun}
                  onChange={(e) => setEnforceMinRun(e.target.checked)}
                  className="accent-[#2DE2E6]"
                />
                <span>{t("builder.minRunToggle")}</span>
              </label>
              {enforceMinRun ? (
                <input
                  type="number"
                  min={1}
                  max={12}
                  aria-label={t("builder.minRunWeeksLabel")}
                  value={minRunWeeks}
                  onChange={(e) => setMinRunWeeks(Number(e.target.value) || 2)}
                  className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
                />
              ) : null}
            </div>
          </div>

          <div>
            <label htmlFor="tb-user-prof" className="block text-[11px] text-[#B7CEDA]">
              {t("builder.userProfileLabel")}
            </label>
            <input
              id="tb-user-prof"
              type="text"
              value={userProfileText}
              onChange={(e) => setUserProfileText(e.target.value)}
              placeholder="Optional e.g. 25, 25, 25, 25 (leaves User-Defined at 45% capacity if blank)"
              className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
            />
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={createMutation.isPending || title.trim().length < 3 || !pre?.can_run}
          onClick={() => createMutation.mutate(false)}
        >
          <Save className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
          {t("builder.saveDraftBtn")}
        </Button>
        <Button
          type="button"
          size="sm"
          disabled={createMutation.isPending || title.trim().length < 3 || !pre?.can_run}
          onClick={() => createMutation.mutate(true)}
        >
          <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
          {createMutation.isPending ? "Solving Scenarios..." : t("builder.createAndRunBtn")}
        </Button>
      </div>
    </GlassPanel>
  );
}
