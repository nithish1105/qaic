import type { Locale } from "@/i18n/config";

export type RegionLevel = "state" | "district" | "mandal" | "village";

export type MapMode = "admin" | "farmer" | "public";

export type MapLayerId =
  | "boundaries"
  | "rivers"
  | "reservoirs"
  | "commandAreas"
  | "waterStress"
  | "cropDemand"
  | "sensors";

export interface LocalizedNames {
  en: string;
  te: string;
  hi: string;
  ta: string;
}

export interface VillageNode {
  id: string;
  lgdCode: number;
  parentLgd: number;
  distLgd: number;
  level: "village";
  name: LocalizedNames;
  centroid: [number, number];
  bbox: [number, number, number, number];
  areaSqKm: number;
  demoStressIndex: number;
  geometryType: "polygon" | "point";
  approximate: boolean;
}

export interface MandalNode {
  id: string;
  lgdCode: number;
  parentLgd: number;
  level: "mandal";
  name: LocalizedNames;
  centroid: [number, number];
  bbox: [number, number, number, number];
  areaSqKm: number;
  demoStressIndex: number;
  hasVillagePolygons: boolean;
  villages: VillageNode[];
}

export interface DistrictNode {
  id: string;
  lgdCode: number;
  level: "district";
  name: LocalizedNames;
  centroid: [number, number];
  bbox: [number, number, number, number];
  areaSqKm: number;
  demoStressIndex: number;
  mandals: MandalNode[];
}

export interface StateNode {
  id: string;
  lgdCode: number;
  level: "state";
  name: LocalizedNames;
  centroid: [number, number];
  bbox: [number, number, number, number];
  areaSqKm: number;
  demoStressIndex: number;
  districts: DistrictNode[];
}

export interface HierarchyData {
  generatedAt: string;
  sources: string[];
  sampleVillageDistrictLgd: number;
  state: StateNode;
}

export type AnyRegionNode = StateNode | DistrictNode | MandalNode | VillageNode;

export interface SearchEntry {
  id: string;
  lgdCode: number;
  level: Exclude<RegionLevel, "state">;
  nameEn: string;
  nameTe: string;
  nameHi: string;
  nameTa: string;
  parentPathEn: string;
  parentPathTe: string;
  distLgd: number;
  mandalLgd?: number;
  approximate?: boolean;
}

export interface HoveredRegion {
  id: string;
  lgdCode: number;
  level: RegionLevel;
  name: LocalizedNames;
  demoStressIndex: number;
  approximate?: boolean;
  demandPerHaM3?: number | null;
  totalDemandM3?: number | null;
  reachPosition?: string | null;
  hasComputedDemand?: boolean;
  choroplethMode?: "demand_per_ha" | "total_demand" | "stress";
  x: number;
  y: number;
}

export interface ReservoirMarker {
  id: string;
  code: string;
  name: LocalizedNames;
  district: string;
  status: string;
  major: boolean;
  source: string;
  coordinates: [number, number];
}

export interface GeolocationLookupResult {
  district: DistrictNode | null;
  mandal: MandalNode | null;
  village: VillageNode | null;
  approximate: boolean;
  coordinates: [number, number];
}

export type ActiveLanguage = Locale;
