#!/usr/bin/env node
/**
 * Q-WATER AP Vector Tile & Hierarchy Pipeline (Zero-Native-Dependency Node Builder)
 *
 * Reads open Andhra Pradesh boundary & hydrology datasets from data/raw/ (when present)
 * or falls back to the bundled single-district sample dataset in data/sample/.
 *
 * Outputs into frontend/public/data/:
 *   - ap-admin.pmtiles      (districts z4-10, mandals z6-12, villages z9-13, village_points z9-13)
 *   - ap-hydro.pmtiles      (command_areas z4-11, rivers z4-12, canals z5-13, reservoirs z5-13)
 *   - hierarchy.json        (State > District > Mandal > Village tree with EN/TE/HI/TA & LGD codes)
 *   - reservoirs.geojson    (Glowing point markers for major AP dams, barrages & reservoirs)
 *   - lookup/districts.geojson, lookup/mandals/<dist>.geojson, lookup/villages/<dist>.geojson
 */

import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const FRONTEND_NODE_MODULES = path.join(ROOT, "frontend", "node_modules");
const require = createRequire(import.meta.url);

// Resolve packages installed in frontend/node_modules cleanly from repo root
const turf = require(path.join(FRONTEND_NODE_MODULES, "@turf/turf"));
const vtpbf = require(path.join(FRONTEND_NODE_MODULES, "vt-pbf"));
const { default: GeoJSONVT } = await import(
  path.join(FRONTEND_NODE_MODULES, "geojson-vt/src/index.js")
);
const { PMTiles, Compression, TileType, zxyToTileId } = await import(
  path.join(FRONTEND_NODE_MODULES, "pmtiles/dist/esm/index.js")
);

const RAW_DIR = path.join(ROOT, "data", "raw");
const SAMPLE_DIR = path.join(ROOT, "data", "sample");
const OUT_DIR = path.join(ROOT, "frontend", "public", "data");
const LOOKUP_DIR = path.join(OUT_DIR, "lookup");
const MANDAL_LOOKUP_DIR = path.join(LOOKUP_DIR, "mandals");
const VILLAGE_LOOKUP_DIR = path.join(LOOKUP_DIR, "villages");

const USE_SAMPLE_ONLY = process.argv.includes("--sample");
const WRITE_SAMPLE = process.argv.includes("--write-sample");

// Official 26 AP district multilingual alias bridge (fallback when Wikidata omits Hindi or uses spelling variants)
const DISTRICT_ALIAS_MAP = new Map([
  ["502", { key: "ananthapuramu", hi: "अनंतपुर जिला", te: "అనంతపురం జిల్లా", ta: "ஆனந்தபூர் மாவட்டம்" }],
  ["504", { key: "ysrkadapa", hi: "वाईएसआर कडप्पा जिला", te: "వైఎస్ఆర్ కడప జిల్లా", ta: "கடப்பா மாவட்டம்" }],
  ["515", { key: "sripottisriramulunellore", hi: "श्री पोट्टी श्रीरामुलु नेल्लोर जिला", te: "శ్రీ పొట్టి శ్రీరాములు నెల్లూరు జిల్లా", ta: "நெல்லூர் மாவட்டம்" }],
  ["747", { key: "drbrambedkarkonaseema", hi: "डॉ. बी.आर. अंबेडकर कोनसीमा जिला", te: "డాక్టర్ బి.ఆర్. అంబేద్కర్ కోనసీమ జిల్లా", ta: "கொனசீமா மாவட்டம்" }],
  ["520", { key: "visakhapatnam", hi: "विशाखापत्तनम जिला", te: "విశాఖపట్నం జిల్లా", ta: "விசாகப்பட்டினம் மாவட்டம்" }],
  ["749", { key: "ntr", hi: "एनटीआर जिला", te: "ఎన్టీఆర్ జిల్లా", ta: "என் டி ஆர் மாவட்டம்" }],
  ["743", { key: "parvathipurammanyam", hi: "पार्वतीपुरम मन्यम जिला", te: "పార్వతీపురం మన్యం జిల్లా", ta: "பார்வதிபுரம் மண்யம் மாவட்டம்" }],
]);

const STATE_INFO = {
  id: "state-28",
  lgdCode: 28,
  level: "state",
  name: {
    en: "Andhra Pradesh",
    te: "ఆంధ్రప్రదేశ్",
    hi: "आंध्र प्रदेश",
    ta: "ஆந்திரப் பிரதேசம்",
  },
};

const AP_BBOX = [76.7, 12.55, 84.8, 19.2]; // [west, south, east, north]

function readJson(filePath) {
  return JSON.parse(fs.readFileSync(filePath, "utf8"));
}

function readDataset(rawRel, sampleRel) {
  const rawPath = path.join(RAW_DIR, rawRel);
  const samplePath = path.join(SAMPLE_DIR, sampleRel);
  if (!USE_SAMPLE_ONLY && fs.existsSync(rawPath)) {
    return { data: readJson(rawPath), source: rawPath };
  }
  if (fs.existsSync(samplePath)) {
    return { data: readJson(samplePath), source: samplePath };
  }
  return { data: null, source: null };
}

function normName(s) {
  return String(s || "")
    .toLowerCase()
    .replace(/\s+(district|mandal)$/i, "")
    .replace(/[^a-z0-9]/g, "");
}

function cleanDisplayName(s, suffixRegex) {
  return String(s || "")
    .replace(suffixRegex, "")
    .replace(/\s+/g, " ")
    .trim();
}

function roundCoord(n) {
  return Number(Number(n).toFixed(5));
}

function roundBbox(b) {
  return [roundCoord(b[0]), roundCoord(b[1]), roundCoord(b[2]), roundCoord(b[3])];
}

function computeDemoStress(seedNum) {
  // Deterministic illustrative index in [0.22, 0.88] clearly flagged as Demo data in UI
  const x = Math.sin(seedNum * 12.9898 + 78.233) * 43758.5453;
  const frac = x - Math.floor(x);
  return Number((0.22 + frac * 0.66).toFixed(2));
}

