"use client";

import * as React from "react";
import MapGL, {
  FullscreenControl,
  Layer,
  Marker,
  NavigationControl,
  ScaleControl,
  Source,
  type MapLayerMouseEvent,
  type MapRef,
} from "react-map-gl/maplibre";
import type { Map as MapLibreMap, StyleSpecification } from "maplibre-gl";
import { useLocale, useTranslations } from "next-intl";
import { Compass, RotateCcw } from "lucide-react";
import "maplibre-gl/dist/maplibre-gl.css";

import type { Locale } from "@/i18n/config";
import { getDeviceCapabilities } from "@/lib/device-capabilities";
import { bboxToBounds, getFitPadding, getMaxZoomForLevel, padBbox } from "@/lib/geo/bbox";
import {
  loadHierarchy,
  loadReservoirs,
  type IndexedHierarchy,
} from "@/lib/geo/hierarchy";
import { buildDarkOceanStyle } from "@/lib/geo/map-style";
import { extractLocalizedNamesFromProps, getRegionName } from "@/lib/geo/naming";
import type {
  AnyRegionNode,
  MapLayerId,
  MapMode,
  RegionLevel,
  ReservoirMarker,
} from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";
import { AccessibleRegionList } from "./AccessibleRegionList";
import { Breadcrumb } from "./Breadcrumb";
import { FindMyVillage } from "./FindMyVillage";
import { LayerPanel } from "./LayerPanel";
import { Legend } from "./Legend";
import { RegionPanel } from "./RegionPanel";
import { SearchBox } from "./SearchBox";

export interface MapCanvasProps {
  mode?: MapMode;
  initialRegion?: {
    level: RegionLevel;
    lgdCode: number;
  };
  enabledLayers?: MapLayerId[];
  onRegionSelect?: (region: AnyRegionNode) => void;
  className?: string;
  networkGeoJson?: GeoJSON.FeatureCollection | null;
  highlightedPathGeoJson?: GeoJSON.FeatureCollection | null;
  choroplethGeoJson?: GeoJSON.FeatureCollection | null;
  choroplethMode?: "demand_per_ha" | "total_demand" | "stress";
  onDemandPointClick?: (villageLgdCode: number) => void;
  focusPoint?: { lon: number; lat: number; zoom?: number; nonce: number } | null;
  onNetworkFeatureClick?: (props: Record<string, unknown>) => void;
  hideRegionPanel?: boolean;
  sensorGeoJson?: GeoJSON.FeatureCollection | null;
  groundwaterGridGeoJson?: GeoJSON.FeatureCollection | null;
  onSensorClick?: (props: Record<string, unknown>) => void;
}

const AP_BOUNDS: [number, number, number, number] = [76.7, 12.55, 84.8, 19.2];
const FLOW_DASH_SEQUENCE: number[][] = [
  [0, 4, 3],
  [0.5, 4, 2.5],
  [1, 4, 2],
  [1.5, 4, 1.5],
  [2, 4, 1],
  [2.5, 4, 0.5],
  [3, 4, 0],
  [0, 0.5, 3, 3.5],
];

const CHOROPLETH_PALETTE: [number, number, number][] = [
  [15, 163, 177],  // #0FA3B1
  [45, 226, 230],  // #2DE2E6
  [123, 211, 137], // #7BD389
  [255, 180, 84],  // #FFB454
];

function interpolateChoroplethHex(value: number, minVal: number, maxVal: number): string {
  const span = Math.max(1e-6, maxVal - minVal);
  const t = Math.max(0, Math.min(1, (value - minVal) / span));
  const scaled = t * (CHOROPLETH_PALETTE.length - 1);
  const idx = Math.min(CHOROPLETH_PALETTE.length - 2, Math.floor(scaled));
  const frac = scaled - idx;
  const c0 = CHOROPLETH_PALETTE[idx];
  const c1 = CHOROPLETH_PALETTE[idx + 1];
  const r = Math.round(c0[0] + (c1[0] - c0[0]) * frac);
  const g = Math.round(c0[1] + (c1[1] - c0[1]) * frac);
  const b = Math.round(c0[2] + (c1[2] - c0[2]) * frac);
  return `#${((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1)}`;
}

function formatCompactMetric(value: number, isStress: boolean): string {
  if (!Number.isFinite(value)) return "0";
  if (isStress) return `${Math.round(value * 100)}%`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return String(Math.round(value));
}

const INTERACTIVE_LAYER_IDS = [
  "village-points-circle",
  "villages-fill",
  "mandals-fill",
  "districts-fill",
];

let protocolRegistered = false;

