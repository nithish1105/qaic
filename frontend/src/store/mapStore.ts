import { create } from "zustand";
import type { Locale } from "@/i18n/config";
import type { HoveredRegion, MapLayerId, RegionLevel } from "@/lib/geo/types";

export interface MapState {
  selectedRegionId: string;
  level: RegionLevel;
  selectedDistrictLgd: number | null;
  selectedMandalLgd: number | null;
  selectedVillageLgd: number | null;
  hoveredRegion: HoveredRegion | null;
  activeLayers: Record<MapLayerId, boolean>;
  language: Locale;
  pitchEnabled: boolean;
  viewMode: "map" | "list";
  flyNonce: number;

  selectRegion: (params: {
    id: string;
    level: RegionLevel;
    districtLgd?: number | null;
    mandalLgd?: number | null;
    villageLgd?: number | null;
    triggerFly?: boolean;
  }) => void;
  resetToState: () => void;
  toggleLayer: (layer: MapLayerId) => void;
  setEnabledLayers: (layers: MapLayerId[]) => void;
  setLanguage: (locale: Locale) => void;
  setHoveredRegion: (region: HoveredRegion | null) => void;
  setPitchEnabled: (enabled: boolean) => void;
  setViewMode: (mode: "map" | "list") => void;
}

const DEFAULT_LAYERS: Record<MapLayerId, boolean> = {
  boundaries: true,
  rivers: true,
  reservoirs: true,
  commandAreas: false,
  waterStress: false,
  cropDemand: false,
  sensors: false,
};

export const useMapStore = create<MapState>((set) => ({
  selectedRegionId: "state-28",
  level: "state",
  selectedDistrictLgd: null,
  selectedMandalLgd: null,
  selectedVillageLgd: null,
  hoveredRegion: null,
  activeLayers: { ...DEFAULT_LAYERS },
  language: "en",
  pitchEnabled: true,
  viewMode: "map",
  flyNonce: 0,

  selectRegion: ({
    id,
    level,
    districtLgd = null,
    mandalLgd = null,
    villageLgd = null,
    triggerFly = true,
  }) =>
    set((state) => ({
      selectedRegionId: id,
      level,
      selectedDistrictLgd: districtLgd,
      selectedMandalLgd: mandalLgd,
      selectedVillageLgd: villageLgd,
      flyNonce: triggerFly ? state.flyNonce + 1 : state.flyNonce,
    })),

  resetToState: () =>
    set((state) => ({
      selectedRegionId: "state-28",
      level: "state",
      selectedDistrictLgd: null,
      selectedMandalLgd: null,
      selectedVillageLgd: null,
      flyNonce: state.flyNonce + 1,
    })),

  toggleLayer: (layer) =>
    set((state) => ({
      activeLayers: {
        ...state.activeLayers,
        [layer]: !state.activeLayers[layer],
      },
    })),

  setEnabledLayers: (layers) =>
    set(() => {
      const next: Record<MapLayerId, boolean> = {
        boundaries: false,
        rivers: false,
        reservoirs: false,
        commandAreas: false,
        waterStress: false,
        cropDemand: false,
        sensors: false,
      };
      for (const l of layers) next[l] = true;
      return { activeLayers: next };
    }),

  setLanguage: (language) => set({ language }),
  setHoveredRegion: (hoveredRegion) => set({ hoveredRegion }),
  setPitchEnabled: (pitchEnabled) => set({ pitchEnabled }),
  setViewMode: (viewMode) => set({ viewMode }),
}));