function parseWktPoint(wkt) {
  const m = /Point\(([-0-9.]+)\s+([-0-9.]+)\)/i.exec(String(wkt || ""));
  if (!m) return null;
  return [Number(m[1]), Number(m[2])];
}

function inApBbox([lon, lat]) {
  return lon >= AP_BBOX[0] && lon <= AP_BBOX[2] && lat >= AP_BBOX[1] && lat <= AP_BBOX[3];
}

function coordsIntersectAp(geom) {
  if (!geom || !geom.coordinates) return false;
  const stack = [geom.coordinates];
  while (stack.length) {
    const cur = stack.pop();
    if (Array.isArray(cur) && typeof cur[0] === "number" && typeof cur[1] === "number") {
      if (inApBbox(cur)) return true;
    } else if (Array.isArray(cur)) {
      for (const item of cur) stack.push(item);
    }
  }
  return false;
}

// ---------- Varint & PMTiles v3 Binary Encoder ----------
function writeVarint(bufArr, val) {
  let v = val;
  while (v >= 0x80) {
    bufArr.push((v & 0x7f) | 0x80);
    v = Math.floor(v / 128);
  }
  bufArr.push(v & 0x7f);
}

function encodeDirectory(entries) {
  const bytes = [];
  writeVarint(bytes, entries.length);
  let lastId = 0;
  for (const e of entries) {
    writeVarint(bytes, e.tileId - lastId);
    lastId = e.tileId;
  }
  for (const e of entries) writeVarint(bytes, e.runLength);
  for (const e of entries) writeVarint(bytes, e.length);
  for (let i = 0; i < entries.length; i += 1) {
    const e = entries[i];
    if (
      i > 0 &&
      entries[i - 1].runLength > 0 &&
      e.offset === entries[i - 1].offset + entries[i - 1].length
    ) {
      writeVarint(bytes, 0);
    } else {
      writeVarint(bytes, e.offset + 1);
    }
  }
  return zlib.gzipSync(Buffer.from(bytes));
}

