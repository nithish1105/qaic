"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  Bell,
  Camera,
  CheckCircle2,
  ChevronDown,
  Clock,
  CloudRain,
  Droplets,
  FileCheck2,
  Minus,
  PlusCircle,
  ShieldCheck,
  Sprout,
  Undo2,
  Waves,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { FarmerShell } from "@/components/portal/FarmerShell";
import {
  ApiError,
  apiClient,
  type FarmerDashboardBundle,
  type RegionSummary,
} from "@/lib/api";
import {
  cacheDashboardSnapshot,
  listOfflineDrafts,
  loadDashboardSnapshot,
  removeOfflineDraft,
} from "@/lib/pwa/farmerOfflineStore";
import { loadHierarchy } from "@/lib/geo/hierarchy";

const REQUEST_STEPS = [
  { key: "saved", label: "Sent / Saved" },
  { key: "review", label: "Officer Check" },
  { key: "decision", label: "Decision" },
  { key: "plan", label: "In Plan" },
];

function getStepIndex(statusVal: string): number {
  if (statusVal === "draft") return 0;
  if (statusVal === "submitted" || statusVal === "under_review" || statusVal === "needs_more_info") return 1;
  if (statusVal === "approved" || statusVal === "partially_approved" || statusVal === "rejected" || statusVal === "withdrawn") {
    return 2;
  }
  return 3;
}

