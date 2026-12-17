import type {
  AnyRegionNode,
  DistrictNode,
  HierarchyData,
  MandalNode,
  ReservoirMarker,
  SearchEntry,
  VillageNode,
} from "./types";

export interface IndexedHierarchy {
  raw: HierarchyData;
  byId: Map<string, AnyRegionNode>;
  districtByLgd: Map<number, DistrictNode>;
  mandalByLgd: Map<number, MandalNode>;
  villageByLgd: Map<number, VillageNode>;
  searchEntries: SearchEntry[];
}

let cachedHierarchyPromise: Promise<IndexedHierarchy> | null = null;
let cachedReservoirsPromise: Promise<ReservoirMarker[]> | null = null;

export function indexHierarchy(data: HierarchyData): IndexedHierarchy {
  const byId = new Map<string, AnyRegionNode>();
  const districtByLgd = new Map<number, DistrictNode>();
  const mandalByLgd = new Map<number, MandalNode>();
  const villageByLgd = new Map<number, VillageNode>();
  const searchEntries: SearchEntry[] = [];

  byId.set(data.state.id, data.state);

  for (const dist of data.state.districts) {
    byId.set(dist.id, dist);
    districtByLgd.set(dist.lgdCode, dist);
    searchEntries.push({
      id: dist.id,
      lgdCode: dist.lgdCode,
      level: "district",
      nameEn: dist.name.en,
      nameTe: dist.name.te,
      nameHi: dist.name.hi,
      nameTa: dist.name.ta,
      parentPathEn: data.state.name.en,
      parentPathTe: data.state.name.te,
      distLgd: dist.lgdCode,
    });

    for (const mandal of dist.mandals) {
      byId.set(mandal.id, mandal);
      mandalByLgd.set(mandal.lgdCode, mandal);
      searchEntries.push({
        id: mandal.id,
        lgdCode: mandal.lgdCode,
        level: "mandal",
        nameEn: mandal.name.en,
        nameTe: mandal.name.te,
        nameHi: mandal.name.hi,
        nameTa: mandal.name.ta,
        parentPathEn: dist.name.en,
        parentPathTe: dist.name.te,
        distLgd: dist.lgdCode,
        mandalLgd: mandal.lgdCode,
      });

      for (const village of mandal.villages) {
        byId.set(village.id, village);
        villageByLgd.set(village.lgdCode, village);
        searchEntries.push({
          id: village.id,
          lgdCode: village.lgdCode,
          level: "village",
          nameEn: village.name.en,
          nameTe: village.name.te,
          nameHi: village.name.hi,
          nameTa: village.name.ta,
          parentPathEn: `${mandal.name.en} · ${dist.name.en}`,
          parentPathTe: `${mandal.name.te} · ${dist.name.te}`,
          distLgd: dist.lgdCode,
          mandalLgd: mandal.lgdCode,
          approximate: village.approximate,
        });
      }
    }
  }

  return {
    raw: data,
    byId,
    districtByLgd,
    mandalByLgd,
    villageByLgd,
    searchEntries,
  };
}

export async function loadHierarchy(): Promise<IndexedHierarchy> {
  if (!cachedHierarchyPromise) {
    cachedHierarchyPromise = fetch("/data/hierarchy.json")
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to load hierarchy (${res.status})`);
        return res.json() as Promise<HierarchyData>;
      })
      .then(indexHierarchy)
      .catch((err) => {
        cachedHierarchyPromise = null;
        throw err;
      });
  }
  return cachedHierarchyPromise;
}

export async function loadReservoirs(): Promise<ReservoirMarker[]> {
  if (!cachedReservoirsPromise) {
    cachedReservoirsPromise = fetch("/data/reservoirs.geojson")
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to load reservoirs (${res.status})`);
        return res.json();
      })
      .then((fc: GeoJSON.FeatureCollection<GeoJSON.Point>) =>
        (fc.features || []).map((f) => {
          const p = (f.properties || {}) as Record<string, unknown>;
          const en = String(p.nameEn || "Reservoir");
          return {
            id: String(p.id || en),
            code: String(p.code || ""),
            name: {
              en,
              te: String(p.nameTe || en),
              hi: String(p.nameHi || en),
              ta: String(p.nameTa || en),
            },
            district: String(p.district || ""),
            status: String(p.status || ""),
            major: Boolean(p.major),
            source: String(p.source || "India-WRIS"),
            coordinates: f.geometry.coordinates as [number, number],
          };
        })
      )
      .catch((err) => {
        cachedReservoirsPromise = null;
        throw err;
      });
  }
  return cachedReservoirsPromise;
}

export function getAncestryChain(
  indexed: IndexedHierarchy,
  regionId: string
): AnyRegionNode[] {
  const node = indexed.byId.get(regionId);
  if (!node) return [indexed.raw.state];
  if (node.level === "state") return [indexed.raw.state];
  if (node.level === "district") return [indexed.raw.state, node];
  if (node.level === "mandal") {
    const dist = indexed.districtByLgd.get(node.parentLgd);
    return dist ? [indexed.raw.state, dist, node] : [indexed.raw.state, node];
  }
  const mandal = indexed.mandalByLgd.get(node.parentLgd);
  const dist = indexed.districtByLgd.get(node.distLgd);
  return [
    indexed.raw.state,
    ...(dist ? [dist] : []),
    ...(mandal ? [mandal] : []),
    node,
  ];
}
