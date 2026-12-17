"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Droplets,
  MapPin,
  Radio,
  ShieldCheck,
  Wifi,
  WifiOff,
  Wrench,
} from "lucide-react";
import { useAdminPortal } from "@/components/admin/AdminPortalContext";
import { AdminLoadingSkeleton } from "@/components/admin/AdminUiPrimitives";
import { MapCanvas } from "@/components/map/MapCanvas";
import {
  apiClient,
  type AllocationFeedbackLoopResponse,
  type AquiferParameterItem,
  type AssistantAnalyticsResponse,
  type GroundwaterStationSeriesResponse,
  type GroundwaterStressThresholdItem,
  type GroundwaterTrendsResponse,
  type IoTDeviceListResponse,
  type LevelChangeSurfaceResponse,
  type RechargeEstimateResponse,
} from "@/lib/api/client";
import { GroundwaterAnalyticsCharts } from "./GroundwaterAnalyticsCharts";
import { DeviceDetailDrawer } from "./DeviceDetailDrawer";
import { QcReviewAndAlertsPanel } from "./QcReviewAndAlertsPanel";
import { RechargeAndParametersPanel } from "./RechargeAndParametersPanel";

type TabId = "fleet" | "analytics" | "qc" | "assistant";

export function AdminGroundwaterWorkspace() {
  const { user, scopeDistrictLgd, authChecked } = useAdminPortal();
  const t = useTranslations("iotGroundwater");
  const queryClient = useQueryClient();

  const effectiveDistrict = scopeDistrictLgd ?? 510;
  const [tab, setTab] = React.useState<TabId>("fleet");
  const [selectedDeviceId, setSelectedDeviceId] = React.useState<string | null>(null);
  const [selectedStationCode, setSelectedStationCode] = React.useState<string>("");
  const [interpMethod, setInterpMethod] = React.useState<"kriging" | "idw">("kriging");
  const [focusPoint, setFocusPoint] = React.useState<{ lon: number; lat: number; zoom?: number; nonce: number } | null>(null);

  const canWrite = user?.role === "water_admin" || user?.role === "super_admin";
  const canReviewQc = canWrite || user?.role === "analyst";

  const devicesQuery = useQuery<IoTDeviceListResponse>({
    queryKey: ["iot-devices", scopeDistrictLgd],
    queryFn: () => apiClient.listDevices({ district_lgd: scopeDistrictLgd ?? undefined }),
    enabled: authChecked && Boolean(user),
  });

  const trendsQuery = useQuery<GroundwaterTrendsResponse>({
    queryKey: ["gw-trends", effectiveDistrict],
    queryFn: () => apiClient.getGwTrends(effectiveDistrict),
    enabled: authChecked && Boolean(user),
  });

  const surfaceQuery = useQuery<LevelChangeSurfaceResponse>({
    queryKey: ["gw-surface", effectiveDistrict, interpMethod],
    queryFn: () => apiClient.getGwLevelChangeMap(effectiveDistrict, interpMethod),
    enabled: authChecked && Boolean(user),
  });

  const rechargeQuery = useQuery<RechargeEstimateResponse>({
    queryKey: ["gw-recharge", effectiveDistrict],
    queryFn: () => apiClient.getGwRechargeEstimate(effectiveDistrict),
    enabled: authChecked && Boolean(user),
  });

  const feedbackLoopQuery = useQuery<AllocationFeedbackLoopResponse>({
    queryKey: ["gw-feedback-loop", effectiveDistrict],
    queryFn: () => apiClient.getGwFeedbackLoop(effectiveDistrict),
    enabled: authChecked && Boolean(user),
  });

  const paramsQuery = useQuery<AquiferParameterItem[]>({
    queryKey: ["gw-aq-params", effectiveDistrict],
    queryFn: () => apiClient.listAqParams(effectiveDistrict),
    enabled: authChecked && Boolean(user),
  });

  const thresholdsQuery = useQuery<GroundwaterStressThresholdItem[]>({
    queryKey: ["gw-thresholds"],
    queryFn: () => apiClient.listGwThresholds(),
    enabled: authChecked && Boolean(user),
  });

  const assistantStatsQuery = useQuery<AssistantAnalyticsResponse>({
    queryKey: ["assistant-analytics"],
    queryFn: () => apiClient.getAssistantAnalytics(),
    enabled: authChecked && Boolean(user),
  });

  const activeStationCode =
    selectedStationCode || trendsQuery.data?.stations[0]?.station_code || "";

  const stationSeriesQuery = useQuery<GroundwaterStationSeriesResponse>({
    queryKey: ["gw-station-series", activeStationCode],
    queryFn: () => apiClient.getGwStationSeries(activeStationCode, 240),
    enabled: authChecked && Boolean(user) && Boolean(activeStationCode),
  });

  const refreshAll = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["iot-devices"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-trends"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-surface"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-recharge"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-feedback-loop"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-aq-params"] });
    void queryClient.invalidateQueries({ queryKey: ["gw-station-series"] });
    void queryClient.invalidateQueries({ queryKey: ["assistant-analytics"] });
  }, [queryClient]);

  const gwGridGeoJson = React.useMemo<GeoJSON.FeatureCollection | null>(() => {
    const pts = surfaceQuery.data?.grid_points || [];
    if (pts.length === 0) return null;
    return {
      type: "FeatureCollection",
      features: pts.map((gp, idx) => ({
        type: "Feature",
        id: idx,
        geometry: { type: "Point", coordinates: [gp.lon, gp.lat] },
        properties: {
          change_m: gp.predicted_change_m,
          std_error_m: gp.std_error_m,
        },
      })),
    };
  }, [surfaceQuery.data]);

  if (!authChecked || devicesQuery.isLoading) {
    return <AdminLoadingSkeleton rows={6} />;
  }

  const health = devicesQuery.data?.health_summary || { online: 0, silent: 0, faulty: 0, maintenance: 0 };

  return (
    <div className="space-y-4">
      {/* Header & Honest Safety Disclosure */}
      <div className="q-panel rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4 backdrop-blur-xl">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-full border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-[0.14em] text-[#2DE2E6]">
                <Radio className="h-3 w-3" /> IoT + Hydrogeology
              </span>
              <span className="rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-[0.12em] text-[#FFB454]">
                Demo data · Validated QC Only
              </span>
            </div>
            <h1 className="mt-1.5 font-display text-2xl text-[#ECF6FA]">{t("pageTitle")}</h1>
            <p className="mt-0.5 max-w-3xl text-xs text-[#9BB4C7]">{t("pageSubtitle")}</p>
          </div>
          <div className="rounded-lg border border-[#FFB454]/30 bg-[#FFB454]/10 px-3 py-2 text-[11px] text-[#ECF6FA] max-w-md">
            <ShieldCheck className="mr-1.5 inline h-3.5 w-3.5 text-[#FFB454]" />
            {t("safetyBanner")}
          </div>
        </div>

        {/* Network Health Cards (Icon + Label + Color) */}
        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-xl border border-[#7BD389]/25 bg-[#04121F]/70 p-3">
            <div className="flex items-center gap-1.5 text-xs text-[#7BD389]">
              <Wifi className="h-3.5 w-3.5" /> {t("online")}
            </div>
            <div className="mt-1 font-mono-tech text-xl font-semibold text-[#ECF6FA]">{health.online ?? 0}</div>
          </div>
          <div className="rounded-xl border border-[#FFB454]/25 bg-[#04121F]/70 p-3">
            <div className="flex items-center gap-1.5 text-xs text-[#FFB454]">
              <WifiOff className="h-3.5 w-3.5" /> {t("silent")}
            </div>
            <div className="mt-1 font-mono-tech text-xl font-semibold text-[#ECF6FA]">{health.silent ?? 0}</div>
          </div>
          <div className="rounded-xl border border-[#FF6B6B]/25 bg-[#04121F]/70 p-3">
            <div className="flex items-center gap-1.5 text-xs text-[#FF6B6B]">
              <AlertTriangle className="h-3.5 w-3.5" /> {t("faulty")}
            </div>
            <div className="mt-1 font-mono-tech text-xl font-semibold text-[#ECF6FA]">{health.faulty ?? 0}</div>
          </div>
          <div className="rounded-xl border border-[#2DE2E6]/25 bg-[#04121F]/70 p-3">
            <div className="flex items-center gap-1.5 text-xs text-[#2DE2E6]">
              <Wrench className="h-3.5 w-3.5" /> {t("maintenance")}
            </div>
            <div className="mt-1 font-mono-tech text-xl font-semibold text-[#ECF6FA]">{health.maintenance ?? 0}</div>
          </div>
        </div>

        {/* Workspace Tabs */}
        <div className="mt-4 flex flex-wrap gap-1.5 border-t border-[#8FD6E8]/15 pt-3">
          {(
            [
              ["fleet", t("tabs.fleetMap"), MapPin],
              ["analytics", t("tabs.analytics"), Droplets],
              ["qc", t("tabs.qcAlerts"), Activity],
              ["assistant", t("tabs.assistantStats"), Bot],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                tab === id
                  ? "border-[#2DE2E6]/50 bg-[#2DE2E6]/15 text-[#2DE2E6]"
                  : "border-[#8FD6E8]/15 bg-[#04121F]/60 text-[#9BB4C7] hover:text-[#ECF6FA]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" /> {label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab 1: Sensor Map + Device Fleet Table */}
      {tab === "fleet" ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-7 overflow-hidden rounded-2xl border border-[#8FD6E8]/20">
            <MapCanvas
              mode="admin"
              hideRegionPanel
              enabledLayers={["boundaries", "rivers", "reservoirs", "sensors"]}
              sensorGeoJson={devicesQuery.data?.geojson ?? null}
              groundwaterGridGeoJson={gwGridGeoJson}
              focusPoint={focusPoint}
              className="!h-[500px]"
              onSensorClick={(props) => {
                const id = String(props.id || props.device_code || "");
                if (id) setSelectedDeviceId(id);
              }}
            />
          </div>

          <div className="lg:col-span-5 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-3.5">
            <div className="mb-2.5 flex items-center justify-between">
              <h2 className="font-display text-base text-[#ECF6FA]">
                Telemetry Nodes ({devicesQuery.data?.total ?? 0})
              </h2>
              <span className="font-mono-tech text-[10px] text-[#9BB4C7]">Click node to inspect</span>
            </div>
            <div className="max-h-[440px] space-y-2 overflow-y-auto pr-1 text-xs">
              {(devicesQuery.data?.devices || []).map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => {
                    setSelectedDeviceId(d.id);
                    if (d.longitude && d.latitude) {
                      setFocusPoint({ lon: d.longitude, lat: d.latitude, zoom: 11.2, nonce: Date.now() });
                    }
                  }}
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-2.5 text-left transition hover:border-[#2DE2E6]/45"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[#ECF6FA]">{d.name}</div>
                    <div className="mt-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                      {d.device_code} · {d.device_type_code} ·{" "}
                      {d.latest_value !== null && d.latest_value !== undefined
                        ? `${d.latest_value} ${d.latest_unit || ""}`
                        : "no reading"}
                    </div>
                  </div>
                  <span
                    className={`shrink-0 inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono-tech text-[10px] uppercase ${
                      d.status === "active"
                        ? "bg-[#7BD389]/15 text-[#7BD389]"
                        : d.status === "faulty"
                        ? "bg-[#FF6B6B]/15 text-[#FF6B6B]"
                        : "bg-[#FFB454]/15 text-[#FFB454]"
                    }`}
                  >
                    {d.status === "active" ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : (
                      <AlertTriangle className="h-3 w-3" />
                    )}
                    {d.status}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      {/* Tab 2: Hydrogeology D3 Charts, Recharge Estimate & Feedback Loop */}
      {tab === "analytics" ? (
        <div className="space-y-4">
          <div className="rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-medium text-[#9BB4C7]">Select Monitoring Piezometer:</div>
              <div className="flex flex-wrap gap-1.5">
                {(trendsQuery.data?.stations || []).map((st) => (
                  <button
                    key={st.station_code}
                    type="button"
                    onClick={() => setSelectedStationCode(st.station_code)}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                      activeStationCode === st.station_code
                        ? "border-[#2DE2E6]/50 bg-[#2DE2E6]/15 text-[#2DE2E6]"
                        : "border-[#8FD6E8]/15 bg-[#04121F]/70 text-[#9BB4C7]"
                    }`}
                  >
                    {st.station_code} ({st.direction})
                  </button>
                ))}
              </div>
            </div>

            {stationSeriesQuery.data ? (
              <GroundwaterAnalyticsCharts station={stationSeriesQuery.data} />
            ) : (
              <p className="text-xs text-[#9BB4C7]">Select a piezometer station to view D3 charts.</p>
            )}
          </div>

          <RechargeAndParametersPanel
            districtLgd={effectiveDistrict}
            canEditParams={canWrite}
            trends={trendsQuery.data ?? null}
            surface={surfaceQuery.data ?? null}
            interpMethod={interpMethod}
            onChangeInterpMethod={setInterpMethod}
            recharge={rechargeQuery.data ?? null}
            feedbackLoop={feedbackLoopQuery.data ?? null}
            paramsList={paramsQuery.data ?? []}
            thresholds={thresholdsQuery.data ?? []}
            onRefresh={refreshAll}
          />
        </div>
      ) : null}

      {/* Tab 3: QC Queue, Alerts & Data Export */}
      {tab === "qc" ? <QcReviewAndAlertsPanel canReviewQc={canReviewQc} onChanged={refreshAll} /> : null}

      {/* Tab 4: Anonymized Multilingual Assistant Analytics */}
      {tab === "assistant" ? (
        <div className="rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#8FD6E8]/15 pb-3">
            <div>
              <h2 className="font-display text-lg text-[#ECF6FA]">Multilingual Assistant Observability (Anonymized)</h2>
              <p className="text-[#9BB4C7]">Zero personal farmer names or raw voice audio stored. Aggregated counts only.</p>
            </div>
            <span className="rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase text-[#FFB454]">
              {assistantStatsQuery.data?.status_badge || "demo_validated_only"}
            </span>
          </div>

          {assistantStatsQuery.data ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="text-[#9BB4C7]">Total Turns</div>
                <div className="mt-1 font-mono-tech text-xl text-[#ECF6FA]">{assistantStatsQuery.data.total_turns}</div>
              </div>
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="text-[#9BB4C7]">Grounding Pass Rate</div>
                <div className="mt-1 font-mono-tech text-xl text-[#7BD389]">
                  {assistantStatsQuery.data.grounding_pass_rate_pct}%
                </div>
              </div>
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="text-[#9BB4C7]">Fallback Rate</div>
                <div className="mt-1 font-mono-tech text-xl text-[#FFB454]">
                  {assistantStatsQuery.data.fallback_rate_pct}%
                </div>
              </div>
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="text-[#9BB4C7]">Median Latency</div>
                <div className="mt-1 font-mono-tech text-xl text-[#2DE2E6]">
                  {assistantStatsQuery.data.median_latency_ms} ms
                </div>
              </div>
            </div>
          ) : null}

          {assistantStatsQuery.data ? (
            <div className="mt-4 grid gap-3 md:grid-cols-2">
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="mb-1.5 font-medium text-[#ECF6FA]">Languages & Topics Used</div>
                <div className="text-[#9BB4C7]">
                  Languages: {Object.entries(assistantStatsQuery.data.languages_used).map(([k, v]) => `${k.toUpperCase()}: ${v}`).join(" · ") || "—"}
                </div>
                <div className="mt-2 space-y-1">
                  {assistantStatsQuery.data.top_topics.map((tp) => (
                    <div key={tp.topic} className="flex justify-between">
                      <span className="text-[#ECF6FA]">{tp.topic}</span>
                      <span className="font-mono-tech text-[#2DE2E6]">{tp.count}</span>
                    </div>
                  ))}
                </div>
              </div>
              <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
                <div className="mb-1.5 font-medium text-[#ECF6FA]">Recent Anonymous Feedback</div>
                {assistantStatsQuery.data.recent_feedback_anonymous.length === 0 ? (
                  <p className="text-[#9BB4C7]">No anonymous ratings submitted yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {assistantStatsQuery.data.recent_feedback_anonymous.map((fb, idx) => (
                      <div key={idx} className="rounded border border-[#8FD6E8]/10 px-2 py-1">
                        <span className="font-mono-tech text-[#2DE2E6]">{fb.locale}</span> · {fb.intent} ·{" "}
                        <strong>{fb.rating}</strong>
                        {fb.comment ? ` — ${fb.comment}` : ""}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      <DeviceDetailDrawer
        deviceId={selectedDeviceId}
        canWrite={canWrite}
        onClose={() => setSelectedDeviceId(null)}
        onChanged={refreshAll}
      />
    </div>
  );
}
