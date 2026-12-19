"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  Activity,
  AlertTriangle,
  Cpu,
  Database,
  Droplets,
  Layers,
  Leaf,
  Map as MapIcon,
} from "lucide-react";
import { MapCanvas } from "@/components/map/MapCanvas";
import { GlassPanel } from "@/components/ui/glass-panel";
import { PortalNavBar } from "@/components/portal/PortalNavBar";
import { VillageDemandDetailPanel } from "@/components/demand/VillageDemandDetailPanel";
import { MLRegistryPanel, StressMapPanel } from "@/components/demand/StressAndModelsPanels";
import { CropEditorPanel, DataHealthPanel } from "@/components/demand/CropEditorAndHealthPanels";
import {
  ApiError,
  apiClient,
  type AuthUserSummary,
  type CropReferenceItem,
  type DataHealthResponse,
  type MLModelRegistryResponse,
  type RegionDemandSummaryResponse,
  type RegionStressSummaryResponse,
  type RegionSummary,
  type VillageDemandResponse,
} from "@/lib/api";

type DemandTab = "dashboard" | "village" | "stress" | "models" | "crops" | "health";

export function AdminDemandWorkspace() {
  const t = useTranslations("demandUi");
  const portalT = useTranslations("portal");
  const router = useRouter();
  const locale = useLocale();
  const fmt = React.useMemo(() => new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }), [locale]);

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [districts, setDistricts] = React.useState<RegionSummary[]>([]);
  const [districtLgd, setDistrictLgd] = React.useState<number>(510);
  const [season, setSeason] = React.useState<"kharif" | "rabi" | "zaid">("kharif");
  const [scenario, setScenario] = React.useState<"dry" | "normal" | "wet">("normal");
  const [groupBy, setGroupBy] = React.useState<"mandal" | "district" | "command_area">("mandal");
  const [choroplethMetric, setChoroplethMetric] = React.useState<"demand_per_ha" | "total_demand">(
    "demand_per_ha"
  );
  const [tab, setTab] = React.useState<DemandTab>("dashboard");

  const [summary, setSummary] = React.useState<RegionDemandSummaryResponse | null>(null);
  const [stressSummary, setStressSummary] = React.useState<RegionStressSummaryResponse | null>(null);
  const [villageDetail, setVillageDetail] = React.useState<VillageDemandResponse | null>(null);
  const [crops, setCrops] = React.useState<CropReferenceItem[]>([]);
  const [modelsRegistry, setModelsRegistry] = React.useState<MLModelRegistryResponse | null>(null);
  const [dataHealth, setDataHealth] = React.useState<DataHealthResponse | null>(null);

  const [loading, setLoading] = React.useState(true);
  const [loadingVillage, setLoadingVillage] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const loadAll = React.useCallback(
    async (distCode: number, curSeason: "kharif" | "rabi" | "zaid", curScenario: "dry" | "normal" | "wet", curGroup: "mandal" | "district" | "command_area") => {
      setError(null);
      try {
        const me = await apiClient.getMe();
        if (me.role === "farmer") {
          router.replace("/farmer");
          return;
        }
        setUser(me);
        const effDist = me.district_scopes?.[0] ?? distCode;
        setDistrictLgd(effDist);

        const [distRes, sumRes, strRes, cropRes, modRes, healthRes] = await Promise.all([
          apiClient.listDistricts().catch(() => ({ items: [], total: 0, scoped: false })),
          apiClient.getRegionDemandSummary(effDist, {
            season: curSeason,
            scenario: curScenario,
            group_by: curGroup,
            year: 2025,
          }).catch(() => null),
          apiClient.getRegionStressSummary(effDist, curSeason, 2025).catch(() => null),
          apiClient.listCrops().catch(() => []),
          apiClient.listMlModels().catch(() => null),
          apiClient.getDataHealth().catch(() => null),
        ]);

        setDistricts(distRes.items);
        setSummary(sumRes);
        setStressSummary(strRes);
        setCrops(cropRes);
        setModelsRegistry(modRes);
        setDataHealth(healthRes);

        if (sumRes && sumRes.villages.length > 0 && !villageDetail) {
          const firstCode = sumRes.villages[0].village_lgd_code;
          const vRes = await apiClient.getVillageDemand(firstCode, {
            season: curSeason,
            scenario: curScenario,
            period_type: "weekly",
            year: 2025,
          }).catch(() => null);
          setVillageDetail(vRes);
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?next=/admin/demand");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load crop demand workspace.");
      } finally {
        setLoading(false);
      }
    },
    [router, villageDetail]
  );

  React.useEffect(() => {
    void loadAll(districtLgd, season, scenario, groupBy);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [districtLgd, season, scenario, groupBy]);

  async function handleSelectVillage(vLgd: number) {
    setTab("village");
    setLoadingVillage(true);
    try {
      const res = await apiClient.getVillageDemand(vLgd, {
        season,
        scenario,
        period_type: "weekly",
        year: 2025,
      });
      setVillageDetail(res);
    } catch (ex) {
      setError(ex instanceof Error ? ex.message : "Could not load village detail.");
    } finally {
      setLoadingVillage(false);
    }
  }

  const canEditCrops = user?.role === "super_admin" || user?.role === "water_admin";
  const canActivateModels = user?.role === "analyst" || user?.role === "water_admin";
  const canRecompute =
    user?.role === "super_admin" || user?.role === "water_admin" || user?.role === "analyst";

  const tabs: { id: DemandTab; label: string; icon: React.ReactNode }[] = [
    { id: "dashboard", label: t("tabs.dashboard"), icon: <MapIcon className="h-3.5 w-3.5" /> },
    { id: "village", label: t("tabs.village"), icon: <Droplets className="h-3.5 w-3.5" /> },
    { id: "stress", label: t("tabs.stress"), icon: <Activity className="h-3.5 w-3.5" /> },
    { id: "models", label: t("tabs.models"), icon: <Cpu className="h-3.5 w-3.5" /> },
    { id: "crops", label: t("tabs.crops"), icon: <Leaf className="h-3.5 w-3.5" /> },
    { id: "health", label: t("tabs.health"), icon: <Database className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <div className="noise-overlay pointer-events-none fixed inset-0" />
      <PortalNavBar user={user} portalKind="admin" />

      <main className="relative z-10 mx-auto max-w-[88rem] space-y-6 px-5 py-8 sm:px-8 lg:px-10">
        {/* Header & Global Controls */}
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#8FD6E8]/15 pb-6">
          <div>
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.22em] text-[#2DE2E6]">
              {t("eyebrow")}
            </p>
            <h1 className="mt-2 font-display text-3xl text-[#ECF6FA] sm:text-4xl">{t("title")}</h1>
            <p className="mt-1.5 max-w-2xl text-sm text-[#A5BED0]">{t("subtitle")}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            <select
              aria-label="District scope"
              value={districtLgd}
              onChange={(e) => setDistrictLgd(Number(e.target.value))}
              className="rounded-md border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-[#ECF6FA]"
            >
              {districts.length === 0 ? <option value={510}>Krishna (LGD 510)</option> : null}
              {districts.map((d) => (
                <option key={d.lgd_code} value={d.lgd_code}>
                  {d.name_en} (LGD {d.lgd_code})
                </option>
              ))}
            </select>

            <select
              aria-label={t("seasonLabel")}
              value={season}
              onChange={(e) => setSeason(e.target.value as "kharif" | "rabi" | "zaid")}
              className="rounded-md border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-[#ECF6FA]"
            >
              <option value="kharif">Kharif 2025</option>
              <option value="rabi">Rabi 2025</option>
              <option value="zaid">Zaid 2025</option>
            </select>

            <div className="inline-flex rounded-md border border-[#8FD6E8]/25 bg-[#071A2C] p-0.5">
              {(["dry", "normal", "wet"] as const).map((sc) => (
                <button
                  key={sc}
                  type="button"
                  onClick={() => setScenario(sc)}
                  className={`rounded px-2.5 py-1 font-mono-tech text-[11px] transition-colors ${
                    scenario === sc
                      ? "bg-[#2DE2E6]/20 text-[#2DE2E6]"
                      : "text-[#9BB4C7] hover:text-[#ECF6FA]"
                  }`}
                >
                  {t(`scenarios.${sc}`)}
                </button>
              ))}
            </div>

            <select
              aria-label={t("groupByLabel")}
              value={groupBy}
              onChange={(e) => setGroupBy(e.target.value as "mandal" | "district" | "command_area")}
              className="rounded-md border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-[#ECF6FA]"
            >
              <option value="mandal">Group: Mandal</option>
              <option value="command_area">Group: Command Area</option>
              <option value="district">Group: District</option>
            </select>
          </div>
        </div>

        {/* Demo Provenance Banner */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/10 px-4 py-2.5 text-xs text-[#FFD18C]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("demoBanner")}</span>
          </div>
          <span className="rounded border border-[#FFB454]/50 px-2 py-0.5 font-mono-tech text-[10px]">
            {portalT("demoBadge")}
          </span>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-3">
          {tabs.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-xs font-medium transition-colors ${
                tab === item.id
                  ? "border border-[#2DE2E6]/50 bg-[#2DE2E6]/15 text-[#2DE2E6]"
                  : "border border-transparent bg-[#071A2C]/65 text-[#A5BED0] hover:border-[#8FD6E8]/25 hover:text-[#ECF6FA]"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </div>

        {error ? (
          <div role="alert" className="rounded-md border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
            {error}
          </div>
        ) : null}

        {loading ? (
          <GlassPanel className="p-10 text-sm text-[#9BB4C7]">Loading demand workspace...</GlassPanel>
        ) : null}

        {!loading && tab === "dashboard" && summary ? (
          <div className="space-y-6">
            {/* Summary KPIs */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <GlassPanel className="p-4">
                <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Total Irrigated Area</p>
                <p className="mt-1 font-display text-2xl text-[#ECF6FA]">
                  {fmt.format(summary.total_area_ha)} <span className="text-xs">ha</span>
                </p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">{summary.villages.length} villages modeled</p>
              </GlassPanel>
              <GlassPanel className="p-4">
                <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">At-Field Demand (FAO-56)</p>
                <p className="mt-1 font-display text-2xl text-[#7BD389]">
                  {fmt.format(summary.total_field_demand_m3)} <span className="text-xs">m³</span>
                </p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">Seasonal crop field requirement</p>
              </GlassPanel>
              <GlassPanel className="p-4">
                <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">At-Source Delivery Required</p>
                <p className="mt-1 font-display text-2xl text-[#2DE2E6]">
                  {fmt.format(summary.total_at_source_demand_m3)} <span className="text-xs">m³</span>
                </p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">Grossed up by canal conveyance path losses</p>
              </GlassPanel>
              <GlassPanel className="p-4">
                <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Protected Non-Ag Reserves</p>
                <p className="mt-1 font-display text-2xl text-[#FFB454]">
                  {fmt.format(summary.total_non_ag_reserve_m3)} <span className="text-xs">m³</span>
                </p>
                <p className="mt-1 text-[11px] text-[#9BB4C7]">Priority class: Drinking, livestock & ind.</p>
              </GlassPanel>
            </div>

            <div className="grid gap-6 lg:grid-cols-12">
              <div className="lg:col-span-7 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="flex items-center gap-1.5 font-mono-tech uppercase text-[#9BB4C7]">
                    <Layers className="h-3.5 w-3.5 text-[#2DE2E6]" />
                    <span>Choropleth Metric</span>
                  </span>
                  <div className="inline-flex rounded border border-[#8FD6E8]/25 bg-[#071A2C] p-0.5">
                    <button
                      type="button"
                      onClick={() => setChoroplethMetric("demand_per_ha")}
                      className={`rounded px-2.5 py-1 font-mono-tech text-[11px] ${
                        choroplethMetric === "demand_per_ha" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7]"
                      }`}
                    >
                      {t("choroplethPerHa")}
                    </button>
                    <button
                      type="button"
                      onClick={() => setChoroplethMetric("total_demand")}
                      className={`rounded px-2.5 py-1 font-mono-tech text-[11px] ${
                        choroplethMetric === "total_demand" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7]"
                      }`}
                    >
                      {t("choroplethTotal")}
                    </button>
                  </div>
                </div>
                <div className="relative h-[520px] overflow-hidden rounded-xl border border-[#8FD6E8]/20">
                  <MapCanvas
                    mode="admin"
                    className="!h-full"
                    hideRegionPanel
                    initialRegion={{ level: "district", lgdCode: districtLgd }}
                    enabledLayers={["boundaries", "rivers", "reservoirs", "cropDemand"]}
                    choroplethGeoJson={summary.choropleth_geojson as unknown as GeoJSON.FeatureCollection}
                    choroplethMode={choroplethMetric}
                    onDemandPointClick={(vLgd) => void handleSelectVillage(vLgd)}
                  />
                  {summary.villages.length === 0 ? (
                    <div className="pointer-events-none absolute inset-x-4 bottom-4 z-30 rounded-lg border border-[#FFB454]/45 bg-[#04121F]/92 px-3.5 py-2.5 text-xs text-[#FFB454]">
                      No village crop demand computed for {season} 2025 yet. Switch to Kharif 2025 or run Recompute.
                    </div>
                  ) : null}
                </div>
              </div>

              <GlassPanel className="flex h-[560px] flex-col overflow-hidden p-4 lg:col-span-5">
                <h3 className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#2DE2E6]">
                  Grouped Summary ({groupBy}) & Ranked Villages
                </h3>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  {summary.groups.slice(0, 6).map((g) => (
                    <div
                      key={g.group_key}
                      className="rounded border border-[#8FD6E8]/18 bg-[#04121F]/70 px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="font-medium text-[#ECF6FA]">{g.group_label}</span>{" "}
                      <span className="font-mono-tech text-[#2DE2E6]">
                        {fmt.format(g.total_demand_m3)} m³
                      </span>
                    </div>
                  ))}
                </div>
                <div className="mt-3 flex-1 overflow-y-auto pr-1">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                      <tr>
                        <th className="py-2 pr-2">Village</th>
                        <th className="py-2 pr-2">Reach</th>
                        <th className="py-2 pr-2">m³/ha</th>
                        <th className="py-2 text-right">At-Source m³</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#8FD6E8]/10">
                      {summary.villages.map((v) => (
                        <tr
                          key={v.village_lgd_code}
                          onClick={() => void handleSelectVillage(v.village_lgd_code)}
                          className="cursor-pointer hover:bg-[#0B243B]/60"
                        >
                          <td className="py-2 pr-2">
                            <p className="font-medium text-[#ECF6FA]">{v.village_name_en}</p>
                            <p className="font-mono-tech text-[10px] text-[#9BB4C7]">
                              {v.mandal_name_en ?? v.village_lgd_code} · {v.total_area_ha} ha
                            </p>
                          </td>
                          <td className="py-2 pr-2">
                            <span
                              className={`rounded px-1.5 py-0.5 font-mono-tech text-[10px] uppercase ${
                                v.reach_position === "tail"
                                  ? "border border-[#FFB454]/50 bg-[#FFB454]/15 text-[#FFB454]"
                                  : v.reach_position === "head"
                                  ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                                  : "bg-[#7BD389]/15 text-[#7BD389]"
                              }`}
                            >
                              {v.reach_position ?? "-"}
                            </span>
                          </td>
                          <td className="py-2 pr-2 font-mono-tech">{fmt.format(v.demand_per_ha_m3)}</td>
                          <td className="py-2 text-right font-mono-tech text-[#2DE2E6]">
                            {fmt.format(v.at_source_demand_m3)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassPanel>
            </div>
          </div>
        ) : null}

        {!loading && tab === "village" ? (
          <VillageDemandDetailPanel detail={villageDetail} loading={loadingVillage} />
        ) : null}

        {!loading && tab === "stress" ? (
          <StressMapPanel
            stressSummary={stressSummary}
            onSelectVillage={(vLgd) => void handleSelectVillage(vLgd)}
          />
        ) : null}

        {!loading && tab === "models" ? (
          <MLRegistryPanel
            registry={modelsRegistry}
            canActivate={canActivateModels}
            onRefresh={() => loadAll(districtLgd, season, scenario, groupBy)}
          />
        ) : null}

        {!loading && tab === "crops" ? (
          <CropEditorPanel
            crops={crops}
            canEdit={canEditCrops}
            onRefresh={() => loadAll(districtLgd, season, scenario, groupBy)}
          />
        ) : null}

        {!loading && tab === "health" ? (
          <DataHealthPanel
            health={dataHealth}
            season={season}
            districtLgd={districtLgd}
            canRecompute={canRecompute}
            onCompleted={() => loadAll(districtLgd, season, scenario, groupBy)}
          />
        ) : null}
      </main>
    </div>
  );
}