export function FarmerPortalView() {
  const t = useTranslations("farmerPortal");
  const demT = useTranslations("demandUi");
  const iotT = useTranslations("iotGroundwater");
  const locale = useLocale();
  const fmt = React.useMemo(() => new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }), [locale]);
  const router = useRouter();

  const [bundle, setBundle] = React.useState<FarmerDashboardBundle | null>(null);
  const [offlineSince, setOfflineSince] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [pendingDraftCount, setPendingDraftCount] = React.useState(0);
  const [showHowCalc, setShowHowCalc] = React.useState(false);

  const [villages, setVillages] = React.useState<RegionSummary[]>([]);
  const [selectedVillage, setSelectedVillage] = React.useState<string>("");
  const [parcelRef, setParcelRef] = React.useState("");
  const [acres, setAcres] = React.useState("");
  const [cropsText, setCropsText] = React.useState("");
  const [soilText, setSoilText] = React.useState("");
  const [consentChecked, setConsentChecked] = React.useState(true);
  const [savingOnboarding, setSavingOnboarding] = React.useState(false);
  const [withdrawingId, setWithdrawingId] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setError(null);
    try {
      const data = await apiClient.getFarmerDashboard();
      if (data.user.role !== "farmer") {
        router.replace("/admin");
        return;
      }
      setBundle(data);
      setOfflineSince(null);
      cacheDashboardSnapshot(data.user.id, data);
      setPendingDraftCount(listOfflineDrafts(data.user.id).length);
      if (data.user.village_lgd_code) {
        setSelectedVillage(String(data.user.village_lgd_code));
      }
      if (data.needs_onboarding) {
        const vRes = await apiClient.listPublicVillages({ limit: 80 }).catch(() => null);
        if (vRes && vRes.items.length > 0) {
          setVillages(vRes.items);
        } else {
          const idx = await loadHierarchy().catch(() => null);
          if (idx) {
            setVillages(
              idx.searchEntries
                .filter((e) => e.level === "village")
                .slice(0, 80)
                .map((e) => ({
                  lgd_code: e.lgdCode,
                  name_en: e.nameEn,
                  name_te: e.nameTe,
                  name_hi: e.nameHi,
                  name_ta: e.nameTa,
                  geometry_quality: e.approximate ? "approximate_point" : "polygon",
                  parent_lgd_code: e.mandalLgd ?? null,
                  district_lgd_code: e.distLgd ?? null,
                }))
            );
          }
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login?next=/farmer");
        return;
      }
      const cachedMe = await apiClient.getMe().catch(() => null);
      if (cachedMe) {
        const snap = loadDashboardSnapshot<FarmerDashboardBundle>(cachedMe.id);
        if (snap) {
          setBundle(snap.data);
          setOfflineSince(new Date(snap.cachedAt).toLocaleString());
          setPendingDraftCount(listOfflineDrafts(cachedMe.id).length);
          setLoading(false);
          return;
        }
      }
      setError(err instanceof Error ? err.message : "Could not load Farmer Portal.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  async function syncOfflineDrafts() {
    if (!bundle) return;
    const drafts = listOfflineDrafts(bundle.user.id);
    for (const d of drafts) {
      try {
        await apiClient.createRequest({
          village_lgd_code: d.village_lgd_code,
          request_type: d.request_type,
          crop_name: d.crop_name ?? null,
          affected_area_acres: d.affected_area_acres ?? null,
          requested_volume_mcm: d.requested_volume_mcm ?? null,
          crop_stage_note: d.crop_stage_note ?? null,
          urgency_level: d.urgency_level ?? "normal",
          soil_report_id: d.soil_report_id ?? null,
          description: d.description,
          evidence_gps: d.evidence_gps ?? null,
          is_draft: !d.submit_when_synced,
          client_draft_id: d.client_draft_id,
        });
        removeOfflineDraft(bundle.user.id, d.client_draft_id);
      } catch {
        // Leave in queue if still offline or rejected
      }
    }
    setPendingDraftCount(listOfflineDrafts(bundle.user.id).length);
    await loadData();
  }

  async function handleSaveOnboarding(skipOptional: boolean) {
    if (!bundle) return;
    setSavingOnboarding(true);
    setError(null);
    try {
      await apiClient.updateFarmerProfile({
        village_lgd_code: selectedVillage ? Number(selectedVillage) : undefined,
        land_parcel_ref: !skipOptional && parcelRef.trim() ? parcelRef.trim() : undefined,
        land_area_acres: !skipOptional && acres ? Number(acres) : undefined,
        farm_profile: !skipOptional
          ? {
              crops: cropsText ? cropsText.split(",").map((s) => s.trim()).filter(Boolean) : [],
              soil_type: soilText.trim() || undefined,
            }
          : undefined,
        accept_privacy_notice: consentChecked,
        complete_onboarding: true,
      });
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save onboarding settings.");
    } finally {
      setSavingOnboarding(false);
    }
  }

  async function handleWithdraw(reqId: string) {
    setWithdrawingId(reqId);
    try {
      await apiClient.withdrawFarmerRequest(reqId, "Withdrawn by farmer from home dashboard.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not withdraw request.");
    } finally {
      setWithdrawingId(null);
    }
  }

  if (loading) {
    return (
      <FarmerShell user={null}>
        <div className="space-y-4">
          <div className="h-28 animate-pulse rounded-2xl bg-[#071A2C]" />
          <div className="h-36 animate-pulse rounded-2xl bg-[#071A2C]" />
          <div className="h-32 animate-pulse rounded-2xl bg-[#071A2C]" />
        </div>
      </FarmerShell>
    );
  }

  const user = bundle?.user ?? null;
  const isVerified = user?.verification_status === "verified";
  const src = bundle?.village_source;
  const alloc = bundle?.approved_allocation;
  const crop = bundle?.crop_demand;
  const weather = bundle?.weather_strip;
  const gwCard = bundle?.groundwater_status ?? null;
  const soilCard = bundle?.soil_moisture_status ?? null;
  const reachPos = src?.reach_position || "middle";

  return (
    <FarmerShell
      user={user}
      unreadCount={bundle?.unread_notifications_count ?? 0}
      offlineSince={offlineSince}
      pendingDraftCount={pendingDraftCount}
      onSyncPending={() => void syncOfflineDrafts()}
    >
      <div className="space-y-4">
        {error ? (
          <div role="alert" className="rounded-xl border border-red-400/45 bg-red-950/40 p-3.5 text-sm text-red-200">
            {error}
          </div>
        ) : null}

        {bundle?.needs_onboarding ? (
          <section
            aria-label={t("onboarding.title")}
            className="q-farmer-card space-y-3 rounded-2xl border border-[#2DE2E6]/45 bg-[#071A2C] p-4"
          >
            <h1 className="font-display text-xl font-semibold text-[#2DE2E6]">{t("onboarding.title")}</h1>
            <div>
              <label htmlFor="onb-village" className="block text-xs font-medium text-[#B7CEDA]">{t("onboarding.villageLabel")}</label>
              {villages.length > 0 ? (
                <select
                  id="onb-village"
                  value={selectedVillage}
                  onChange={(e) => setSelectedVillage(e.target.value)}
                  className="mt-1 min-h-[44px] w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
                >
                  <option value="">Select village</option>
                  {villages.map((v) => (
                    <option key={v.lgd_code} value={String(v.lgd_code)}>
                      {v.name_en} ({v.lgd_code})
                    </option>
                  ))}
                </select>
              ) : (
                <p className="mt-1 text-sm font-medium text-[#ECF6FA]">
                  {user?.village_name_en || `Village ${user?.village_lgd_code}`} (LGD {user?.village_lgd_code})
                </p>
              )}
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              <input
                type="text"
                value={cropsText}
                onChange={(e) => setCropsText(e.target.value)}
                aria-label={t("onboarding.cropsPlaceholder")}
                placeholder={t("onboarding.cropsPlaceholder")}
                className="min-h-[44px] rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
              />
              <input
                type="text"
                value={soilText}
                onChange={(e) => setSoilText(e.target.value)}
                aria-label={t("onboarding.soilPlaceholder")}
                placeholder={t("onboarding.soilPlaceholder")}
                className="min-h-[44px] rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
              />
              <input
                type="text"
                value={parcelRef}
                onChange={(e) => setParcelRef(e.target.value)}
                aria-label={t("onboarding.parcelPlaceholder")}
                placeholder={t("onboarding.parcelPlaceholder")}
                className="min-h-[44px] rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
              />
              <input
                type="number"
                step="0.1"
                min="0"
                value={acres}
                onChange={(e) => setAcres(e.target.value)}
                aria-label={t("onboarding.acresPlaceholder")}
                placeholder={t("onboarding.acresPlaceholder")}
                className="min-h-[44px] rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
              />
            </div>

            <label className="flex items-start gap-2.5 text-xs text-[#B7CEDA]">
              <input
                type="checkbox"
                checked={consentChecked}
                onChange={(e) => setConsentChecked(e.target.checked)}
                className="mt-0.5 h-5 w-5 shrink-0 accent-[#2DE2E6]"
              />
              <span>{t("onboarding.consentText")}</span>
            </label>

            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                disabled={savingOnboarding || !consentChecked}
                onClick={() => void handleSaveOnboarding(false)}
                className="min-h-[48px] flex-1"
              >
                {t("onboarding.saveStartBtn")}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={savingOnboarding || !consentChecked}
                onClick={() => void handleSaveOnboarding(true)}
                className="min-h-[48px]"
              >
                {t("onboarding.skipBtn")}
              </Button>
            </div>
          </section>
        ) : null}

        <section className="q-farmer-card relative overflow-hidden rounded-2xl border border-[#8FD6E8]/25 bg-[#071A2C] p-4">
          <svg
            aria-hidden="true"
            viewBox="0 0 360 32"
            className="pointer-events-none absolute inset-x-0 bottom-0 h-6 w-full opacity-25"
            preserveAspectRatio="none"
          >
            <path
              d="M0 16 Q 45 4, 90 16 T 180 16 T 270 16 T 360 16 L 360 32 L 0 32 Z"
              fill="#2DE2E6"
              className="q-nav-ripple"
            />
          </svg>
          <div className="relative flex flex-wrap items-start justify-between gap-2">
            <div>
              <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">
                {user?.village_name_en || `Village ${user?.village_lgd_code ?? "AP"}`}
              </h1>
              <p className="mt-0.5 text-xs text-[#A5BED0]">
                {user?.full_name} · {user?.district_name_en || "Andhra Pradesh"} · LGD {user?.village_lgd_code}
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
                isVerified
                  ? "border-[#7BD389]/50 bg-[#7BD389]/15 text-[#9FE4AA]"
                  : "border-[#FFB454]/50 bg-[#FFB454]/15 text-[#FFD18C]"
              }`}
            >
              {isVerified ? (
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>{isVerified ? t("cards.verifiedBadge") : t("cards.pendingBadge")}</span>
            </span>
          </div>
        </section>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <Link
            href="/farmer/request"
            className="flex min-h-[54px] items-center justify-center gap-2 rounded-2xl bg-[#2DE2E6] px-4 py-3 text-base font-bold text-[#04121F] shadow-md transition-transform active:scale-[0.99]"
          >
            <PlusCircle className="h-5 w-5" aria-hidden="true" />
            <span>{t("cards.askWaterCta")}</span>
          </Link>
          <Link
            href="/farmer/request?step=3"
            className="flex min-h-[54px] items-center justify-center gap-2 rounded-2xl border border-[#7BD389]/45 bg-[#071A2C] px-4 py-3 text-sm font-semibold text-[#9FE4AA]"
          >
            <Camera className="h-5 w-5" aria-hidden="true" />
            <span>{t("cards.uploadSoilCta")}</span>
          </Link>
        </div>

        {src ? (
          <section className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#2DE2E6]">
                <Droplets className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{t("cards.canalTitle")}</span>
              </h2>
              {src.is_demo ? (
                <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 text-[10px] font-medium text-[#FFB454]">
                  {t("demoBadge")}
                </span>
              ) : null}
            </div>
            <p className="mt-1.5 text-sm font-medium text-[#ECF6FA]">
              {src.reservoir_name} → {src.canal_name}
            </p>
            <div className="mt-3 grid grid-cols-3 gap-1.5 rounded-xl bg-[#04121F] p-2 text-center text-[11px]">
              {(["head", "middle", "tail"] as const).map((pos) => {
                const active = reachPos === pos;
                return (
                  <div
                    key={pos}
                    className={`rounded-lg px-2 py-2 font-medium ${
                      active
                        ? "border border-[#2DE2E6]/60 bg-[#2DE2E6]/20 text-[#2DE2E6]"
                        : "text-[#7A98AF]"
                    }`}
                  >
                    <span className="block capitalize">{pos}</span>
                    {active ? <span className="mt-0.5 block text-[10px] text-[#ECF6FA]">You are here</span> : null}
                  </div>
                );
              })}
            </div>
          </section>
        ) : null}

        {alloc ? (
          <section className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#2DE2E6]">
                <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{t("cards.planTitle")}</span>
              </h2>
              <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 text-[10px] text-[#FFB454]">
                {alloc.is_demo ? `${t("demoBadge")} · ` : ""}
                {t("estimatedBadge")}
              </span>
            </div>

            {alloc.has_approved_plan ? (
              <>
                <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <p className="font-display text-3xl font-semibold text-[#ECF6FA]">
                      {fmt.format(alloc.weekly_planned_m3)} m³
                    </p>
                    <p className="mt-0.5 text-xs font-medium text-[#7BD389]">
                      {t("cards.planTankers", {
                        tankers: fmt.format(alloc.equivalents.tanker_loads_10k_liters),
                        acres: alloc.equivalents.acre_inches,
                      })}
                    </p>
                  </div>
                  <span className="rounded-full bg-[#2DE2E6]/15 px-3 py-1 font-mono-tech text-xs font-semibold text-[#2DE2E6]">
                    {t("cards.planNeedPct", { pct: Math.round(alloc.satisfaction_pct) })}
                  </span>
                </div>

                <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-[#04121F]">
                  <div
                    className="h-full rounded-full bg-[#2DE2E6]"
                    style={{ width: `${Math.min(100, Math.max(4, alloc.satisfaction_pct))}%` }}
                  />
                </div>

                {alloc.weeks.length > 0 ? (
                  <div className="mt-4">
                    <p className="mb-2 text-xs font-medium text-[#A5BED0]">{t("cards.weekTimeline")}</p>
                    <div className="grid grid-cols-4 gap-2">
                      {alloc.weeks.map((wk) => (
                        <div key={wk.week_index} className="rounded-xl bg-[#04121F] p-2 text-center">
                          <div className="mx-auto flex h-12 w-4 items-end overflow-hidden rounded bg-[#0A253B]">
                            <div
                              className="w-full rounded-t bg-[#7BD389]"
                              style={{ height: `${Math.min(100, Math.max(10, wk.pct))}%` }}
                            />
                          </div>
                          <span className="mt-1.5 block font-mono-tech text-[10px] text-[#ECF6FA]">
                            {wk.label}
                          </span>
                          <span className="block font-mono-tech text-[10px] text-[#7BD389]">
                            {Math.round(wk.pct)}%
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}

                <p className="mt-2.5 text-[11px] text-[#9BB4C7]">{alloc.status_label}</p>
                {alloc.transfer_notice ? (
                  <p className="mt-1.5 rounded-lg border border-[#2DE2E6]/30 bg-[#04121F] px-2.5 py-1.5 text-[11px] text-[#B7CEDA]">
                    {alloc.transfer_notice}
                  </p>
                ) : null}
              </>
            ) : (
              <p className="mt-2.5 text-sm text-[#A5BED0]">{t("cards.noPlanYet")}</p>
            )}
          </section>
        ) : null}

        {crop ? (
          <section className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#7BD389]">
                <Sprout className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{t("cards.cropNeedTitle")}</span>
              </h2>
              <span className="rounded border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 text-[10px] text-[#FFB454]">
                {crop.is_demo ? `${t("demoBadge")} · ` : ""}
                {t("estimatedBadge")}
              </span>
            </div>
            <p className="mt-2 font-display text-2xl text-[#ECF6FA]">
              ~{fmt.format(crop.weekly_need_m3)} m³
            </p>
            <p className="text-xs text-[#9BB4C7]">
              {t("cards.planTankers", {
                tankers: fmt.format(crop.equivalents.tanker_loads_10k_liters),
                acres: crop.equivalents.acre_inches,
              })}
              {crop.crops_grown.length > 0 ? ` · ${crop.crops_grown.join(", ")}` : ""}
            </p>

            <button
              type="button"
              onClick={() => setShowHowCalc((p) => !p)}
              className="mt-2.5 inline-flex min-h-[40px] items-center gap-1.5 text-xs font-medium text-[#2DE2E6] hover:underline"
            >
              <ChevronDown
                className={`h-4 w-4 transition-transform ${showHowCalc ? "rotate-180" : ""}`}
                aria-hidden="true"
              />
              <span>{showHowCalc ? demT("farmerHideCalculation") : demT("farmerHowCalculated")}</span>
            </button>

            {showHowCalc ? (
              <ul className="mt-2 space-y-1.5 rounded-xl bg-[#04121F] p-3 text-xs text-[#B7CEDA]">
                {crop.how_calculated.map((ln, idx) => (
                  <li key={idx}>• {ln}</li>
                ))}
              </ul>
            ) : null}
          </section>
        ) : null}

        {weather ? (
          <section className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#ECF6FA]">
                <CloudRain className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
                <span>{t("cards.weatherTitle")}</span>
              </h2>
              <span className="text-[10px] text-[#9BB4C7]">{weather.quality_label}</span>
            </div>
            <div className="mt-3 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-xl bg-[#04121F] p-2.5">
                <span className="block text-[10px] text-[#9BB4C7]">{t("cards.rainLabel")}</span>
                <span className="mt-0.5 block font-mono-tech text-sm font-semibold text-[#2DE2E6]">
                  {weather.rainfall_7d_mm} mm
                </span>
              </div>
              <div className="rounded-xl bg-[#04121F] p-2.5">
                <span className="block text-[10px] text-[#9BB4C7]">{t("cards.moistureLabel")}</span>
                <span className="mt-0.5 block font-mono-tech text-sm font-semibold text-[#ECF6FA]">
                  {weather.soil_moisture_index !== null ? `${Math.round(weather.soil_moisture_index * 100)}%` : "Est."}
                </span>
              </div>
              <div className="rounded-xl bg-[#04121F] p-2.5">
                <span className="block text-[10px] text-[#9BB4C7]">{t("cards.stressLabel")}</span>
                <span className="mt-0.5 block font-mono-tech text-sm font-semibold capitalize text-[#FFB454]">
                  {weather.stress_category}
                </span>
              </div>
            </div>
          </section>
        ) : null}

        {/* Simple Groundwater & Soil Moisture Status Cards (Validated Readings Only, Zero Technical Recharge) */}
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="farmer-gw-soil-cards">
          <div className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#2DE2E6]">
                <Waves className="h-4 w-4" aria-hidden="true" />
                <span>{iotT("farmerGwHeading")}</span>
              </h2>
              {gwCard?.is_demo ? (
                <span className="rounded bg-[#FFB454]/15 px-1.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                  Demo data
                </span>
              ) : null}
            </div>
            {gwCard?.available ? (
              <div className="mt-2.5 space-y-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-[#ECF6FA]">
                  {gwCard.direction === "up" ? (
                    <ArrowUpRight className="h-5 w-5 text-[#7BD389]" aria-hidden="true" />
                  ) : gwCard.direction === "down" ? (
                    <ArrowDownRight className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
                  ) : (
                    <Minus className="h-5 w-5 text-[#2DE2E6]" aria-hidden="true" />
                  )}
                  <span>{gwCard.message}</span>
                </div>
                {gwCard.series.length >= 2 ? (
                  <svg viewBox="0 0 220 46" className="h-12 w-full rounded-lg bg-[#04121F] p-1" role="img" aria-label="Nearby groundwater level trend">
                    {(() => {
                      const vals = gwCard.series.map((p) => p.depth_m);
                      const minV = Math.min(...vals);
                      const maxV = Math.max(...vals);
                      const span = Math.max(0.2, maxV - minV);
                      const pts = gwCard.series
                        .map((p, idx) => {
                          const x = 6 + (idx / Math.max(1, gwCard.series.length - 1)) * 208;
                          const y = 8 + ((p.depth_m - minV) / span) * 30;
                          return `${x.toFixed(1)},${y.toFixed(1)}`;
                        })
                        .join(" ");
                      return <polyline fill="none" stroke="#2DE2E6" strokeWidth="2.2" points={pts} />;
                    })()}
                  </svg>
                ) : null}
                <p className="text-[11px] text-[#9BB4C7]">
                  {iotT("farmerGwSub")} · {gwCard.station_name || "Station"} ({gwCard.last_reading_date || "recent"})
                </p>
              </div>
            ) : (
              <p className="mt-2 text-xs text-[#9BB4C7]">{iotT("noNearbyMeasurement")}</p>
            )}
          </div>

          <div className="q-farmer-card rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[#7BD389]">
                <Sprout className="h-4 w-4" aria-hidden="true" />
                <span>{iotT("farmerSoilHeading")}</span>
              </h2>
              {soilCard?.is_demo ? (
                <span className="rounded bg-[#FFB454]/15 px-1.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                  Demo data
                </span>
              ) : null}
            </div>
            {soilCard?.available ? (
              <div className="mt-2.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span
                    className={`rounded-full px-3 py-1 font-mono-tech text-xs font-bold uppercase ${
                      soilCard.state === "dry"
                        ? "bg-[#FFB454]/20 text-[#FFB454]"
                        : soilCard.state === "wet"
                        ? "bg-[#2DE2E6]/20 text-[#2DE2E6]"
                        : "bg-[#7BD389]/20 text-[#7BD389]"
                    }`}
                  >
                    {soilCard.state}
                  </span>
                  <span className="font-mono-tech text-xs text-[#9BB4C7]">{soilCard.last_reading_date}</span>
                </div>
                <p className="text-sm text-[#ECF6FA]">{soilCard.message}</p>
              </div>
            ) : (
              <p className="mt-2 text-xs text-[#9BB4C7]">{iotT("noNearbyMeasurement")}</p>
            )}
          </div>
        </section>

        <section className="q-farmer-card space-y-3 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#2DE2E6]">{t("cards.myRequestsTitle")}</h2>
            {bundle?.quota ? (
              <span className="font-mono-tech text-[11px] text-[#A5BED0]">
                {bundle.quota.seasonal_submitted}/{bundle.quota.max_requests_per_season} used
              </span>
            ) : null}
          </div>

          {!bundle?.latest_requests.length ? (
            <p className="text-sm text-[#9BB4C7]">No water requests yet. Tap &ldquo;{t("cards.askWaterCta")}&rdquo; above.</p>
          ) : (
            <div className="space-y-3">
              {bundle.latest_requests.map((r) => {
                const activeIdx = getStepIndex(r.status);
                const canReplyOrEdit = r.status === "draft" || r.status === "needs_more_info";
                const canWithdraw = ["draft", "submitted", "needs_more_info", "under_review", "approved"].includes(
                  r.status
                );
                return (
                  <div key={r.id} className="space-y-2.5 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F] p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-tech text-xs font-semibold text-[#2DE2E6]">
                        {r.reference_code}
                        {r.version > 1 ? ` · v${r.version}` : ""}
                      </span>
                      <span className="rounded-full border border-[#8FD6E8]/30 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase text-[#ECF6FA]">
                        {r.status.replaceAll("_", " ")}
                      </span>
                    </div>

                    <div className="grid grid-cols-4 gap-1 text-center">
                      {REQUEST_STEPS.map((st, idx) => {
                        const done = idx <= activeIdx;
                        return (
                          <div
                            key={st.key}
                            className={`rounded-md px-1 py-1.5 text-[10px] font-medium ${
                              done ? "bg-[#7BD389]/20 text-[#9FE4AA]" : "bg-[#071A2C] text-[#6E8CA3]"
                            }`}
                          >
                            {st.label}
                          </div>
                        );
                      })}
                    </div>

                    <p className="text-xs text-[#B7CEDA]">
                      {r.crop_name ? `${r.crop_name} · ` : ""}
                      {r.requested_volume_mcm
                        ? `Requested ~${fmt.format(r.requested_volume_mcm * 1e6)} m³ (~${fmt.format((r.requested_volume_mcm * 1e6) / 10)} tankers)`
                        : r.request_type.replaceAll("_", " ")}
                    </p>

                    {r.info_requested_prompt && r.status === "needs_more_info" ? (
                      <div className="flex items-start gap-2 rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/10 p-2.5 text-xs text-[#FFD89A]">
                        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                        <span>{r.info_requested_prompt}</span>
                      </div>
                    ) : null}

                    {r.outcome_reason ? (
                      <p className="rounded-lg bg-[#071A2C] p-2.5 text-xs text-[#7BD389]">{r.outcome_reason}</p>
                    ) : r.review_notes ? (
                      <p className="text-xs text-[#A5BED0]">Officer note: {r.review_notes}</p>
                    ) : null}

                    <div className="flex flex-wrap gap-2 pt-1">
                      {canReplyOrEdit ? (
                        <Link
                          href={`/farmer/request?edit=${encodeURIComponent(r.id)}`}
                          className="inline-flex min-h-[42px] items-center rounded-lg bg-[#FFB454] px-3 text-xs font-bold text-[#04121F]"
                        >
                          {r.status === "needs_more_info" ? t("requestFlow.replyInfoBtn") : "Edit / Send Draft"}
                        </Link>
                      ) : null}
                      {canWithdraw ? (
                        <button
                          type="button"
                          disabled={withdrawingId === r.id}
                          onClick={() => void handleWithdraw(r.id)}
                          className="inline-flex min-h-[42px] items-center gap-1 rounded-lg border border-[#8FD6E8]/25 px-3 text-xs text-[#A5BED0] hover:text-[#FFB454]"
                        >
                          <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{t("requestFlow.withdrawBtn")}</span>
                        </button>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="q-farmer-card space-y-2.5 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#7BD389]">
              <FileCheck2 className="h-4 w-4" aria-hidden="true" />
              <span>{t("cards.mySoilTitle")}</span>
            </h2>
            <Link
              href="/farmer/notifications"
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-[#8FD6E8]/25 px-2.5 text-xs text-[#2DE2E6]"
            >
              <Bell className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {t("cards.noticesTitle")} ({bundle?.unread_notifications_count ?? 0})
              </span>
            </Link>
          </div>
          {!bundle?.soil_reports.length ? (
            <p className="text-xs text-[#9BB4C7]">No Soil Health Cards uploaded yet.</p>
          ) : (
            <div className="space-y-2">
              {bundle.soil_reports.map((sr) => (
                <div
                  key={sr.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#04121F] p-3 text-xs"
                >
                  <div>
                    <span className="font-mono-tech font-semibold text-[#2DE2E6]">{sr.reference_code}</span>
                    <p className="text-[11px] text-[#A5BED0]">
                      pH {String(sr.extracted_fields.ph ?? "—")} · {String(sr.extracted_fields.soil_texture ?? "Soil")}
                    </p>
                  </div>
                  <span className="rounded-full border border-[#7BD389]/40 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#9FE4AA]">
                    {sr.status.replaceAll("_", " ")}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </FarmerShell>
  );
}
