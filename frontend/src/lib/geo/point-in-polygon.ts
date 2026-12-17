import { booleanPointInPolygon, distance, point } from "@turf/turf";
import type {
  DistrictNode,
  GeolocationLookupResult,
  MandalNode,
  VillageNode,
} from "./types";
import type { IndexedHierarchy } from "./hierarchy";

type BoundaryCollection = GeoJSON.FeatureCollection<
  GeoJSON.Polygon | GeoJSON.MultiPolygon | GeoJSON.Point,
  { lgdCode: number; parentLgd?: number; approximate?: boolean }
>;

let districtsLookupCache: BoundaryCollection | null = null;
const mandalLookupCache = new Map<number, BoundaryCollection>();
const villageLookupCache = new Map<number, BoundaryCollection | null>();

async function fetchJsonOrNull<T>(url: string): Promise<T | null> {
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export async function lookupPointInAndhraPradesh(
  lon: number,
  lat: number,
  indexed: IndexedHierarchy
): Promise<GeolocationLookupResult> {
  const pt = point([lon, lat]);

  if (!districtsLookupCache) {
    districtsLookupCache = await fetchJsonOrNull<BoundaryCollection>(
      "/data/lookup/districts.geojson"
    );
  }

  let district: DistrictNode | null = null;
  if (districtsLookupCache) {
    for (const f of districtsLookupCache.features) {
      if (
        (f.geometry.type === "Polygon" || f.geometry.type === "MultiPolygon") &&
        booleanPointInPolygon(pt, f as GeoJSON.Feature<GeoJSON.Polygon | GeoJSON.MultiPolygon>)
      ) {
        district = indexed.districtByLgd.get(Number(f.properties.lgdCode)) ?? null;
        break;
      }
    }
  }

  if (!district) {
    return {
      district: null,
      mandal: null,
      village: null,
      approximate: true,
      coordinates: [lon, lat],
    };
  }

  if (!mandalLookupCache.has(district.lgdCode)) {
    const mData = await fetchJsonOrNull<BoundaryCollection>(
      `/data/lookup/mandals/${district.lgdCode}.geojson`
    );
    if (mData) mandalLookupCache.set(district.lgdCode, mData);
  }

  let mandal: MandalNode | null = null;
  const mandalFeatures = mandalLookupCache.get(district.lgdCode);
  if (mandalFeatures) {
    for (const f of mandalFeatures.features) {
      if (
        (f.geometry.type === "Polygon" || f.geometry.type === "MultiPolygon") &&
        booleanPointInPolygon(pt, f as GeoJSON.Feature<GeoJSON.Polygon | GeoJSON.MultiPolygon>)
      ) {
        mandal = indexed.mandalByLgd.get(Number(f.properties.lgdCode)) ?? null;
        break;
      }
    }
  }

  if (!villageLookupCache.has(district.lgdCode)) {
    const vData = await fetchJsonOrNull<BoundaryCollection>(
      `/data/lookup/villages/${district.lgdCode}.geojson`
    );
    villageLookupCache.set(district.lgdCode, vData);
  }

  let village: VillageNode | null = null;
  let approximate = false;
  const villageFeatures = villageLookupCache.get(district.lgdCode);

  if (villageFeatures) {
    for (const f of villageFeatures.features) {
      if (
        (f.geometry.type === "Polygon" || f.geometry.type === "MultiPolygon") &&
        booleanPointInPolygon(pt, f as GeoJSON.Feature<GeoJSON.Polygon | GeoJSON.MultiPolygon>)
      ) {
        village = indexed.villageByLgd.get(Number(f.properties.lgdCode)) ?? null;
        approximate = Boolean(village?.approximate);
        break;
      }
    }

    // Fallback to nearest village point if outside polygon coverage or point-only village
    if (!village && mandal && mandal.villages.length > 0) {
      let bestDist = Infinity;
      for (const cand of mandal.villages) {
        const d = distance(pt, point(cand.centroid), { units: "kilometers" });
        if (d < bestDist) {
          bestDist = d;
          village = cand;
        }
      }
      approximate = true;
    }
  } else {
    approximate = true;
  }

  return {
    district,
    mandal,
    village,
    approximate,
    coordinates: [lon, lat],
  };
}
