"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  Droplets,
  GitBranch,
  Map as MapIcon,
  Network,
  Save,
  Scale,
  ShieldCheck,
  X,
} from "lucide-react";
import { MapCanvas } from "@/components/map/MapCanvas";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { PortalNavBar } from "@/components/portal/PortalNavBar";
import {
  NetworkSchematicFlow,
  type SelectedSchematicEntity,
} from "@/components/network/NetworkSchematicFlow";
import { ReservoirPanel } from "@/components/network/ReservoirPanel";
import { InterBasinLinkPanel } from "@/components/network/InterBasinLinkPanel";
import { ConstraintEditorPanel } from "@/components/network/ConstraintEditorPanel";
import { ValidationReportPanel } from "@/components/network/ValidationReportPanel";
import {
  ApiError,
  apiClient,
  type AuthUserSummary,
  type HeadTailResponse,
  type NetworkEdgeUpdate,
  type NetworkGraphResponse,
  type RegionSummary,
  type ValidationReportResponse,
  type VillageSourceSummaryResponse,
} from "@/lib/api";

type NetworkTab =
  | "map"
  | "schematic"
  | "reservoirs"
  | "link"
  | "constraints"
  | "validation";

export function AdminNetworkWorkspace() {
  const t = useTranslations("networkUi");
  const portalT = useTranslations("portal");
  const router = useRouter();

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [districts, setDistricts] = React.useState<RegionSummary[]>([]);
  const [selectedDistrictLgd, setSelectedDistrictLgd] = React.useState<number | "">("");
  const [tab, setTab] = React.useState<NetworkTab>("map");

  const [graph, setGraph] = React.useState<NetworkGraphResponse | null>(null);
  const [validation, setValidation] = React.useState<ValidationReportResponse | null>(null);
  const [headTail, setHeadTail] = React.useState<HeadTailResponse | null>(null);
  const [villageTrace, setVillageTrace] = React.useState<VillageSourceSummaryResponse | null>(null);
  const [highlightedPathsGeoJson, setHighlightedPathsGeoJson] =
    React.useState<GeoJSON.FeatureCollection | null>(null);
  const [focusPoint, setFocusPoint] = React.useState<{
    lon: number;
    lat: number;
    zoom?: number;
    nonce: number;
  } | null>(null);

  const [selectedEntity, setSelectedEntity] =
    React.useState<SelectedSchematicEntity | null>(null);
  const [edgeCapEdit, setEdgeCapEdit] = React.useState<string>("");
  const [edgeLossEdit, setEdgeLossEdit] = React.useState<string>("");
  const [edgeLiningEdit, setEdgeLiningEdit] = React.useState<string>("unknown");

  const [villageSearch, setVillageSearch] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  const loadData = React.useCallback(
    async (distOverride?: number) => {
      setError(null);
      try {
        const me = await apiClient.getMe();
        if (me.role === "farmer") {
          router.replace("/farmer");
          return;
        }
        setUser(me);

        const distList = await apiClient.listDistricts();
        setDistricts(distList.items);

        const activeDist =
          distOverride !== undefined
            ? distOverride
            : selectedDistrictLgd !== ""
              ? Number(selectedDistrictLgd)
              : me.district_scopes?.[0] ?? undefined;

        if (activeDist !== undefined && selectedDistrictLgd === "") {
          setSelectedDistrictLgd(activeDist);
        }

        const [graphRes, valRes, htRes] = await Promise.all([
          apiClient.getNetworkGraph({ district_lgd: activeDist }),
          apiClient.getNetworkValidation(activeDist),
          apiClient.getHeadTailClassification(activeDist),
        ]);
        setGraph(graphRes);
        setValidation(valRes);
        setHeadTail(htRes);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?next=/admin/network");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load water network.");
      } finally {
        setLoading(false);
      }
    },
    [router, selectedDistrictLgd]
  );

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const canWrite = user?.role === "water_admin" || user?.role === "super_admin";

  const handleSelectVillage = async (villageLgd: number) => {
    try {
      const trace = await apiClient.getVillageSources(villageLgd);
      setVillageTrace(trace);
      if (!graph) return;
      const edgeIds = new Set<string>();
      for (const s of trace.sources) {
        for (const eid of s.edge_ids_along_path) edgeIds.add(eid);
      }
      const edgeFeatures = (
        (graph.geojson as { features?: GeoJSON.Feature[] })?.features || []
      ).filter(
        (f) =>
          f.properties?.entityType === "edge" &&
          edgeIds.has(String(f.properties?.id || ""))
      );
      setHighlightedPathsGeoJson({
        type: "FeatureCollection",
        features: edgeFeatures,
      });

      const vNode = graph.nodes.find((n) => n.village_lgd_code === villageLgd);
      const coords = (vNode?.location as { coordinates?: [number, number] } | null)
        ?.coordinates;
      if (coords && coords.length >= 2) {
        setFocusPoint({
          lon: coords[0],
          lat: coords[1],
          zoom: 11.4,
          nonce: Date.now(),
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not trace village paths.");
    }
  };

  const handleOpenEntity = (entity: SelectedSchematicEntity) => {
    setSelectedEntity(entity);
    if (entity.kind === "edge" && entity.edge) {
      setEdgeCapEdit(String(entity.edge.capacity_cumecs ?? ""));
      setEdgeLossEdit(String(entity.edge.loss_coefficient ?? ""));
      setEdgeLiningEdit(entity.edge.lining_status || "unknown");
    }
  };

  const handleMapFeatureClick = (props: Record<string, unknown>) => {
    if (!graph) return;
    const entityType = String(props.entityType || "");
    const id = String(props.id || "");
    if (entityType === "node") {
      const node = graph.nodes.find((n) => n.id === id);
      if (node) {
        handleOpenEntity({ kind: "node", node });
        if (node.village_lgd_code) {
          void handleSelectVillage(node.village_lgd_code);
        }
      }
    } else if (entityType === "edge") {
      const edge = graph.edges.find((e) => e.id === id);
      if (edge) handleOpenEntity({ kind: "edge", edge });
    }
  };

  async function handleSaveEdgeEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedEntity?.edge) return;
    setError(null);
    try {
      await apiClient.updateNetworkEdge(selectedEntity.edge.id, {
        capacity_cumecs: edgeCapEdit ? Number(edgeCapEdit) : null,
        loss_coefficient: edgeLossEdit ? Number(edgeLossEdit) : null,
        lining_status: (edgeLiningEdit || "unknown") as NetworkEdgeUpdate["lining_status"],
      });
      setSelectedEntity(null);
      await loadData(
        selectedDistrictLgd !== "" ? Number(selectedDistrictLgd) : undefined
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Edge update failed.");
    }
  }

  const villageNodes = React.useMemo(() => {
    const items = (graph?.nodes ?? []).filter(
      (n) => n.node_type === "village_demand_point" && n.village_lgd_code !== null
    );
    if (!villageSearch.trim()) return items.slice(0, 60);
    const q = villageSearch.toLowerCase();
    return items
      .filter(
        (v) =>
          (v.name_en || "").toLowerCase().includes(q) ||
          String(v.village_lgd_code).includes(q)
      )
      .slice(0, 60);
  }, [graph?.nodes, villageSearch]);

  const tabItems: { id: NetworkTab; label: string; icon: typeof MapIcon }[] = [
    { id: "map", label: t("tabs.map"), icon: MapIcon },
    { id: "schematic", label: t("tabs.schematic"), icon: GitBranch },
    { id: "reservoirs", label: t("tabs.reservoirs"), icon: Droplets },
    { id: "link", label: t("tabs.link"), icon: Network },
    { id: "constraints", label: t("tabs.constraints"), icon: Scale },
    { id: "validation", label: t("tabs.validation"), icon: ShieldCheck },
  ];

  return (
    <div className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <div className="noise-overlay pointer-events-none fixed inset-0" />
      <PortalNavBar user={user} portalKind="admin" />

      <main className="relative z-10 mx-auto max-w-[92rem] space-y-6 px-4 py-8 sm:px-6 lg:px-10">
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#8FD6E8]/15 pb-5">
          <div>
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#2DE2E6]">
              {t("eyebrow")}
            </p>
            <h1 className="mt-2 font-display text-3xl text-[#ECF6FA] sm:text-4xl">
              {t("title")}
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-[#A5BED0]">{t("subtitle")}</p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="font-mono-tech text-[11px] uppercase text-[#9BB4C7]">
              {t("regionFilter")}:
            </label>
            <select
              value={selectedDistrictLgd}
              onChange={(e) => {
                const val = e.target.value ? Number(e.target.value) : "";
                setSelectedDistrictLgd(val);
                void loadData(val !== "" ? val : undefined);
              }}
              className="rounded-md border border-[#8FD6E8]/25 bg-[#071A2C] px-3 py-1.5 text-xs text-[#ECF6FA]"
            >
              {districts.length > 1 && !user?.district_scopes?.length ? (
                <option value="">{t("allLoadedDistricts")}</option>
              ) : null}
              {districts.map((d) => (
                <option key={d.lgd_code} value={d.lgd_code}>
                  {d.name_en} (LGD {d.lgd_code})
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Persistent Demo / Unverified Provenance Banners */}
        {graph?.has_demo_data ? (
          <div className="flex items-center gap-2.5 rounded-md border border-[#FFB454]/45 bg-[#FFB454]/10 px-4 py-2.5 text-xs text-[#FFD18C]">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("demoBanner")}</span>
          </div>
        ) : null}
        {graph?.has_unverified_data ? (
          <div className="flex items-center gap-2.5 rounded-md border border-[#FFB454]/40 bg-[#071A2C] px-4 py-2 text-xs text-[#FFD18C]">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("unverifiedBanner")}</span>
          </div>
        ) : null}

        {error ? (
          <div role="alert" className="rounded-md border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
            {error}
          </div>
        ) : null}

        {/* Workspace Tab Navigation */}
        <div className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-3">
          {tabItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-2 rounded-md border px-3.5 py-2 text-xs font-medium transition-colors ${
                  tab === item.id
                    ? "border-[#2DE2E6] bg-[#2DE2E6]/15 text-[#2DE2E6]"
                    : "border-[#8FD6E8]/18 bg-[#071A2C]/65 text-[#A5BED0] hover:text-[#ECF6FA]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>

        {loading || !graph ? (
          <GlassPanel className="p-8 text-sm text-[#9BB4C7]">
            Loading hydraulic network topology...
          </GlassPanel>
        ) : (
          <>
            {tab === "map" ? (
              <div className="grid gap-6 lg:grid-cols-12">
                <div className="space-y-3 lg:col-span-8">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#9BB4C7]">
                    <span>{t("liningLegend")}</span>
                    <span className="font-mono-tech text-[11px] text-[#2DE2E6]">
                      {graph.edges.length} reaches · {graph.outlets.length} outlets
                    </span>
                  </div>
                  <div className="h-[640px] w-full overflow-hidden rounded-xl border border-[#8FD6E8]/20">
                    <MapCanvas
                      mode="admin"
                      className="h-full"
                      enabledLayers={[
                        "boundaries",
                        "rivers",
                        "reservoirs",
                        "commandAreas",
                      ]}
                      networkGeoJson={
                        graph.geojson as unknown as GeoJSON.FeatureCollection
                      }
                      highlightedPathGeoJson={highlightedPathsGeoJson}
                      focusPoint={focusPoint}
                      onNetworkFeatureClick={handleMapFeatureClick}
                      hideRegionPanel
                    />
                  </div>
                </div>

                <div className="space-y-5 lg:col-span-4">
                  <GlassPanel className="space-y-4 p-5">
                    <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
                      {t("villagePathsHeading")}
                    </h2>
                    <input
                      type="text"
                      value={villageSearch}
                      onChange={(e) => setVillageSearch(e.target.value)}
                      placeholder="Filter villages by name or LGD..."
                      className="w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
                    />
                    <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                      {villageNodes.map((vn) => (
                        <button
                          key={vn.id}
                          type="button"
                          onClick={() =>
                            vn.village_lgd_code &&
                            void handleSelectVillage(vn.village_lgd_code)
                          }
                          className={`flex w-full items-center justify-between rounded border px-2.5 py-1.5 text-left text-xs transition-colors ${
                            villageTrace?.village_lgd_code === vn.village_lgd_code
                              ? "border-[#FFB454] bg-[#FFB454]/12 text-[#FFD18C]"
                              : "border-[#8FD6E8]/15 bg-[#04121F]/70 text-[#A5BED0] hover:border-[#2DE2E6]/50"
                          }`}
                        >
                          <span className="truncate">{vn.name_en || vn.node_code}</span>
                          <span className="ml-2 shrink-0 font-mono-tech text-[10px] uppercase">
                            {vn.reach_position || "-"} · {vn.village_lgd_code}
                          </span>
                        </button>
                      ))}
                    </div>

                    {villageTrace ? (
                      <div className="space-y-2.5 border-t border-[#8FD6E8]/15 pt-3 text-xs">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-[#ECF6FA]">
                            {villageTrace.village_name_en}
                          </span>
                          {villageTrace.has_demo_data ? (
                            <span className="rounded border border-[#FFB454]/40 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                              {portalT("demoBadge")}
                            </span>
                          ) : null}
                        </div>
                        <p className="text-[#A5BED0]">{villageTrace.summary_text}</p>
                        {villageTrace.sources.map((s, idx) => (
                          <div
                            key={`${s.source_code}-${idx}`}
                            className="rounded border border-[#8FD6E8]/18 bg-[#04121F] p-2.5"
                          >
                            <p className="font-medium text-[#2DE2E6]">
                              {s.source_name} → {s.canal_name}
                            </p>
                            <p className="mt-1 font-mono-tech text-[11px] text-[#ECF6FA]">
                              {t("cumulativeLoss")}: {(s.cumulative_loss * 100).toFixed(1)}% ·{" "}
                              {t("bottleneckCap")}: {s.bottleneck_capacity_m3s.toFixed(2)} m³/s
                            </p>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </GlassPanel>
                </div>
              </div>
            ) : null}

            {tab === "schematic" ? (
              <NetworkSchematicFlow
                nodes={graph.nodes}
                edges={graph.edges}
                onSelectEntity={handleOpenEntity}
              />
            ) : null}

            {tab === "reservoirs" ? (
              <ReservoirPanel reservoirs={graph.reservoirs} />
            ) : null}

            {tab === "link" ? (
              <InterBasinLinkPanel
                transferLinks={graph.transfer_links}
                reservoirs={graph.reservoirs}
                constraints={graph.constraints}
              />
            ) : null}

            {tab === "constraints" ? (
              <ConstraintEditorPanel
                constraints={graph.constraints}
                canEdit={canWrite}
                onRefresh={() =>
                  loadData(
                    selectedDistrictLgd !== "" ? Number(selectedDistrictLgd) : undefined
                  )
                }
              />
            ) : null}

            {tab === "validation" ? (
              <ValidationReportPanel
                validation={validation}
                headTail={headTail}
                onZoomToLocation={(lon, lat) => {
                  setFocusPoint({ lon, lat, zoom: 12.2, nonce: Date.now() });
                  setTab("map");
                }}
              />
            ) : null}
          </>
        )}

        {/* Clicked Node / Edge Detail & Admin Editor Drawer */}
        {selectedEntity ? (
          <div className="fixed right-5 bottom-5 z-50 w-[360px] max-w-[calc(100vw-2.5rem)] rounded-xl border border-[#2DE2E6]/45 bg-[#04121F]/95 p-5 shadow-2xl backdrop-blur-xl">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="font-mono-tech text-[10px] uppercase tracking-wider text-[#2DE2E6]">
                  {selectedEntity.kind === "node"
                    ? selectedEntity.node?.node_type
                    : selectedEntity.edge?.edge_type}
                </p>
                <h4 className="text-base font-medium text-[#ECF6FA]">
                  {selectedEntity.kind === "node"
                    ? selectedEntity.node?.name_en || selectedEntity.node?.node_code
                    : selectedEntity.edge?.name_en || selectedEntity.edge?.edge_code}
                </h4>
              </div>
              <button
                type="button"
                onClick={() => setSelectedEntity(null)}
                className="text-[#9BB4C7] hover:text-[#ECF6FA]"
                aria-label="Close detail drawer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {selectedEntity.kind === "node" && selectedEntity.node ? (
              <div className="mt-3 space-y-1.5 text-xs text-[#A5BED0]">
                <p>Code: {selectedEntity.node.node_code}</p>
                <p>Elevation: {selectedEntity.node.elevation_m ?? "-"} m</p>
                <p>Reach: {selectedEntity.node.reach_position || "-"}</p>
                <p>Quality: {selectedEntity.node.source_quality}</p>
              </div>
            ) : null}

            {selectedEntity.kind === "edge" && selectedEntity.edge ? (
              <div className="mt-3 space-y-3 text-xs text-[#A5BED0]">
                <div>
                  <p>
                    Capacity: {selectedEntity.edge.capacity_cumecs ?? "-"} m³/s (
                    {selectedEntity.edge.capacity_cusecs ?? "-"} cusecs)
                  </p>
                  <p>
                    Loss Coefficient:{" "}
                    {((selectedEntity.edge.loss_coefficient ?? 0) * 100).toFixed(1)}% (
                    {selectedEntity.edge.loss_confidence})
                  </p>
                  <p>Lining: {selectedEntity.edge.lining_status}</p>
                </div>

                {canWrite ? (
                  <form onSubmit={handleSaveEdgeEdit} className="space-y-2 border-t border-[#8FD6E8]/15 pt-3">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block font-mono-tech text-[10px]">
                          Capacity (m³/s)
                        </label>
                        <input
                          type="number"
                          step="0.01"
                          value={edgeCapEdit}
                          onChange={(e) => setEdgeCapEdit(e.target.value)}
                          className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
                        />
                      </div>
                      <div>
                        <label className="block font-mono-tech text-[10px]">
                          Loss (0..1)
                        </label>
                        <input
                          type="number"
                          step="0.005"
                          min="0"
                          max="1"
                          value={edgeLossEdit}
                          onChange={(e) => setEdgeLossEdit(e.target.value)}
                          className="mt-1 w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
                        />
                      </div>
                    </div>
                    <select
                      value={edgeLiningEdit}
                      onChange={(e) => setEdgeLiningEdit(e.target.value)}
                      className="w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2 py-1 text-xs text-[#ECF6FA]"
                    >
                      <option value="lined">lined</option>
                      <option value="partially_lined">partially_lined</option>
                      <option value="unlined">unlined</option>
                      <option value="unknown">unknown</option>
                    </select>
                    <Button type="submit" size="sm" variant="aqua" className="w-full">
                      <Save className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Save Edge (Audited)</span>
                    </Button>
                  </form>
                ) : null}
              </div>
            ) : null}
          </div>
        ) : null}
      </main>
    </div>
  );
}