export function MapCanvas({
  mode = "public",
  initialRegion,
  enabledLayers,
  onRegionSelect,
  className,
  networkGeoJson,
  highlightedPathGeoJson,
  choroplethGeoJson,
  choroplethMode = "demand_per_ha",
  onDemandPointClick,
  focusPoint,
  onNetworkFeatureClick,
  hideRegionPanel = false,
  sensorGeoJson,
  groundwaterGridGeoJson,
  onSensorClick,
}: MapCanvasProps) {
  const t = useTranslations("map");
  const activeLocale = useLocale() as Locale;

  const mapRef = React.useRef<MapRef | null>(null);
  const lastAutoFitKeyRef = React.useRef<string>("");
  const [mapReady, setMapReady] = React.useState(false);
  const [styleLoaded, setStyleLoaded] = React.useState(false);
  const [mapStyle, setMapStyle] = React.useState<StyleSpecification | null>(null);
  const [supports3D, setSupports3D] = React.useState(false);
  const [isMobile, setIsMobile] = React.useState(false);
  const [reducedMotion, setReducedMotion] = React.useState(false);
  const [hierarchy, setHierarchy] = React.useState<IndexedHierarchy | null>(null);
  const [reservoirs, setReservoirs] = React.useState<ReservoirMarker[]>([]);
  const [activeReservoir, setActiveReservoir] = React.useState<ReservoirMarker | null>(null);
  const [currentZoom, setCurrentZoom] = React.useState(6.6);
  const [viewportBox, setViewportBox] = React.useState<[number, number, number, number]>(AP_BOUNDS);
  const [dataError, setDataError] = React.useState<string | null>(null);

  const {
    selectedRegionId,
    selectedDistrictLgd,
    selectedMandalLgd,
    selectedVillageLgd,
    hoveredRegion,
    activeLayers,
    language,
    pitchEnabled,
    viewMode,
    flyNonce,
    selectRegion,
    resetToState,
    setEnabledLayers,
    setLanguage,
    setHoveredRegion,
    setPitchEnabled,
  } = useMapStore();

  // Sync next-intl locale into Zustand store
  React.useEffect(() => {
    setLanguage(activeLocale);
  }, [activeLocale, setLanguage]);

  // Apply prop-driven initial enabledLayers once per distinct layer spec
  const enabledLayersKey = enabledLayers?.join(",") ?? "";
  React.useEffect(() => {
    if (enabledLayersKey) {
      setEnabledLayers(enabledLayersKey.split(",") as MapLayerId[]);
    }
  }, [enabledLayersKey, setEnabledLayers]);

  // Register MapLibre worker + PMTiles protocol once on client, detect device tier
  React.useEffect(() => {
    let active = true;
    const caps = getDeviceCapabilities();
    const highTier = caps.tier === "high";
    setSupports3D(highTier);
    setIsMobile(caps.isMobileViewport);
    setReducedMotion(caps.prefersReducedMotion);
    if (!highTier) {
      setPitchEnabled(false);
    }

    async function boot() {
      const [maplibregl, { Protocol }] = await Promise.all([
        import("maplibre-gl"),
        import("pmtiles"),
      ]);
      if (!active) return;

      maplibregl.setWorkerUrl(
        new URL("/maplibre-gl-worker.mjs", window.location.href).toString()
      );

      if (!protocolRegistered) {
        const protocol = new Protocol();
        maplibregl.addProtocol("pmtiles", protocol.tile);
        protocolRegistered = true;
      }

      setMapStyle(
        buildDarkOceanStyle({
          enableTerrain: highTier,
          origin: window.location.origin,
        })
      );
      setMapReady(true);
    }

    boot().catch((err) => {
      if (active) setDataError(err instanceof Error ? err.message : "Failed to initialize map");
    });

    return () => {
      active = false;
    };
  }, [setPitchEnabled]);

  const initLevel = initialRegion?.level;
  const initLgd = initialRegion?.lgdCode;

  // Load hierarchy.json & reservoirs.geojson
  React.useEffect(() => {
    let active = true;
    Promise.all([loadHierarchy(), loadReservoirs()])
      .then(([h, res]) => {
        if (!active) return;
        setHierarchy(h);
        setReservoirs(res);

        // Apply initialRegion prop (or farmer locked scope)
        if (initLevel && initLgd) {
          let targetNode: AnyRegionNode | undefined;
          if (initLevel === "district") {
            targetNode = h.districtByLgd.get(initLgd);
            if (targetNode) {
              selectRegion({
                id: targetNode.id,
                level: "district",
                districtLgd: targetNode.lgdCode,
              });
            }
          } else if (initLevel === "mandal") {
            targetNode = h.mandalByLgd.get(initLgd);
            if (targetNode) {
              selectRegion({
                id: targetNode.id,
                level: "mandal",
                districtLgd: targetNode.parentLgd,
                mandalLgd: targetNode.lgdCode,
              });
            }
          } else if (initLevel === "village") {
            targetNode = h.villageByLgd.get(initLgd);
            if (targetNode) {
              selectRegion({
                id: targetNode.id,
                level: "village",
                districtLgd: targetNode.distLgd,
                mandalLgd: targetNode.parentLgd,
                villageLgd: targetNode.lgdCode,
              });
            }
          }
        }
      })
      .catch((err) => {
        if (active) setDataError(err instanceof Error ? err.message : "Failed to load spatial data");
      });
    return () => {
      active = false;
    };
  }, [initLevel, initLgd, selectRegion]);

  // Farmer mode locks map pan bounds to the farmer's parent mandal
  const farmerMaxBounds = React.useMemo<
    [number, number, number, number] | undefined
  >(() => {
    if (mode !== "farmer" || !hierarchy) return undefined;
    const mandal = selectedMandalLgd ? hierarchy.mandalByLgd.get(selectedMandalLgd) : null;
    if (mandal) {
      const [w, s, e, n] = mandal.bbox;
      return [w - 0.08, s - 0.08, e + 0.08, n + 0.08];
    }
    return undefined;
  }, [mode, hierarchy, selectedMandalLgd]);

  const showChoropleth = Boolean(
    choroplethGeoJson &&
      choroplethGeoJson.features?.length &&
      (hideRegionPanel || (choroplethMode === "stress" ? activeLayers.waterStress : activeLayers.cropDemand))
  );

  const choroplethStats = React.useMemo(() => {
    const byVillageLgd = new Map<
      number,
      {
        name: string;
        reachPosition: string | null;
        demandPerHaM3: number | null;
        totalDemandM3: number | null;
        stressScore: number | null;
        isDemo: boolean;
        value: number;
      }
    >();
    const values: number[] = [];
    let minLon = Infinity;
    let minLat = Infinity;
    let maxLon = -Infinity;
    let maxLat = -Infinity;

    for (const feat of choroplethGeoJson?.features ?? []) {
      const props = (feat.properties || {}) as Record<string, unknown>;
      const vLgd = Number(props.villageLgdCode ?? props.lgdCode ?? 0);
      const val =
        choroplethMode === "stress"
          ? Number(props.stressScore ?? 0.3)
          : choroplethMode === "total_demand"
            ? Number(props.totalDemandM3 ?? 0)
            : Number(props.demandPerHaM3 ?? 0);
      if (vLgd > 0) {
        byVillageLgd.set(vLgd, {
          name: String(props.name ?? `LGD ${vLgd}`),
          reachPosition: props.reachPosition ? String(props.reachPosition) : null,
          demandPerHaM3: props.demandPerHaM3 != null ? Number(props.demandPerHaM3) : null,
          totalDemandM3: props.totalDemandM3 != null ? Number(props.totalDemandM3) : null,
          stressScore: props.stressScore != null ? Number(props.stressScore) : null,
          isDemo: Boolean(props.isDemo ?? true),
          value: val,
        });
      }
      if (Number.isFinite(val)) values.push(val);
      const geom = feat.geometry as { type?: string; coordinates?: number[] } | undefined;
      if (geom?.type === "Point" && Array.isArray(geom.coordinates) && geom.coordinates.length >= 2) {
        const [lon, lat] = geom.coordinates;
        if (Number.isFinite(lon) && Number.isFinite(lat)) {
          minLon = Math.min(minLon, lon);
          minLat = Math.min(minLat, lat);
          maxLon = Math.max(maxLon, lon);
          maxLat = Math.max(maxLat, lat);
        }
      }
    }

    const fallbackMin = choroplethMode === "stress" ? 0.15 : choroplethMode === "total_demand" ? 500000 : 3000;
    const fallbackMax = choroplethMode === "stress" ? 0.85 : choroplethMode === "total_demand" ? 12000000 : 18000;
    const rawMin = values.length > 0 ? Math.min(...values) : fallbackMin;
    const rawMax = values.length > 0 ? Math.max(...values) : fallbackMax;
    const minVal = rawMin;
    const maxVal = rawMax > rawMin ? rawMax : rawMin + Math.max(1, Math.abs(rawMin) * 0.25);
    const s1 = minVal + (maxVal - minVal) * 0.33;
    const s2 = minVal + (maxVal - minVal) * 0.66;
    const stops: [number, number, number, number] = [minVal, s1, s2, maxVal];

    const matchColorExpr: unknown[] = ["match", ["get", "lgdCode"]];
    const villageLgds: number[] = [];
    for (const [vLgd, entry] of byVillageLgd.entries()) {
      villageLgds.push(vLgd);
      matchColorExpr.push(vLgd, interpolateChoroplethHex(entry.value, minVal, maxVal));
    }
    matchColorExpr.push("#0B243B");

    const bounds: [number, number, number, number] | null =
      Number.isFinite(minLon) && Number.isFinite(minLat) && Number.isFinite(maxLon) && Number.isFinite(maxLat)
        ? [minLon - 0.05, minLat - 0.05, maxLon + 0.05, maxLat + 0.05]
        : null;

    const boundsKey = bounds ? `${choroplethGeoJson?.features?.length}:${bounds.map((n) => n.toFixed(3)).join(",")}` : "";

    return {
      byVillageLgd,
      villageLgds,
      stops,
      matchColorExpr: villageLgds.length > 0 ? matchColorExpr : null,
      bounds,
      boundsKey,
      legendRange:
        values.length > 0
          ? {
              mode: choroplethMode,
              minLabel: formatCompactMetric(minVal, choroplethMode === "stress"),
              maxLabel: formatCompactMetric(maxVal, choroplethMode === "stress"),
            }
          : null,
    };
  }, [choroplethGeoJson, choroplethMode]);

  // Auto-fit standalone demand/stress maps around villages with computed demand
  React.useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !styleLoaded || !hideRegionPanel || !choroplethStats.bounds || !choroplethStats.boundsKey) return;
    if (lastAutoFitKeyRef.current === choroplethStats.boundsKey) return;
    lastAutoFitKeyRef.current = choroplethStats.boundsKey;
    map.fitBounds(bboxToBounds(choroplethStats.bounds), {
      padding: 44,
      maxZoom: 10.6,
      duration: reducedMotion ? 0 : 750,
    });
  }, [styleLoaded, hideRegionPanel, choroplethStats.bounds, choroplethStats.boundsKey, reducedMotion]);

  // Sync layer visibility + selection highlight filters + sibling dim opacity
  const syncMapVisualState = React.useCallback(
    (map: MapLibreMap) => {
      if (!map.isStyleLoaded()) return;

      const toggleVisibility = (ids: string[], visible: boolean) => {
        const v = visible ? "visible" : "none";
        for (const id of ids) {
          if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", v);
        }
      };

      toggleVisibility(
        [
          "districts-fill",
          "districts-line",
          "districts-active",
          "mandals-fill",
          "mandals-line",
          "mandals-active",
          "villages-fill",
          "villages-line",
          "villages-active",
          "village-points-circle",
        ],
        activeLayers.boundaries
      );

      toggleVisibility(
        ["rivers-glow", "rivers-base", "rivers-flow", "canals-base", "canals-flow"],
        activeLayers.rivers
      );

      toggleVisibility(
        ["reservoirs-poly-fill", "reservoirs-poly-line"],
        activeLayers.reservoirs
      );

      toggleVisibility(
        ["command-areas-fill", "command-areas-outline"],
        activeLayers.commandAreas
      );

      toggleVisibility(
        ["districts-stress-fill", "mandals-stress-fill"],
        activeLayers.waterStress
      );

      // Highlight selected boundaries
      if (map.getLayer("districts-active")) {
        map.setFilter("districts-active", [
          "==",
          ["get", "lgdCode"],
          selectedDistrictLgd ?? -1,
        ]);
      }
      if (map.getLayer("mandals-active")) {
        map.setFilter("mandals-active", [
          "==",
          ["get", "lgdCode"],
          selectedMandalLgd ?? -1,
        ]);
      }
      if (map.getLayer("villages-active")) {
        map.setFilter("villages-active", [
          "==",
          ["get", "lgdCode"],
          selectedVillageLgd ?? -1,
        ]);
      }

      // Fade sibling districts when drilling down
      if (map.getLayer("districts-fill")) {
        if (selectedDistrictLgd) {
          map.setPaintProperty("districts-fill", "fill-color", [
            "case",
            ["==", ["get", "lgdCode"], selectedDistrictLgd],
            "#0B243B",
            "#020A12",
          ]);
          map.setPaintProperty("districts-fill", "fill-opacity", [
            "case",
            ["==", ["get", "lgdCode"], selectedDistrictLgd],
            0.08,
            0.65,
          ]);
        } else {
          map.setPaintProperty("districts-fill", "fill-color", "#0B243B");
          map.setPaintProperty("districts-fill", "fill-opacity", [
            "interpolate",
            ["linear"],
            ["zoom"],
            5,
            0.35,
            9,
            0.08,
          ]);
        }
      }

      if (map.getLayer("mandals-fill")) {
        if (selectedMandalLgd) {
          map.setPaintProperty("mandals-fill", "fill-opacity", [
            "case",
            ["==", ["get", "lgdCode"], selectedMandalLgd],
            0.06,
            0.55,
          ]);
        } else {
          map.setPaintProperty("mandals-fill", "fill-opacity", [
            "interpolate",
            ["linear"],
            ["zoom"],
            6,
            0.05,
            8.5,
            0.25,
            12,
            0.08,
          ]);
        }
      }
      if (map.getLayer("villages-fill")) {
        if (showChoropleth && choroplethStats.matchColorExpr && choroplethStats.villageLgds.length > 0) {
          map.setPaintProperty("villages-fill", "fill-color", choroplethStats.matchColorExpr as never);
          map.setPaintProperty("villages-fill", "fill-opacity", [
            "case",
            ["in", ["get", "lgdCode"], ["literal", choroplethStats.villageLgds]],
            0.62,
            0.08,
          ]);
        } else {
          map.setPaintProperty("villages-fill", "fill-color", "#0FA3B1");
          map.setPaintProperty("villages-fill", "fill-opacity", [
            "interpolate",
            ["linear"],
            ["zoom"],
            9,
            0.08,
            12,
            0.2,
          ]);
        }
      }
    },
    [activeLayers, selectedDistrictLgd, selectedMandalLgd, selectedVillageLgd, showChoropleth, choroplethStats]
  );

  React.useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !styleLoaded) return;
    syncMapVisualState(map);
  }, [styleLoaded, syncMapVisualState]);

  // Toggle 3D terrain & pitch smoothly
  React.useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !styleLoaded || !supports3D) return;
    if (pitchEnabled) {
      map.setTerrain({ source: "terrain-dem", exaggeration: 1.5 });
      map.easeTo({ pitch: 38, duration: reducedMotion ? 0 : 650 });
    } else {
      map.setTerrain(null);
      map.easeTo({ pitch: 0, duration: reducedMotion ? 0 : 650 });
    }
  }, [pitchEnabled, styleLoaded, supports3D, reducedMotion]);

  // Eased camera flight when region selection changes
  React.useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !hierarchy || !styleLoaded || flyNonce === 0) return;
    const region = hierarchy.byId.get(selectedRegionId);
    if (!region) return;

    const padded = padBbox(region.bbox, region.level === "village" ? 0.025 : 0.06);
    map.fitBounds(bboxToBounds(padded), {
      padding: getFitPadding(region.level, isMobile),
      maxZoom: getMaxZoomForLevel(region.level),
      duration: reducedMotion ? 0 : 1050,
      pitch: supports3D && pitchEnabled ? (region.level === "state" ? 26 : 40) : 0,
    });
  }, [flyNonce, hierarchy, selectedRegionId, styleLoaded, isMobile, reducedMotion, supports3D, pitchEnabled]);

  // Animated water-flow dash effect along rivers, canals, and proportional-speed network edges
  React.useEffect(() => {
    if (!styleLoaded || reducedMotion || !activeLayers.rivers) return;
    const map = mapRef.current?.getMap();
    if (!map) return;

    let rafId = 0;
    let stepSlow = 0;
    let stepFast = 0;
    let lastTick = 0;

    const animate = (timestamp: number) => {
      if (timestamp - lastTick >= 68) {
        lastTick = timestamp;
        stepSlow = (stepSlow + 1) % FLOW_DASH_SEQUENCE.length;
        stepFast = (stepFast + 2) % FLOW_DASH_SEQUENCE.length;
        const slowPattern = FLOW_DASH_SEQUENCE[stepSlow];
        const fastPattern = FLOW_DASH_SEQUENCE[stepFast];
        if (map.getLayer("rivers-flow")) {
          map.setPaintProperty("rivers-flow", "line-dasharray", slowPattern);
        }
        if (map.getLayer("canals-flow")) {
          map.setPaintProperty("canals-flow", "line-dasharray", slowPattern);
        }
        if (map.getLayer("network-canals-flow-slow")) {
          map.setPaintProperty("network-canals-flow-slow", "line-dasharray", slowPattern);
        }
        if (map.getLayer("network-canals-flow-fast")) {
          map.setPaintProperty("network-canals-flow-fast", "line-dasharray", fastPattern);
        }
      }
      rafId = requestAnimationFrame(animate);
    };

    rafId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(rafId);
  }, [styleLoaded, reducedMotion, activeLayers.rivers]);

  // Smooth zoom/fly when external focusPoint updates (e.g. validation error zoom)
  React.useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !styleLoaded || !focusPoint) return;
    map.flyTo({
      center: [focusPoint.lon, focusPoint.lat],
      zoom: focusPoint.zoom ?? 12.2,
      duration: reducedMotion ? 0 : 950,
    });
  }, [focusPoint, styleLoaded, reducedMotion]);

  const handleMouseMove = React.useCallback(
    (e: MapLayerMouseEvent) => {
      const feat = e.features?.[0];
      if (!feat) {
        if (hoveredRegion) setHoveredRegion(null);
        return;
      }

      const props = (feat.properties || {}) as Record<string, unknown>;
      const layerId = feat.layer?.id || "";

      if (layerId.startsWith("demand-choropleth-")) {
        const vLgd = Number(props.villageLgdCode ?? props.lgdCode ?? 0);
        const hNode = vLgd > 0 ? hierarchy?.villageByLgd.get(vLgd) : undefined;
        const entry = vLgd > 0 ? choroplethStats.byVillageLgd.get(vLgd) : undefined;
        const fallbackName = String(props.name || entry?.name || `LGD ${vLgd}`);
        setHoveredRegion({
          id: hNode?.id ?? `village-${vLgd}`,
          lgdCode: vLgd,
          level: "village",
          name: hNode?.name ?? { en: fallbackName, te: fallbackName, hi: fallbackName, ta: fallbackName },
          demoStressIndex: Number(props.stressScore ?? entry?.stressScore ?? 0.3),
          approximate: hNode?.approximate ?? false,
          demandPerHaM3: props.demandPerHaM3 != null ? Number(props.demandPerHaM3) : entry?.demandPerHaM3 ?? null,
          totalDemandM3: props.totalDemandM3 != null ? Number(props.totalDemandM3) : entry?.totalDemandM3 ?? null,
          reachPosition: props.reachPosition ? String(props.reachPosition) : entry?.reachPosition ?? null,
          hasComputedDemand: true,
          choroplethMode,
          x: e.point.x,
          y: e.point.y,
        });
        return;
      }

      const level: RegionLevel = layerId.startsWith("village")
        ? "village"
        : layerId.startsWith("mandal")
          ? "mandal"
          : "district";
      const lgdCode = Number(props.lgdCode || 0);
      const demandEntry = level === "village" && showChoropleth ? choroplethStats.byVillageLgd.get(lgdCode) : undefined;

      setHoveredRegion({
        id: String(props.id || ""),
        lgdCode,
        level,
        name: extractLocalizedNamesFromProps(props),
        demoStressIndex: demandEntry?.stressScore ?? Number(props.demoStressIndex || 0.4),
        approximate: Boolean(props.approximate),
        demandPerHaM3: demandEntry?.demandPerHaM3 ?? null,
        totalDemandM3: demandEntry?.totalDemandM3 ?? null,
        reachPosition: demandEntry?.reachPosition ?? null,
        hasComputedDemand: level === "village" && showChoropleth ? Boolean(demandEntry) : undefined,
        choroplethMode: showChoropleth ? choroplethMode : undefined,
        x: e.point.x,
        y: e.point.y,
      });
    },
    [hoveredRegion, setHoveredRegion, hierarchy, choroplethStats, showChoropleth, choroplethMode]
  );

  const handleClick = React.useCallback(
    (e: MapLayerMouseEvent) => {
      if (mode === "farmer") return;
      const feat = e.features?.[0];
      if (!feat) return;
      const props = (feat.properties || {}) as Record<string, unknown>;
      const layerId = feat.layer?.id || "";

      if (layerId === "sensors-clusters") {
        const geom = feat.geometry as { type?: string; coordinates?: number[] } | undefined;
        const map = mapRef.current?.getMap();
        if (map && geom?.type === "Point" && Array.isArray(geom.coordinates)) {
          map.easeTo({
            center: [geom.coordinates[0], geom.coordinates[1]],
            zoom: Math.min(12.5, (map.getZoom() || 7) + 2.2),
            duration: reducedMotion ? 0 : 450,
          });
        }
        return;
      }
      if ((layerId === "sensors-unclustered-point" || layerId === "sensors-status-label") && onSensorClick) {
        onSensorClick(props);
        return;
      }
      if (layerId.startsWith("demand-choropleth-")) {
        const vLgd = Number(props.villageLgdCode || props.lgdCode || 0);
        if (vLgd > 0) {
          if (onDemandPointClick) {
            onDemandPointClick(vLgd);
            return;
          }
          const node = hierarchy?.villageByLgd.get(vLgd);
          if (node) {
            selectRegion({
              id: node.id,
              level: "village",
              districtLgd: node.distLgd,
              mandalLgd: node.parentLgd,
              villageLgd: node.lgdCode,
            });
            onRegionSelect?.(node);
          }
        }
        return;
      }
      if (layerId.startsWith("network-") && onNetworkFeatureClick) {
        onNetworkFeatureClick(props);
        return;
      }
      if (!hierarchy) return;
      const lgdCode = Number(props.lgdCode || 0);
      if (!lgdCode) return;

      if (layerId.startsWith("village")) {
        const node = hierarchy.villageByLgd.get(lgdCode);
        if (node) {
          selectRegion({
            id: node.id,
            level: "village",
            districtLgd: node.distLgd,
            mandalLgd: node.parentLgd,
            villageLgd: node.lgdCode,
          });
          onRegionSelect?.(node);
        }
      } else if (layerId.startsWith("mandal")) {
        const node = hierarchy.mandalByLgd.get(lgdCode);
        if (node) {
          selectRegion({
            id: node.id,
            level: "mandal",
            districtLgd: node.parentLgd,
            mandalLgd: node.lgdCode,
          });
          onRegionSelect?.(node);
        }
      } else if (layerId.startsWith("district")) {
        const node = hierarchy.districtByLgd.get(lgdCode);
        if (node) {
          selectRegion({
            id: node.id,
            level: "district",
            districtLgd: node.lgdCode,
          });
          onRegionSelect?.(node);
        }
      }
    },
    [mode, hierarchy, selectRegion, onRegionSelect, onNetworkFeatureClick, onDemandPointClick, onSensorClick, reducedMotion]
  );

  const activeInteractiveIds = React.useMemo(() => {
    const ids: string[] = [];
    if (sensorGeoJson) {
      ids.push("sensors-clusters", "sensors-unclustered-point", "sensors-status-label");
    }
    if (showChoropleth) {
      ids.push("demand-choropleth-core");
    }
    if (networkGeoJson) {
      ids.push(
        "network-nodes-circle",
        "network-canals-line",
        "network-command-areas-fill"
      );
    }
    return [...ids, ...INTERACTIVE_LAYER_IDS];
  }, [networkGeoJson, showChoropleth, sensorGeoJson]);

  const handleResetView = () => {
    if (mode === "farmer") return;
    resetToState();
    const map = mapRef.current?.getMap();
    if (!map) return;
    map.fitBounds(bboxToBounds(AP_BOUNDS), {
      padding: getFitPadding("state", isMobile),
      bearing: 0,
      pitch: supports3D && pitchEnabled ? 28 : 0,
      duration: reducedMotion ? 0 : 900,
    });
  };

  const handleResetNorth = () => {
    const map = mapRef.current?.getMap();
    if (!map) return;
    map.easeTo({ bearing: 0, duration: reducedMotion ? 0 : 450 });
  };

  const visibleReservoirs = React.useMemo(() => {
    if (!activeLayers.reservoirs) return [];
    if (currentZoom >= 8.2) return reservoirs;
    return reservoirs.filter((r) => r.major);
  }, [reservoirs, activeLayers.reservoirs, currentZoom]);

  // Mini-map viewport rectangle coordinates mapped to 120x96 SVG viewBox
  const miniRect = React.useMemo(() => {
    const [w, s, e, n] = viewportBox;
    const minLon = AP_BOUNDS[0];
    const maxLon = AP_BOUNDS[2];
    const minLat = AP_BOUNDS[1];
    const maxLat = AP_BOUNDS[3];
    const toX = (lon: number) =>
      Math.max(2, Math.min(118, ((lon - minLon) / (maxLon - minLon)) * 120));
    const toY = (lat: number) =>
      Math.max(2, Math.min(94, (1 - (lat - minLat) / (maxLat - minLat)) * 96));

    const x = toX(w);
    const y = toY(n);
    const right = toX(e);
    const bottom = toY(s);
    return {
      x,
      y,
      width: Math.max(8, right - x),
      height: Math.max(8, bottom - y),
    };
  }, [viewportBox]);

  return (
    <div
      className={cn(
        "qwater-map-root relative h-[100dvh] w-full overflow-hidden bg-[#04121F] text-[#ECF6FA]",
        className
      )}
    >
      {viewMode === "list" ? (
        <AccessibleRegionList
          hierarchy={hierarchy}
          mode={mode}
          onSelectNode={onRegionSelect}
        />
      ) : null}

      {/* Map Viewport */}
      <div className={cn("relative h-full w-full", viewMode === "list" ? "hidden" : "block")}>
        {mapReady && mapStyle ? (
          <MapGL
            ref={mapRef}
            mapLib={import("maplibre-gl")}
            mapStyle={mapStyle}
            initialViewState={{
              bounds: bboxToBounds(AP_BOUNDS),
              fitBoundsOptions: {
                padding: isMobile
                  ? { top: 140, bottom: 90, left: 20, right: 20 }
                  : { top: 88, bottom: 48, left: 360, right: 410 },
              },
              pitch: supports3D && pitchEnabled ? 26 : 0,
            }}
            minZoom={4.8}
            maxZoom={14.5}
            maxPitch={supports3D ? 60 : 0}
            maxBounds={farmerMaxBounds}
            interactiveLayerIds={activeInteractiveIds}
            cursor={hoveredRegion ? "pointer" : "grab"}
            onMouseMove={handleMouseMove}
            onMouseLeave={() => setHoveredRegion(null)}
            onClick={handleClick}
            onLoad={(evt) => {
              setStyleLoaded(true);
              syncMapVisualState(evt.target);
            }}
            onMove={(evt) => {
              setCurrentZoom(evt.viewState.zoom);
              const b = evt.target.getBounds();
              setViewportBox([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
            }}
            onError={() => {
              // Suppress benign offline DEM tile fetch errors while offline/sandboxed
            }}
            attributionControl={{ compact: true }}
          >
            <NavigationControl
              position="bottom-right"
              showCompass
              showZoom
              visualizePitch={supports3D}
            />
            <FullscreenControl position="bottom-right" />
            <ScaleControl position="bottom-left" unit="metric" />

            {/* Prompt 4 Water Network Graph Overlay (capacity width, lining color, proportional flow) */}
            {networkGeoJson ? (
              <Source id="qwater-network" type="geojson" data={networkGeoJson}>
                <Layer
                  id="network-command-areas-fill"
                  type="fill"
                  filter={["==", ["get", "entityType"], "command_area"]}
                  paint={{
                    "fill-color": "#7BD389",
                    "fill-opacity": activeLayers.commandAreas ? 0.14 : 0,
                  }}
                />
                <Layer
                  id="network-command-areas-line"
                  type="line"
                  filter={["==", ["get", "entityType"], "command_area"]}
                  paint={{
                    "line-color": "#7BD389",
                    "line-width": 1.1,
                    "line-opacity": activeLayers.commandAreas ? 0.55 : 0,
                    "line-dasharray": [3, 2],
                  }}
                />
                <Layer
                  id="network-canals-line"
                  type="line"
                  filter={["==", ["get", "entityType"], "edge"]}
                  paint={{
                    "line-color": [
                      "match",
                      ["get", "liningStatus"],
                      "lined",
                      "#2DE2E6",
                      "partially_lined",
                      "#7BD389",
                      "partial",
                      "#7BD389",
                      "unlined",
                      "#FFB454",
                      "#9BB4C7",
                    ],
                    "line-width": [
                      "interpolate",
                      ["linear"],
                      ["coalesce", ["get", "capacity"], 1],
                      1,
                      1.8,
                      15,
                      3.0,
                      45,
                      4.8,
                      120,
                      7.0,
                      450,
                      9.5,
                    ],
                    "line-opacity": 0.88,
                  }}
                />
                <Layer
                  id="network-canals-flow-slow"
                  type="line"
                  filter={[
                    "all",
                    ["==", ["get", "entityType"], "edge"],
                    ["<", ["coalesce", ["get", "capacity"], 0], 40],
                  ]}
                  paint={{
                    "line-color": "#ECF6FA",
                    "line-width": 1.4,
                    "line-opacity": activeLayers.rivers ? 0.55 : 0,
                    "line-dasharray": [0, 4, 3],
                  }}
                />
                <Layer
                  id="network-canals-flow-fast"
                  type="line"
                  filter={[
                    "all",
                    ["==", ["get", "entityType"], "edge"],
                    [">=", ["coalesce", ["get", "capacity"], 0], 40],
                  ]}
                  paint={{
                    "line-color": "#7FF3F6",
                    "line-width": 2.1,
                    "line-opacity": activeLayers.rivers ? 0.72 : 0,
                    "line-dasharray": [0, 4, 3],
                  }}
                />
                <Layer
                  id="network-nodes-circle"
                  type="circle"
                  filter={["==", ["get", "entityType"], "node"]}
                  paint={{
                    "circle-radius": [
                      "match",
                      ["get", "nodeType"],
                      "reservoir",
                      8,
                      "barrage",
                      7.5,
                      "transfer_pump_station",
                      6.5,
                      "river_gauge",
                      5.5,
                      "regulator",
                      5,
                      "outlet",
                      4.2,
                      3.8,
                    ],
                    "circle-color": [
                      "match",
                      ["get", "nodeType"],
                      "reservoir",
                      "#2DE2E6",
                      "barrage",
                      "#2DE2E6",
                      "transfer_pump_station",
                      "#FFB454",
                      "river_gauge",
                      "#7FF3F6",
                      "outlet",
                      "#7BD389",
                      [
                        "match",
                        ["coalesce", ["get", "reachPosition"], "middle"],
                        "head",
                        "#2DE2E6",
                        "middle",
                        "#7BD389",
                        "tail",
                        "#FFB454",
                        "#9BB4C7",
                      ],
                    ],
                    "circle-stroke-width": 1.2,
                    "circle-stroke-color": "#04121F",
                  }}
                />
              </Source>
            ) : null}

            {/* Highlighted Source-to-Village Active Paths */}
            {highlightedPathGeoJson ? (
              <Source id="qwater-active-paths" type="geojson" data={highlightedPathGeoJson}>
                <Layer
                  id="network-active-path-halo"
                  type="line"
                  paint={{
                    "line-color": "#FFB454",
                    "line-width": 7,
                    "line-opacity": 0.42,
                  }}
                />
                <Layer
                  id="network-active-path-core"
                  type="line"
                  paint={{
                    "line-color": "#FFD18C",
                    "line-width": 2.6,
                    "line-opacity": 0.96,
                  }}
                />
              </Source>
            ) : null}

            {/* Village Crop-Water Demand & Water Stress Choropleth Overlay */}
            {showChoropleth && choroplethGeoJson ? (
              <Source id="qwater-demand-choropleth" type="geojson" data={choroplethGeoJson}>
                <Layer
                  id="demand-choropleth-halo"
                  type="circle"
                  paint={{
                    "circle-radius":
                      choroplethMode === "stress"
                        ? ["interpolate", ["linear"], ["coalesce", ["get", "stressScore"], 0.3], choroplethStats.stops[0], 10, choroplethStats.stops[3], 22]
                        : choroplethMode === "total_demand"
                        ? ["interpolate", ["linear"], ["coalesce", ["get", "totalDemandM3"], choroplethStats.stops[0]], choroplethStats.stops[0], 10, choroplethStats.stops[3], 22]
                        : ["interpolate", ["linear"], ["coalesce", ["get", "demandPerHaM3"], choroplethStats.stops[0]], choroplethStats.stops[0], 10, choroplethStats.stops[3], 22],
                    "circle-color":
                      choroplethMode === "stress"
                        ? [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "stressScore"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ]
                        : choroplethMode === "total_demand"
                        ? [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "totalDemandM3"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ]
                        : [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "demandPerHaM3"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ],
                    "circle-opacity": 0.28,
                    "circle-blur": 0.55,
                  }}
                />
                <Layer
                  id="demand-choropleth-core"
                  type="circle"
                  paint={{
                    "circle-radius":
                      choroplethMode === "stress"
                        ? ["interpolate", ["linear"], ["coalesce", ["get", "stressScore"], choroplethStats.stops[0]], choroplethStats.stops[0], 5.5, choroplethStats.stops[3], 11.5]
                        : choroplethMode === "total_demand"
                        ? ["interpolate", ["linear"], ["coalesce", ["get", "totalDemandM3"], choroplethStats.stops[0]], choroplethStats.stops[0], 5.5, choroplethStats.stops[3], 12.5]
                        : ["interpolate", ["linear"], ["coalesce", ["get", "demandPerHaM3"], choroplethStats.stops[0]], choroplethStats.stops[0], 5.5, choroplethStats.stops[3], 12.5],
                    "circle-color":
                      choroplethMode === "stress"
                        ? [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "stressScore"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ]
                        : choroplethMode === "total_demand"
                        ? [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "totalDemandM3"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ]
                        : [
                            "interpolate",
                            ["linear"],
                            ["coalesce", ["get", "demandPerHaM3"], choroplethStats.stops[0]],
                            choroplethStats.stops[0],
                            "#0FA3B1",
                            choroplethStats.stops[1],
                            "#2DE2E6",
                            choroplethStats.stops[2],
                            "#7BD389",
                            choroplethStats.stops[3],
                            "#FFB454",
                          ],
                    "circle-stroke-width": 1.3,
                    "circle-stroke-color": "#04121F",
                    "circle-opacity": 0.92,
                  }}
                />
              </Source>
            ) : null}

            {/* Groundwater Interpolated Level-Change Grid Overlay */}
            {groundwaterGridGeoJson ? (
              <Source id="qwater-gw-interp" type="geojson" data={groundwaterGridGeoJson}>
                <Layer
                  id="groundwater-interp-grid"
                  type="circle"
                  paint={{
                    "circle-radius": 18,
                    "circle-color": [
                      "interpolate",
                      ["linear"],
                      ["coalesce", ["get", "change_m"], 0],
                      -1.5,
                      "#FF6B6B",
                      -0.3,
                      "#FFB454",
                      0.1,
                      "#2DE2E6",
                      1.2,
                      "#7BD389",
                    ],
                    "circle-opacity": 0.34,
                    "circle-blur": 0.65,
                  }}
                />
              </Source>
            ) : null}

            {/* Clustered IoT Sensor & Piezometer Layer (Color + Text Tag, Never Color Alone) */}
            {sensorGeoJson && (activeLayers.sensors || Boolean(sensorGeoJson.features?.length)) ? (
              <Source
                id="qwater-sensors"
                type="geojson"
                data={sensorGeoJson}
                cluster
                clusterMaxZoom={11}
                clusterRadius={44}
              >
                <Layer
                  id="sensors-clusters"
                  type="circle"
                  filter={["has", "point_count"]}
                  paint={{
                    "circle-color": "#0B243B",
                    "circle-radius": ["step", ["get", "point_count"], 17, 6, 22, 16, 28],
                    "circle-stroke-width": 2,
                    "circle-stroke-color": "#2DE2E6",
                  }}
                />
                <Layer
                  id="sensors-cluster-count"
                  type="symbol"
                  filter={["has", "point_count"]}
                  layout={{
                    "text-field": ["get", "point_count_abbreviated"],
                    "text-size": 12,
                  }}
                  paint={{
                    "text-color": "#ECF6FA",
                  }}
                />
                <Layer
                  id="sensors-unclustered-point"
                  type="circle"
                  filter={["!", ["has", "point_count"]]}
                  paint={{
                    "circle-radius": 7.5,
                    "circle-color": [
                      "match",
                      ["get", "status"],
                      "active",
                      "#7BD389",
                      "faulty",
                      "#FF6B6B",
                      "silent",
                      "#FFB454",
                      "maintenance",
                      "#2DE2E6",
                      "#9BB4C7",
                    ],
                    "circle-stroke-width": 2,
                    "circle-stroke-color": "#04121F",
                  }}
                />
                <Layer
                  id="sensors-status-label"
                  type="symbol"
                  filter={["!", ["has", "point_count"]]}
                  layout={{
                    "text-field": [
                      "concat",
                      [
                        "match",
                        ["get", "status"],
                        "active",
                        "[OK] ",
                        "faulty",
                        "[FAULT] ",
                        "silent",
                        "[SILENT] ",
                        "maintenance",
                        "[MAINT] ",
                        "[DEV] ",
                      ],
                      ["get", "device_code"],
                    ],
                    "text-size": 10,
                    "text-offset": [0, 1.35],
                    "text-anchor": "top",
                  }}
                  paint={{
                    "text-color": "#ECF6FA",
                    "text-halo-color": "#04121F",
                    "text-halo-width": 1.4,
                  }}
                />
              </Source>
            ) : null}

            {/* Glowing Reservoir Markers */}
            {visibleReservoirs.map((res) => (
              <Marker
                key={res.id}
                longitude={res.coordinates[0]}
                latitude={res.coordinates[1]}
                anchor="center"
                onClick={(ev) => {
                  ev.originalEvent.stopPropagation();
                  setActiveReservoir((prev) => (prev?.id === res.id ? null : res));
                }}
              >
                <button
                  type="button"
                  aria-label={`${getRegionName(res.name, language)} (${t("legend.reservoirs")})`}
                  className={cn(
                    "group relative flex items-center justify-center rounded-full transition-transform hover:scale-125 focus-visible:scale-125",
                    res.major ? "h-5 w-5" : "h-3.5 w-3.5"
                  )}
                >
                  <span
                    className={cn(
                      "absolute inset-0 rounded-full",
                      res.major ? "animate-ping bg-[#2DE2E6]/40" : "bg-[#2DE2E6]/25"
                    )}
                  />
                  <span
                    className={cn(
                      "relative block rounded-full border border-[#04121F]",
                      res.major
                        ? "h-3 w-3 bg-[#2DE2E6] shadow-[0_0_14px_#2DE2E6]"
                        : "h-2 w-2 bg-[#7FF3F6] shadow-[0_0_8px_#7FF3F6]"
                    )}
                  />
                </button>
              </Marker>
            ))}
          </MapGL>
        ) : (
          <div className="flex h-full w-full items-center justify-center bg-[#04121F]">
            <p className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#2DE2E6]">
              {t("loadingMap")}
            </p>
          </div>
        )}

        {/* Hover Floating Tooltip */}
        {hoveredRegion ? (
          <div
            role="status"
            aria-live="polite"
            className="pointer-events-none fixed z-30 max-w-[260px] rounded-md border border-[#2DE2E6]/40 bg-[#04121F]/94 px-3 py-2 text-xs backdrop-blur-md shadow-[0_12px_32px_rgba(2,10,18,0.75)]"
            style={{
              left: Math.min(hoveredRegion.x + 16, typeof window !== "undefined" ? window.innerWidth - 270 : hoveredRegion.x + 16),
              top: Math.max(82, hoveredRegion.y - 16),
            }}
          >
            <div className="font-mono-tech text-[9px] uppercase tracking-[0.18em] text-[#2DE2E6]">
              {t(`levels.${hoveredRegion.level}`)} · LGD {hoveredRegion.lgdCode}
            </div>
            <div className="mt-0.5 font-medium text-[#ECF6FA]">
              {getRegionName(hoveredRegion.name, language)}
            </div>
            {hoveredRegion.hasComputedDemand === true && hoveredRegion.totalDemandM3 != null ? (
              <div className="mt-1.5 space-y-1 border-t border-[#8FD6E8]/14 pt-1.5 text-[10px]">
                <div className="flex items-center justify-between gap-3">
                  <span className="text-[#9BB4C7]">{t("regionPanel.cropDemandTotal")}</span>
                  <span className="font-mono-tech font-semibold text-[#2DE2E6]">
                    {new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(hoveredRegion.totalDemandM3)} m³
                  </span>
                </div>
                {hoveredRegion.demandPerHaM3 != null ? (
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#9BB4C7]">{t("regionPanel.cropDemandPerHa")}</span>
                    <span className="font-mono-tech text-[#7BD389]">
                      {new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(hoveredRegion.demandPerHaM3)} m³/ha
                    </span>
                  </div>
                ) : null}
                {hoveredRegion.reachPosition ? (
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#9BB4C7]">Reach</span>
                    <span className="font-mono-tech uppercase text-[#FFB454]">{hoveredRegion.reachPosition}</span>
                  </div>
                ) : null}
              </div>
            ) : hoveredRegion.hasComputedDemand === false ? (
              <div className="mt-1.5 border-t border-[#8FD6E8]/14 pt-1 text-[10px] text-[#9BB4C7]">
                {t("regionPanel.noDemandComputed")}
              </div>
            ) : (
              <div className="mt-1 flex items-center justify-between gap-2 border-t border-[#8FD6E8]/12 pt-1 text-[10px]">
                <span className="text-[#9BB4C7]">{t("demoStressLabel")}</span>
                <span className="font-mono-tech text-[#FFB454]">
                  {Math.round(hoveredRegion.demoStressIndex * 100)}%
                </span>
              </div>
            )}
            {hoveredRegion.approximate ? (
              <div className="mt-1 font-mono-tech text-[9px] text-[#FFB454]">
                {t("approximateShort")}
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Active Reservoir Popup Card */}
        {activeReservoir ? (
          <div className="absolute bottom-20 left-4 z-30 w-72 rounded-lg border border-[#2DE2E6]/45 bg-[#04121F]/94 p-3.5 text-xs backdrop-blur-xl shadow-[0_20px_50px_rgba(2,10,18,0.8)] sm:bottom-16">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#2DE2E6]">
                  {t("legend.reservoirs")}
                </div>
                <div className="mt-1 font-display text-lg text-[#ECF6FA]">
                  {getRegionName(activeReservoir.name, language)}
                </div>
              </div>
              <button
                type="button"
                aria-label={t("close")}
                onClick={() => setActiveReservoir(null)}
                className="rounded px-1.5 py-0.5 text-sm text-[#9BB4C7] hover:text-[#ECF6FA]"
              >
                ×
              </button>
            </div>
            <div className="mt-2 space-y-1 text-[11px] text-[#9BB4C7]">
              {activeReservoir.district ? (
                <div>
                  {t("levels.district")}: <strong className="text-[#ECF6FA]">{activeReservoir.district}</strong>
                </div>
              ) : null}
              <div>
                {t("sourceLabel")}: <span className="text-[#7FF3F6]">{activeReservoir.source}</span>
              </div>
            </div>
          </div>
        ) : null}

        {/* Left HUD Column: Breadcrumb + Search + FindMyVillage + Collapsible LayerPanel */}
        <div className="pointer-events-none absolute top-16 left-3 z-30 flex max-w-[calc(100vw-24px)] flex-col items-start gap-2.5 sm:top-20 sm:left-5 lg:max-w-[calc(100vw-430px)]">
          <div className="pointer-events-auto relative z-30 flex w-full flex-col gap-2.5">
            <Breadcrumb
              hierarchy={hierarchy}
              mode={mode}
              onSelectNode={onRegionSelect}
            />
            <div className="flex flex-wrap items-center gap-2">
              <SearchBox
                hierarchy={hierarchy}
                mode={mode}
                onSelectNode={onRegionSelect}
              />
              <FindMyVillage
                hierarchy={hierarchy}
                mode={mode}
                onLocated={onRegionSelect}
              />
            </div>
          </div>

          <div className="pointer-events-auto relative z-10">
            <LayerPanel supports3D={supports3D} hasCropDemandLayer={Boolean(choroplethGeoJson)} />
          </div>
        </div>

        {/* Bottom-left Legend & Mini-Map */}
        <div className="pointer-events-none absolute bottom-10 left-3 z-20 hidden sm:left-5 lg:block">
          <div className="pointer-events-auto flex items-end gap-3">
            <Legend choroplethRange={showChoropleth ? choroplethStats.legendRange : null} />

            {/* Lightweight SVG Mini-Map Overview */}
            <div
              aria-hidden="true"
              className="hidden rounded-lg border border-[#8FD6E8]/20 bg-[#04121F]/88 p-2 backdrop-blur-xl xl:block"
            >
              <svg viewBox="0 0 120 96" className="h-20 w-24">
                <rect width="120" height="96" fill="#020A12" rx="4" />
                <path
                  d="M 18 78 L 28 52 L 50 42 L 72 32 L 96 14 L 106 20 L 84 44 L 66 56 L 52 84 Z"
                  fill="#0B243B"
                  stroke="#0FA3B1"
                  strokeWidth="1"
                />
                <rect
                  x={miniRect.x}
                  y={miniRect.y}
                  width={miniRect.width}
                  height={miniRect.height}
                  fill="rgba(45, 226, 230, 0.16)"
                  stroke="#2DE2E6"
                  strokeWidth="1.2"
                />
              </svg>
            </div>
          </div>
        </div>

        {/* Quick Compass & State Reset Controls */}
        <div className="pointer-events-auto absolute right-14 bottom-20 z-20 flex items-center gap-2 lg:top-20 lg:right-[412px] lg:bottom-auto">
          <button
            type="button"
            title={t("controls.resetCompass")}
            aria-label={t("controls.resetCompass")}
            onClick={handleResetNorth}
            className="flex h-8 w-8 items-center justify-center rounded-md border border-[#8FD6E8]/25 bg-[#04121F]/88 text-[#9BB4C7] backdrop-blur-md transition-colors hover:border-[#2DE2E6] hover:text-[#2DE2E6]"
          >
            <Compass className="h-4 w-4" aria-hidden="true" />
          </button>
          {mode !== "farmer" ? (
            <button
              type="button"
              title={t("controls.resetView")}
              aria-label={t("controls.resetView")}
              onClick={handleResetView}
              className="flex h-8 items-center gap-1.5 rounded-md border border-[#8FD6E8]/25 bg-[#04121F]/88 px-2.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#9BB4C7] backdrop-blur-md transition-colors hover:border-[#2DE2E6] hover:text-[#2DE2E6]"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">{t("controls.resetView")}</span>
            </button>
          ) : null}
        </div>

        {/* Right Side / Mobile Bottom-Sheet Detail Panel */}
        {!hideRegionPanel ? (
          <div className="pointer-events-none fixed inset-x-0 bottom-0 z-30 lg:absolute lg:inset-x-auto lg:top-20 lg:right-5 lg:bottom-5">
            <div className="pointer-events-auto h-full">
              <RegionPanel
                hierarchy={hierarchy}
                mode={mode}
                onSelectNode={onRegionSelect}
              />
            </div>
          </div>
        ) : null}
      </div>

      {dataError ? (
        <div
          role="alert"
          className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-md border border-[#FFB454]/50 bg-[#04121F]/95 px-4 py-2 text-xs text-[#FFB454]"
        >
          {dataError}
        </div>
      ) : null}
    </div>
  );
}