function lonLatToTile(lon, lat, z) {
  const n = 2 ** z;
  const x = Math.max(0, Math.min(n - 1, Math.floor(((lon + 180) / 360) * n)));
  const rad = (Math.max(-85.0511, Math.min(85.0511, lat)) * Math.PI) / 180;
  const y = Math.max(
    0,
    Math.min(
      n - 1,
      Math.floor(((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * n)
    )
  );
  return [x, y];
}

function buildPMTilesArchive({ outPath, layers, bounds, center }) {
  // layers: [{ name, geojson, minzoom, maxzoom, tolerance, fields }]
  const tileIndexes = layers.map((l) => ({
    ...l,
    vt: new GeoJSONVT(l.geojson, {
      maxZoom: l.maxzoom,
      indexMaxZoom: Math.min(l.maxzoom, 9),
      indexMaxPoints: 100000,
      tolerance: l.tolerance ?? 3,
      extent: 4096,
      buffer: 64,
    }),
  }));

  const minZoom = Math.min(...layers.map((l) => l.minzoom));
  const maxZoom = Math.max(...layers.map((l) => l.maxzoom));

  const tilePayloads = [];
  for (let z = minZoom; z <= maxZoom; z += 1) {
    const [xMin, yMax] = lonLatToTile(bounds[0], bounds[1], z);
    const [xMax, yMin] = lonLatToTile(bounds[2], bounds[3], z);

    for (let x = xMin; x <= xMax; x += 1) {
      for (let y = yMin; y <= yMax; y += 1) {
        const layerMap = {};
        let hasFeatures = false;

        for (const l of tileIndexes) {
          if (z < l.minzoom || z > l.maxzoom) continue;
          const tile = l.vt.getTile(z, x, y);
          if (tile && tile.features && tile.features.length > 0) {
            layerMap[l.name] = tile;
            hasFeatures = true;
          }
        }

        if (!hasFeatures) continue;
        const rawPbf = Buffer.from(vtpbf.fromGeojsonVt(layerMap));
        const gzPbf = zlib.gzipSync(rawPbf);
        const tileId = zxyToTileId(z, x, y);
        tilePayloads.push({ tileId, gzPbf });
      }
    }
  }

  // PMTiles v3 requires ascending tileId order for clustered archives
  tilePayloads.sort((a, b) => a.tileId - b.tileId);

  const entries = [];
  let cursorOffset = 0;
  const dataChunks = [];
  for (const tp of tilePayloads) {
    entries.push({
      tileId: tp.tileId,
      offset: cursorOffset,
      length: tp.gzPbf.length,
      runLength: 1,
    });
    dataChunks.push(tp.gzPbf);
    cursorOffset += tp.gzPbf.length;
  }
  const tileDataBuffer = Buffer.concat(dataChunks);

  const metadataJson = Buffer.from(
    JSON.stringify({
      name: path.basename(outPath, ".pmtiles"),
      format: "pbf",
      vector_layers: layers.map((l) => ({
        id: l.name,
        minzoom: l.minzoom,
        maxzoom: l.maxzoom,
        fields: l.fields || {},
      })),
    })
  );
  const metadataGz = zlib.gzipSync(metadataJson);

  let rootDirGz = encodeDirectory(entries);
  let leafDirBuffer = Buffer.alloc(0);

  // Split into leaf directories automatically when root exceeds 14 KB so initial 16 KB range read succeeds
  if (rootDirGz.length > 14000) {
    const chunkSize = 1800;
    const rootEntries = [];
    const leafChunks = [];
    let leafOffset = 0;
    for (let i = 0; i < entries.length; i += chunkSize) {
      const slice = entries.slice(i, i + chunkSize);
      const leafGz = encodeDirectory(slice);
      rootEntries.push({
        tileId: slice[0].tileId,
        offset: leafOffset,
        length: leafGz.length,
        runLength: 0,
      });
      leafChunks.push(leafGz);
      leafOffset += leafGz.length;
    }
    leafDirBuffer = Buffer.concat(leafChunks);
    rootDirGz = encodeDirectory(rootEntries);
  }

  const headerSize = 127;
  const rootDirOffset = headerSize;
  const metadataOffset = rootDirOffset + rootDirGz.length;
  const leafDirOffset = metadataOffset + metadataGz.length;
  const tileDataOffset = leafDirOffset + leafDirBuffer.length;

  const headerBuf = Buffer.alloc(headerSize);
  headerBuf.write("PMTiles", 0, "ascii");
  headerBuf.writeUInt8(3, 7);
  const view = new DataView(headerBuf.buffer, headerBuf.byteOffset, headerBuf.byteLength);
  view.setBigUint64(8, BigInt(rootDirOffset), true);
  view.setBigUint64(16, BigInt(rootDirGz.length), true);
  view.setBigUint64(24, BigInt(metadataOffset), true);
  view.setBigUint64(32, BigInt(metadataGz.length), true);
  view.setBigUint64(40, BigInt(leafDirBuffer.length ? leafDirOffset : 0), true);
  view.setBigUint64(48, BigInt(leafDirBuffer.length), true);
  view.setBigUint64(56, BigInt(tileDataOffset), true);
  view.setBigUint64(64, BigInt(tileDataBuffer.length), true);
  view.setBigUint64(72, BigInt(entries.length), true);
  view.setBigUint64(80, BigInt(entries.length), true);
  view.setBigUint64(88, BigInt(entries.length), true);
  headerBuf.writeUInt8(1, 96); // clustered
  headerBuf.writeUInt8(Compression.Gzip, 97);
  headerBuf.writeUInt8(Compression.Gzip, 98);
  headerBuf.writeUInt8(TileType.Mvt, 99);
  headerBuf.writeUInt8(minZoom, 100);
  headerBuf.writeUInt8(maxZoom, 101);
  view.setInt32(102, Math.round(bounds[0] * 1e7), true);
  view.setInt32(106, Math.round(bounds[1] * 1e7), true);
  view.setInt32(110, Math.round(bounds[2] * 1e7), true);
  view.setInt32(114, Math.round(bounds[3] * 1e7), true);
  headerBuf.writeUInt8(center.zoom, 118);
  view.setInt32(119, Math.round(center.lon * 1e7), true);
  view.setInt32(123, Math.round(center.lat * 1e7), true);

  const archiveBuffer = Buffer.concat([
    headerBuf,
    rootDirGz,
    metadataGz,
    leafDirBuffer,
    tileDataBuffer,
  ]);
  fs.writeFileSync(outPath, archiveBuffer);
  return { bytes: archiveBuffer.length, tiles: entries.length };
}

async function verifyPMTiles(filePath) {
  const buf = fs.readFileSync(filePath);
  const fileSource = {
    getKey: () => filePath,
    getBytes: async (offset, length) => ({
      data: buf.buffer.slice(buf.byteOffset + offset, buf.byteOffset + offset + length),
    }),
  };
  const archive = new PMTiles(fileSource, undefined, async (data, comp) => {
    if (comp === Compression.Gzip) {
      const res = zlib.gunzipSync(Buffer.from(data));
      return res.buffer.slice(res.byteOffset, res.byteOffset + res.byteLength);
    }
    return data;
  });
  const header = await archive.getHeader();
  const meta = await archive.getMetadata();
  const sampleTile = await archive.getZxy(header.centerZoom, ...lonLatToTile(header.centerLon, header.centerLat, header.centerZoom));
  return {
    specVersion: header.specVersion,
    minZoom: header.minZoom,
    maxZoom: header.maxZoom,
    numTiles: header.numAddressedTiles,
    layers: meta?.vector_layers?.map((l) => l.id) || [],
    sampleTileBytes: sampleTile?.data?.byteLength || 0,
  };
}

// ---------- Main Pipeline ----------
async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.mkdirSync(MANDAL_LOOKUP_DIR, { recursive: true });
  fs.mkdirSync(VILLAGE_LOOKUP_DIR, { recursive: true });

  console.log("Q-WATER AP GIS Pipeline starting...");

  // 1. Load administrative datasets (raw preferred, sample fallback)
  const stateRes = readDataset("lgd_ap_state.geojson", "ap_state.geojson");
  const distRes = readDataset("lgd_ap_districts.geojson", "ap_districts.geojson");
  const subRes = readDataset("ap_subdistricts.geojson", "ap_mandals.geojson");
  const vilRes = readDataset("lgd_krishna_villages.geojson", "krishna_villages.geojson");

  if (!distRes.data || !subRes.data) {
    throw new Error("Missing districts or subdistricts boundary files in data/raw or data/sample.");
  }

  console.log("Sources:");
  console.log(" - districts:", path.relative(ROOT, distRes.source));
  console.log(" - mandals:", path.relative(ROOT, subRes.source));
  console.log(" - villages:", vilRes.source ? path.relative(ROOT, vilRes.source) : "none (point fallback only)");

  // 2. Load Wikidata multilingual label packs
  const wDist = readDataset("wikidata_ap_districts.json", "wikidata_ap_districts.json").data;
  const wMandal = readDataset("wikidata_ap_mandals.json", "wikidata_ap_mandals.json").data;
  const wVillages = readDataset("wikidata_krishna_villages.json", "wikidata_krishna_villages.json").data;
  const wDams1 = readDataset("wikidata_extra_dams.json", "wikidata_extra_dams.json").data;
  const wDams2 = readDataset("wikidata_named_dams.json", "wikidata_named_dams.json").data;
  const wDamsAll = readDataset("wikidata_ap_reservoirs.json", "wikidata_ap_reservoirs.json").data;

  const wDistMap = new Map();
  for (const b of wDist?.results?.bindings || []) {
    wDistMap.set(normName(b.en?.value), b);
  }

  const wMandalByCode = new Map();
  const wMandalByName = new Map();
  for (const b of wMandal?.results?.bindings || []) {
    if (b.census?.value) wMandalByCode.set(String(Number(b.census.value)), b);
    if (b.en?.value) wMandalByName.set(normName(b.en.value), b);
  }

  const wVilByCode = new Map();
  const wVilByName = new Map();
  for (const b of wVillages?.results?.bindings || []) {
    if (b.census?.value) wVilByCode.set(String(Number(b.census.value)), b);
    if (b.en?.value) wVilByName.set(normName(b.en.value), b);
  }

  // 3. Process Districts (dynamically read from data!)
  const districtFeatures = [];
  const districtNodes = [];
  const districtLookupFeatures = [];
  const districtByLgd = new Map();

  for (const feat of distRes.data.features) {
    const p = feat.properties || {};
    const distLgd = Number(p.dist_lgd || p.Dist_LGD || p.lgdCode || 0);
    const rawName = String(p.dtname || p.Dist || p.district_name || p.name || "").trim();
    if (!distLgd || !rawName) continue;

    const alias = DISTRICT_ALIAS_MAP.get(String(distLgd));
    const wHit = wDistMap.get(alias?.key || normName(rawName));

    const names = {
      en: rawName === "Ntr" ? "NTR" : rawName === "Spsr Nellore" ? "SPSR Nellore" : rawName === "Y.S.R." ? "YSR Kadapa" : rawName === "Visakhapatanam" ? "Visakhapatnam" : rawName,
      te: cleanDisplayName(wHit?.te?.value || alias?.te || rawName, /\s*జిల్లా$/),
      hi: cleanDisplayName(wHit?.hi?.value || alias?.hi || rawName, /\s*(जिला|ज़िला)$/),
      ta: cleanDisplayName(wHit?.ta?.value || alias?.ta || rawName, /\s*மாவட்டம்$/),
    };

    const centroidPt = turf.pointOnFeature(feat);
    const bbox = roundBbox(turf.bbox(feat));
    const areaSqKm = Number((turf.area(feat) / 1e6).toFixed(2));
    const demoStressIndex = computeDemoStress(distLgd);
    const id = `dist-${distLgd}`;

    const props = {
      id,
      lgdCode: distLgd,
      stateLgd: 28,
      level: "district",
      nameEn: names.en,
      nameTe: names.te,
      nameHi: names.hi,
      nameTa: names.ta,
      areaSqKm,
      demoStressIndex,
    };

    districtFeatures.push({ type: "Feature", properties: props, geometry: feat.geometry });

    // Simplified geometry for fast client-side Turf point-in-polygon lookup
    const simplified = turf.simplify(feat, { tolerance: 0.008, highQuality: false });
    districtLookupFeatures.push({ type: "Feature", properties: props, geometry: simplified.geometry });

    const node = {
      id,
      lgdCode: distLgd,
      level: "district",
      name: names,
      centroid: [roundCoord(centroidPt.geometry.coordinates[0]), roundCoord(centroidPt.geometry.coordinates[1])],
      bbox,
      areaSqKm,
      demoStressIndex,
      mandals: [],
    };
    districtNodes.push(node);
    districtByLgd.set(distLgd, { node, rawFeature: feat });
  }

  districtNodes.sort((a, b) => a.name.en.localeCompare(b.name.en));

  // 4. Spatially assign Mandals into current 26 Districts & enrich multilingual names
  const mandalFeatures = [];
  const mandalLookupByDist = new Map();
  const mandalByLgd = new Map();

  for (const feat of subRes.data.features) {
    const p = feat.properties || {};
    const subdtLgd = Number(p.Subdt_LGD || p.subdt_lgd || p.lgdCode || 0);
    const rawName = String(p.sdtname || p.name || "").trim();
    if (!subdtLgd || !rawName) continue;

    const pt = turf.pointOnFeature(feat);
    let parentDist = null;
    for (const { node, rawFeature } of districtByLgd.values()) {
      if (turf.booleanPointInPolygon(pt, rawFeature)) {
        parentDist = node;
        break;
      }
    }
    if (!parentDist) continue;

    const wHit = wMandalByCode.get(String(subdtLgd)) || wMandalByName.get(normName(rawName));
    const names = {
      en: rawName,
      te: cleanDisplayName(wHit?.te?.value || rawName, /\s*మండలం$/),
      hi: cleanDisplayName(wHit?.hi?.value || rawName, /\s*(मंडल|मण्डल)$/),
      ta: cleanDisplayName(wHit?.ta?.value || rawName, /\s*மண்டலம்$/),
    };

    const bbox = roundBbox(turf.bbox(feat));
    const areaSqKm = Number((turf.area(feat) / 1e6).toFixed(2));
    const demoStressIndex = computeDemoStress(subdtLgd);
    const id = `mandal-${subdtLgd}`;

    const props = {
      id,
      lgdCode: subdtLgd,
      parentLgd: parentDist.lgdCode,
      legacyDistLgd: Number(p.Dist_LGD || p.dist_lgd || parentDist.lgdCode),
      level: "mandal",
      nameEn: names.en,
      nameTe: names.te,
      nameHi: names.hi,
      nameTa: names.ta,
      areaSqKm,
      demoStressIndex,
    };

    mandalFeatures.push({ type: "Feature", properties: props, geometry: feat.geometry });

    const simplified = turf.simplify(feat, { tolerance: 0.004, highQuality: false });
    if (!mandalLookupByDist.has(parentDist.lgdCode)) mandalLookupByDist.set(parentDist.lgdCode, []);
    mandalLookupByDist.get(parentDist.lgdCode).push({
      type: "Feature",
      properties: props,
      geometry: simplified.geometry,
    });

    const mNode = {
      id,
      lgdCode: subdtLgd,
      parentLgd: parentDist.lgdCode,
      level: "mandal",
      name: names,
      centroid: [roundCoord(pt.geometry.coordinates[0]), roundCoord(pt.geometry.coordinates[1])],
      bbox,
      areaSqKm,
      demoStressIndex,
      hasVillagePolygons: false,
      villages: [],
    };
    parentDist.mandals.push(mNode);
    mandalByLgd.set(subdtLgd, { node: mNode, rawFeature: feat });
  }

  for (const d of districtNodes) {
    d.mandals.sort((a, b) => a.name.en.localeCompare(b.name.en));
  }

  // 5. Process Villages (polygons when available, plus point-fallback villages flagged approximate=true)
  const villagePolyFeatures = [];
  const villagePointFeatures = [];
  const villageLookupByDist = new Map();
  const seenVillageCodes = new Set();

  for (const feat of vilRes.data?.features || []) {
    const p = feat.properties || {};
    const vilLgd = Number(p.vil_lgd || p.vilcode11 || 0);
    const subdtLgd = Number(p.subdt_lgd || p.Subdt_LGD || 0);
    const rawName = String(p.vilname11 || p.vilnam_soi || p.name || "").trim();
    if (!vilLgd || !rawName) continue;

    const mandalEntry = mandalByLgd.get(subdtLgd);
    if (!mandalEntry) continue;

    seenVillageCodes.add(String(vilLgd));
    mandalEntry.node.hasVillagePolygons = true;

    const wHit = wVilByCode.get(String(vilLgd)) || wVilByName.get(normName(rawName));
    const names = {
      en: rawName,
      te: String(wHit?.te?.value || rawName).trim(),
      hi: String(wHit?.hi?.value || rawName).replace(/\s*\([^)]+\)$/, "").trim(),
      ta: String(wHit?.ta?.value || rawName).trim(),
    };

    const pt = turf.pointOnFeature(feat);
    const bbox = roundBbox(turf.bbox(feat));
    const areaSqKm = Number((turf.area(feat) / 1e6).toFixed(2));
    const demoStressIndex = computeDemoStress(vilLgd);
    const id = `village-${vilLgd}`;

    const props = {
      id,
      lgdCode: vilLgd,
      parentLgd: mandalEntry.node.lgdCode,
      distLgd: mandalEntry.node.parentLgd,
      level: "village",
      nameEn: names.en,
      nameTe: names.te,
      nameHi: names.hi,
      nameTa: names.ta,
      areaSqKm,
      demoStressIndex,
      approximate: false,
    };

    villagePolyFeatures.push({ type: "Feature", properties: props, geometry: feat.geometry });

    const simplified = turf.simplify(feat, { tolerance: 0.0012, highQuality: false });
    if (!villageLookupByDist.has(mandalEntry.node.parentLgd)) {
      villageLookupByDist.set(mandalEntry.node.parentLgd, []);
    }
    villageLookupByDist.get(mandalEntry.node.parentLgd).push({
      type: "Feature",
      properties: props,
      geometry: simplified.geometry,
    });

    mandalEntry.node.villages.push({
      id,
      lgdCode: vilLgd,
      parentLgd: mandalEntry.node.lgdCode,
      distLgd: mandalEntry.node.parentLgd,
      level: "village",
      name: names,
      centroid: [roundCoord(pt.geometry.coordinates[0]), roundCoord(pt.geometry.coordinates[1])],
      bbox,
      areaSqKm,
      demoStressIndex,
      geometryType: "polygon",
      approximate: false,
    });
  }

  // Add real Wikidata point-only settlements (urban towns / unpolygonized settlements) flagged approximate=true
  for (const b of wVillages?.results?.bindings || []) {
    const coord = parseWktPoint(b.coord?.value);
    const enName = String(b.en?.value || "").trim();
    const census = b.census?.value ? String(Number(b.census.value)) : "";
    if (!coord || !enName || (census && seenVillageCodes.has(census))) continue;

    const ptFeature = turf.point(coord);
    // Find enclosing mandal in Krishna or NTR
    let targetMandal = null;
    for (const { node, rawFeature } of mandalByLgd.values()) {
      if (node.parentLgd !== 510 && node.parentLgd !== 749) continue;
      if (turf.booleanPointInPolygon(ptFeature, rawFeature)) {
        targetMandal = node;
        break;
      }
    }
    if (!targetMandal) continue;
    // Skip duplicate name inside same mandal
    if (targetMandal.villages.some((v) => normName(v.name.en) === normName(enName))) continue;

    const qidNum = Number((b.item?.value || "").split("/Q").pop() || 0) || targetMandal.lgdCode * 100;
    const lgdCode = census ? Number(census) : 900000 + qidNum;
    const id = `village-${lgdCode}`;
    const names = {
      en: enName,
      te: String(b.te?.value || enName).trim(),
      hi: String(b.hi?.value || enName).replace(/\s*\([^)]+\)$/, "").trim(),
      ta: String(b.ta?.value || enName).trim(),
    };
    const demoStressIndex = computeDemoStress(lgdCode);
    const props = {
      id,
      lgdCode,
      parentLgd: targetMandal.lgdCode,
      distLgd: targetMandal.parentLgd,
      level: "village",
      nameEn: names.en,
      nameTe: names.te,
      nameHi: names.hi,
      nameTa: names.ta,
      areaSqKm: 0,
      demoStressIndex,
      approximate: true,
    };

    villagePointFeatures.push({ type: "Feature", properties: props, geometry: ptFeature.geometry });
    if (!villageLookupByDist.has(targetMandal.parentLgd)) {
      villageLookupByDist.set(targetMandal.parentLgd, []);
    }
    villageLookupByDist.get(targetMandal.parentLgd).push({
      type: "Feature",
      properties: props,
      geometry: ptFeature.geometry,
    });

    targetMandal.villages.push({
      id,
      lgdCode,
      parentLgd: targetMandal.lgdCode,
      distLgd: targetMandal.parentLgd,
      level: "village",
      name: names,
      centroid: [roundCoord(coord[0]), roundCoord(coord[1])],
      bbox: [roundCoord(coord[0] - 0.015), roundCoord(coord[1] - 0.015), roundCoord(coord[0] + 0.015), roundCoord(coord[1] + 0.015)],
      areaSqKm: 0,
      demoStressIndex,
      geometryType: "point",
      approximate: true,
    });
  }

  for (const m of mandalByLgd.values()) {
    m.node.villages.sort((a, b) => a.name.en.localeCompare(b.name.en));
  }

  // 6. Hydrology layers (WRIS Rivers + Natural Earth major rivers, WRIS AP Canals, WRIS Reservoirs/Dams, WRIS Basins)
  const wrisRivers = readDataset("wris_ap_rivers.geojson", "ap_rivers.geojson").data;
  const neRivers = readDataset("ne_10m_rivers.geojson", "ne_ap_rivers.geojson").data;
  const wrisCanals = readDataset("wris_canals.geojson", "ap_canals.geojson").data;
  const wrisResPolys = readDataset("wris_ap_reservoirs.geojson", "ap_reservoirs.geojson").data;
  const wrisDams = readDataset("wris_dams.geojson", "ap_dams.geojson").data;
  const wrisBasins = readDataset("wris_basin.geojson", "ap_basins.geojson").data;

  const riverFeatures = [];
  const MAJOR_RIVER_PATTERN = /krishna|godavari|godävari|tungabhadra|pennar|penner|muneru|munneru|kunderu|chitravati|sagileru|cheyyeru|gundlakamma|tammileru|budameru|vamsadhara|nagavali|swarnamukhi|sabari|palar|indravati|eleru|sarada/i;

  for (const f of wrisRivers?.features || []) {
    const p = f.properties || {};
    const name = String(p.rivname || "").trim();
    if (!coordsIntersectAp(f.geometry)) continue;
    if (p.layer !== "major" && !MAJOR_RIVER_PATTERN.test(name)) continue;
    riverFeatures.push({
      type: "Feature",
      properties: {
        id: `river-wris-${p.objectid || riverFeatures.length}`,
        name: name || "Tributary",
        basin: p.ba_name || "",
        subBasin: p.sub_basin || "",
        rank: p.layer === "major" ? "major" : "tributary",
        source: "India-WRIS / CWC",
      },
      geometry: f.geometry,
    });
  }

  for (const f of neRivers?.features || []) {
    const p = f.properties || {};
    const name = String(p.name_en || p.name || "").replace("ä", "a").trim();
    if (!coordsIntersectAp(f.geometry)) continue;
    if (!/godavari|krishna|tungabhadra|penner|indravati|palar/i.test(name)) continue;
    riverFeatures.push({
      type: "Feature",
      properties: {
        id: `river-ne-${riverFeatures.length}`,
        name,
        basin: name,
        subBasin: "",
        rank: "major",
        source: "Natural Earth 10m",
      },
      geometry: f.geometry,
    });
  }

  const canalFeatures = [];
  for (const f of wrisCanals?.features || []) {
    const p = f.properties || {};
    if (p.state !== "AP" && !coordsIntersectAp(f.geometry)) continue;
    if (p.state && p.state !== "AP") continue;
    canalFeatures.push({
      type: "Feature",
      properties: {
        id: `canal-${p.objectid || canalFeatures.length}`,
        name: String(p.canname || "Irrigation Canal").trim(),
        project: String(p.prjname || "").trim(),
        purpose: String(p.cn_purp || "IR").trim(),
        source: "India-WRIS / CWC",
      },
      geometry: f.geometry,
    });
  }

  const reservoirPolyFeatures = [];
  for (const f of wrisResPolys?.features || []) {
    const p = f.properties || {};
    if (!f.geometry) continue;
    reservoirPolyFeatures.push({
      type: "Feature",
      properties: {
        id: `respoly-${p.objectid || reservoirPolyFeatures.length}`,
        name: String(p.wbname || p.setname || "Reservoir Waterbody").trim(),
        district: String(p.district || "").trim(),
        river: String(p.river_name || "").trim(),
        areaHa: Number(p.area_ha || 0),
        source: "India-WRIS / CWC",
      },
      geometry: f.geometry,
    });
  }

  // Command / Basin reference polygons intersecting AP (explicitly labeled as Basin/Command reference)
  const commandAreaFeatures = [];
  for (const f of wrisBasins?.features || []) {
    const p = f.properties || {};
    if (!["03", "04", "09", "16", "17"].includes(String(p.bacode || ""))) continue;
    const basinNames = {
      "03": "Godavari Basin Command Extent",
      "04": "Krishna Basin Command Extent",
      "09": "Pennar Basin Command Extent",
      "16": "East Flowing Coastal (Mahanadi–Pennar)",
      "17": "East Flowing Coastal (Pennar–Kanyakumari)",
    };
    const simplified = turf.simplify(f, { tolerance: 0.015, highQuality: false });
    commandAreaFeatures.push({
      type: "Feature",
      properties: {
        id: `basin-${p.bacode}`,
        bacode: p.bacode,
        name: basinNames[String(p.bacode)] || `Basin ${p.bacode}`,
        source: "India-WRIS / CWC Basin Reference",
      },
      geometry: simplified.geometry,
    });
  }

  // Curated reservoir/dam point markers from WRIS Dams + Wikidata multilingual labels
  const damLookup = new Map();
  for (const pack of [wDams1, wDams2, wDamsAll]) {
    for (const b of pack?.results?.bindings || []) {
      const en = String(b.en?.value || "").trim();
      const coord = parseWktPoint(b.coord?.value);
      if (!en) continue;
      damLookup.set(normName(en), {
        en,
        te: b.te?.value,
        hi: b.hi?.value,
        ta: b.ta?.value,
        coord,
      });
    }
  }

  const reservoirPointFeatures = [];
  const addedDams = new Set();
  for (const f of wrisDams?.features || []) {
    const p = f.properties || {};
    const name = String(p.dm_name || "").trim();
    const isMajorBorder = /srisailam|nagarjuna|pulichintala|polavaram|dowleswaram|prakasam/i.test(name);
    if (p.state !== "AP" && !isMajorBorder) continue;
    if (!f.geometry?.coordinates) continue;

    const key = normName(name.replace(/\(.*?\)/g, ""));
    const wHit = damLookup.get(key) || damLookup.get(normName(name));
    const major = /srisailam|nagarjuna|polavaram|pulichintala|prakasam|dowleswaram|somasila|kandaleru|velugodu|mylavaram|yeleru|thotapalli|gandikota/i.test(name);

    addedDams.add(key);
    reservoirPointFeatures.push({
      type: "Feature",
      properties: {
        id: `dam-${p.strucode || p.objectid || reservoirPointFeatures.length}`,
        code: p.strucode || "",
        nameEn: name,
        nameTe: wHit?.te || name,
        nameHi: wHit?.hi || name,
        nameTa: wHit?.ta || name,
        district: p.dtcode || "",
        status: p.dm_status || "Completed",
        major,
        source: "India-WRIS / CWC",
      },
      geometry: f.geometry,
    });
  }

  // Ensure Prakasam Barrage & Dowleswaram Barrage (from Wikidata) are always included as major river barrages
  for (const barrageName of ["Prakasam Barrage", "Dowleswaram Barrage", "Gandikota Reservoir"]) {
    const key = normName(barrageName);
    if (addedDams.has(key)) continue;
    const hit = damLookup.get(key);
    if (!hit?.coord) continue;
    reservoirPointFeatures.push({
      type: "Feature",
      properties: {
        id: `barrage-${key}`,
        code: "",
        nameEn: hit.en,
        nameTe: hit.te || hit.en,
        nameHi: hit.hi || hit.en,
        nameTa: hit.ta || hit.en,
        district: "",
        status: "Completed",
        major: true,
        source: "Wikidata / AP Water Resources",
      },
      geometry: { type: "Point", coordinates: hit.coord },
    });
  }

  // 7. Write PMTiles archives
  console.log("Building ap-admin.pmtiles...");
  const adminStats = buildPMTilesArchive({
    outPath: path.join(OUT_DIR, "ap-admin.pmtiles"),
    bounds: AP_BBOX,
    center: { zoom: 7, lon: 80.6, lat: 16.05 },
    layers: [
      {
        name: "districts",
        geojson: { type: "FeatureCollection", features: districtFeatures },
        minzoom: 4,
        maxzoom: 10,
        tolerance: 4,
        fields: { id: "String", lgdCode: "Number", nameEn: "String", nameTe: "String", nameHi: "String", nameTa: "String", areaSqKm: "Number", demoStressIndex: "Number" },
      },
      {
        name: "mandals",
        geojson: { type: "FeatureCollection", features: mandalFeatures },
        minzoom: 6,
        maxzoom: 12,
        tolerance: 3,
        fields: { id: "String", lgdCode: "Number", parentLgd: "Number", nameEn: "String", nameTe: "String", nameHi: "String", nameTa: "String", areaSqKm: "Number", demoStressIndex: "Number" },
      },
      {
        name: "villages",
        geojson: { type: "FeatureCollection", features: villagePolyFeatures },
        minzoom: 9,
        maxzoom: 13,
        tolerance: 2,
        fields: { id: "String", lgdCode: "Number", parentLgd: "Number", distLgd: "Number", nameEn: "String", nameTe: "String", nameHi: "String", nameTa: "String", areaSqKm: "Number", demoStressIndex: "Number", approximate: "Boolean" },
      },
      {
        name: "village_points",
        geojson: { type: "FeatureCollection", features: villagePointFeatures },
        minzoom: 9,
        maxzoom: 13,
        tolerance: 1,
        fields: { id: "String", lgdCode: "Number", parentLgd: "Number", distLgd: "Number", nameEn: "String", nameTe: "String", nameHi: "String", nameTa: "String", demoStressIndex: "Number", approximate: "Boolean" },
      },
    ],
  });

  console.log("Building ap-hydro.pmtiles...");
  const hydroStats = buildPMTilesArchive({
    outPath: path.join(OUT_DIR, "ap-hydro.pmtiles"),
    bounds: AP_BBOX,
    center: { zoom: 7, lon: 80.6, lat: 16.05 },
    layers: [
      {
        name: "command_areas",
        geojson: { type: "FeatureCollection", features: commandAreaFeatures },
        minzoom: 4,
        maxzoom: 10,
        tolerance: 5,
        fields: { id: "String", bacode: "String", name: "String", source: "String" },
      },
      {
        name: "rivers",
        geojson: { type: "FeatureCollection", features: riverFeatures },
        minzoom: 4,
        maxzoom: 12,
        tolerance: 3,
        fields: { id: "String", name: "String", basin: "String", rank: "String", source: "String" },
      },
      {
        name: "canals",
        geojson: { type: "FeatureCollection", features: canalFeatures },
        minzoom: 5,
        maxzoom: 13,
        tolerance: 2,
        fields: { id: "String", name: "String", project: "String", purpose: "String", source: "String" },
      },
      {
        name: "reservoirs",
        geojson: { type: "FeatureCollection", features: reservoirPolyFeatures },
        minzoom: 6,
        maxzoom: 13,
        tolerance: 2,
        fields: { id: "String", name: "String", district: "String", river: "String", areaHa: "Number", source: "String" },
      },
    ],
  });

  const adminVerified = await verifyPMTiles(path.join(OUT_DIR, "ap-admin.pmtiles"));
  const hydroVerified = await verifyPMTiles(path.join(OUT_DIR, "ap-hydro.pmtiles"));
  console.log("Verified ap-admin.pmtiles:", adminStats, adminVerified);
  console.log("Verified ap-hydro.pmtiles:", hydroStats, hydroVerified);

  // 8. Write hierarchy.json & lookup GeoJSON files
  const stateBoundsFeature = stateRes.data?.features?.[0];
  const stateArea = stateBoundsFeature ? Number((turf.area(stateBoundsFeature) / 1e6).toFixed(2)) : 162975;
  const hierarchy = {
    generatedAt: new Date().toISOString(),
    sources: [
      "Local Government Directory (LGD) via Bharatlas CC0-1.0 / CC-BY-4.0",
      "Andhra Pradesh OpenData & Subdistricts (Subdt_LGD)",
      "Central Water Commission (CWC) India-WRIS Rivers, Canals, Dams & Reservoirs",
      "Natural Earth 10m Rivers",
      "Wikidata Multilingual Place Labels (EN/TE/HI/TA)",
    ],
    sampleVillageDistrictLgd: 510,
    state: {
      ...STATE_INFO,
      centroid: [80.15, 16.05],
      bbox: AP_BBOX,
      areaSqKm: stateArea,
      demoStressIndex: 0.56,
      districts: districtNodes,
    },
  };

  fs.writeFileSync(path.join(OUT_DIR, "hierarchy.json"), JSON.stringify(hierarchy));
  fs.writeFileSync(
    path.join(OUT_DIR, "reservoirs.geojson"),
    JSON.stringify({ type: "FeatureCollection", features: reservoirPointFeatures })
  );
  fs.writeFileSync(
    path.join(LOOKUP_DIR, "districts.geojson"),
    JSON.stringify({ type: "FeatureCollection", features: districtLookupFeatures })
  );

  for (const [distLgd, feats] of mandalLookupByDist.entries()) {
    fs.writeFileSync(
      path.join(MANDAL_LOOKUP_DIR, `${distLgd}.geojson`),
      JSON.stringify({ type: "FeatureCollection", features: feats })
    );
  }
  for (const [distLgd, feats] of villageLookupByDist.entries()) {
    fs.writeFileSync(
      path.join(VILLAGE_LOOKUP_DIR, `${distLgd}.geojson`),
      JSON.stringify({ type: "FeatureCollection", features: feats })
    );
  }

  // 9. Optionally refresh compact bundled sample dataset in data/sample/
  if (WRITE_SAMPLE) {
    fs.mkdirSync(SAMPLE_DIR, { recursive: true });
    console.log("Writing compact bundled sample dataset into data/sample/...");

    const writeSample = (name, obj) =>
      fs.writeFileSync(path.join(SAMPLE_DIR, name), JSON.stringify(obj));

    if (stateRes.data) {
      const sFeat = turf.simplify(stateRes.data.features[0], { tolerance: 0.015, highQuality: false });
      writeSample("ap_state.geojson", { type: "FeatureCollection", features: [sFeat] });
    }
    writeSample("ap_districts.geojson", {
      type: "FeatureCollection",
      features: distRes.data.features.map((f) => {
        const s = turf.simplify(f, { tolerance: 0.006, highQuality: false });
        return { type: "Feature", properties: f.properties, geometry: s.geometry };
      }),
    });
    writeSample("ap_mandals.geojson", {
      type: "FeatureCollection",
      features: subRes.data.features.map((f) => {
        const s = turf.simplify(f, { tolerance: 0.004, highQuality: false });
        return { type: "Feature", properties: f.properties, geometry: s.geometry };
      }),
    });
    if (vilRes.data) {
      writeSample("krishna_villages.geojson", {
        type: "FeatureCollection",
        features: vilRes.data.features.map((f) => {
          const s = turf.simplify(f, { tolerance: 0.001, highQuality: false });
          return { type: "Feature", properties: f.properties, geometry: s.geometry };
        }),
      });
    }
    writeSample("ap_rivers.geojson", { type: "FeatureCollection", features: riverFeatures.filter((f) => f.properties.source.includes("WRIS")).map((f) => ({ ...f, geometry: turf.simplify(f, { tolerance: 0.003, highQuality: false }).geometry })) });
    writeSample("ne_ap_rivers.geojson", { type: "FeatureCollection", features: riverFeatures.filter((f) => f.properties.source.includes("Natural")).map((f) => ({ ...f, geometry: turf.simplify(f, { tolerance: 0.003, highQuality: false }).geometry })) });
    writeSample("ap_canals.geojson", { type: "FeatureCollection", features: wrisCanals.features.filter((f) => f.properties?.state === "AP").map((f) => ({ type: "Feature", properties: f.properties, geometry: turf.simplify(f, { tolerance: 0.002, highQuality: false }).geometry })) });
    writeSample("ap_reservoirs.geojson", { type: "FeatureCollection", features: wrisResPolys.features.map((f) => ({ type: "Feature", properties: f.properties, geometry: turf.simplify(f, { tolerance: 0.001, highQuality: false }).geometry })) });
    writeSample("ap_dams.geojson", { type: "FeatureCollection", features: wrisDams.features.filter((f) => f.properties?.state === "AP" || /srisailam|nagarjuna|pulichintala|polavaram|dowleswaram|prakasam/i.test(f.properties?.dm_name || "")) });
    writeSample("ap_basins.geojson", { type: "FeatureCollection", features: wrisBasins.features.filter((f) => ["03", "04", "09", "16", "17"].includes(String(f.properties?.bacode || ""))) });

    if (wDist) writeSample("wikidata_ap_districts.json", wDist);
    if (wMandal) writeSample("wikidata_ap_mandals.json", wMandal);
    if (wVillages) writeSample("wikidata_krishna_villages.json", wVillages);
    if (wDams1) writeSample("wikidata_extra_dams.json", wDams1);
    if (wDams2) writeSample("wikidata_named_dams.json", wDams2);
    if (wDamsAll) writeSample("wikidata_ap_reservoirs.json", wDamsAll);
  }

  const totalMandals = districtNodes.reduce((acc, d) => acc + d.mandals.length, 0);
  const totalVillages = districtNodes.reduce(
    (acc, d) => acc + d.mandals.reduce((mAcc, m) => mAcc + m.villages.length, 0),
    0
  );
  console.log(
    `Build complete: ${districtNodes.length} districts, ${totalMandals} mandals, ${totalVillages} villages (${villagePolyFeatures.length} polygons, ${villagePointFeatures.length} approximate points).`
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
