#!/usr/bin/env node
/**
 * Q-WATER AP Network Vector Tile Builder (PMTiles v3 Extension)
 *
 * Converts canal/node/outlet/command-area GeoJSON files into a verified
 * gzip-compressed MVT PMTiles v3 archive (`frontend/public/data/ap-network.pmtiles`)
 * plus a summary manifest so large statewide canal graphs maintain 60fps rendering
 * while smaller demo networks can render directly as GeoJSON overlays.
 *
 * Usage:
 *   node scripts/build_network_tiles.mjs --input ./data/raw/network_graph.geojson
 *   node scripts/build_network_tiles.mjs --input ./network.geojson --out ./frontend/public/data/ap-network.pmtiles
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

const vtpbf = require(path.join(FRONTEND_NODE_MODULES, "vt-pbf"));
const { default: GeoJSONVT } = await import(
  path.join(FRONTEND_NODE_MODULES, "geojson-vt/src/index.js")
);
const { PMTiles, Compression, TileType, zxyToTileId } = await import(
  path.join(FRONTEND_NODE_MODULES, "pmtiles/dist/esm/index.js")
);

const AP_BOUNDS = [76.7, 12.55, 84.8, 19.2]; // [west, south, east, north]
const AP_CENTER = { lon: 80.75, lat: 16.3, zoom: 7 };

function parseArgs() {
  const idx = process.argv.indexOf("--input");
  const inputPath =
    idx >= 0 && process.argv[idx + 1]
      ? path.resolve(process.argv[idx + 1])
      : path.join(ROOT, "data", "raw", "network_graph.geojson");
  const outIdx = process.argv.indexOf("--out");
  const outPath =
    outIdx >= 0 && process.argv[outIdx + 1]
      ? path.resolve(process.argv[outIdx + 1])
      : path.join(ROOT, "frontend", "public", "data", "ap-network.pmtiles");
  return { inputPath, outPath };
}

function splitFeaturesByEntity(geojson) {
  const layers = {
    network_edges: [],
    network_nodes: [],
    network_command_areas: [],
  };
  for (const feat of geojson.features || []) {
    const etype = feat?.properties?.entityType;
    if (etype === "edge") layers.network_edges.push(feat);
    else if (etype === "node") layers.network_nodes.push(feat);
    else if (etype === "command_area") layers.network_command_areas.push(feat);
  }
  return layers;
}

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

function writePMTilesArchive({ outPath, tilePayloads, vectorLayers, minZoom, maxZoom }) {
  tilePayloads.sort((a, b) => a.tileId - b.tileId);

  const entries = [];
  const dataChunks = [];
  let cursorOffset = 0;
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
      vector_layers: vectorLayers,
    })
  );
  const metadataGz = zlib.gzipSync(metadataJson);

  let rootDirGz = encodeDirectory(entries);
  let leafDirBuffer = Buffer.alloc(0);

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
  view.setInt32(102, Math.round(AP_BOUNDS[0] * 1e7), true);
  view.setInt32(106, Math.round(AP_BOUNDS[1] * 1e7), true);
  view.setInt32(110, Math.round(AP_BOUNDS[2] * 1e7), true);
  view.setInt32(114, Math.round(AP_BOUNDS[3] * 1e7), true);
  headerBuf.writeUInt8(AP_CENTER.zoom, 118);
  view.setInt32(119, Math.round(AP_CENTER.lon * 1e7), true);
  view.setInt32(123, Math.round(AP_CENTER.lat * 1e7), true);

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
  const metadata = await archive.getMetadata();
  if (!header.specVersion || header.tileType !== TileType.Mvt) {
    throw new Error(`Invalid PMTiles header for ${filePath}`);
  }
  return {
    tiles: header.numTileEntries,
    layers: Array.isArray(metadata?.vector_layers)
      ? metadata.vector_layers.map((l) => l.id)
      : [],
  };
}

async function buildArchive({ inputPath, outPath }) {
  if (!fs.existsSync(inputPath)) {
    console.error(`Input network GeoJSON not found: ${inputPath}`);
    console.error(
      "Export from backend API (`/api/v1/network/graph`) or supply a real GeoJSON bundle."
    );
    process.exit(1);
  }

  const raw = JSON.parse(fs.readFileSync(inputPath, "utf-8"));
  const split = splitFeaturesByEntity(raw);
  const indexes = {};
  const minZoom = 5;
  const maxZoom = 12;

  for (const [layerName, feats] of Object.entries(split)) {
    if (feats.length > 0) {
      indexes[layerName] = new GeoJSONVT(
        { type: "FeatureCollection", features: feats },
        {
          maxZoom,
          indexMaxZoom: Math.min(maxZoom, 9),
          indexMaxPoints: 100000,
          tolerance: 3,
          extent: 4096,
          buffer: 64,
        }
      );
    }
  }

  const tilePayloads = [];
  for (let z = minZoom; z <= maxZoom; z += 1) {
    const [xMin, yMax] = lonLatToTile(AP_BOUNDS[0], AP_BOUNDS[1], z);
    const [xMax, yMin] = lonLatToTile(AP_BOUNDS[2], AP_BOUNDS[3], z);
    for (let x = xMin; x <= xMax; x += 1) {
      for (let y = yMin; y <= yMax; y += 1) {
        const layerTiles = {};
        let hasData = false;
        for (const [layerName, idx] of Object.entries(indexes)) {
          const t = idx.getTile(z, x, y);
          if (t && t.features && t.features.length > 0) {
            layerTiles[layerName] = t;
            hasData = true;
          }
        }
        if (hasData) {
          const pbfBuf = Buffer.from(vtpbf.fromGeojsonVt(layerTiles));
          const gzPbf = zlib.gzipSync(pbfBuf);
          tilePayloads.push({ tileId: zxyToTileId(z, x, y), gzPbf });
        }
      }
    }
  }

  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const vectorLayers = Object.keys(indexes).map((id) => ({
    id,
    minzoom: minZoom,
    maxzoom: maxZoom,
    fields: {},
  }));
  const written = writePMTilesArchive({
    outPath,
    tilePayloads,
    vectorLayers,
    minZoom,
    maxZoom,
  });
  const verified = await verifyPMTiles(outPath);

  const manifestOut = outPath.replace(/\.pmtiles$/, ".manifest.json");
  fs.writeFileSync(
    manifestOut,
    JSON.stringify(
      {
        generatedAt: new Date().toISOString(),
        source: path.basename(inputPath),
        pmtilesPath: path.basename(outPath),
        bytes: written.bytes,
        zoomRange: [minZoom, maxZoom],
        tilesCount: verified.tiles,
        layers: Object.fromEntries(
          Object.entries(split).map(([k, v]) => [k, v.length])
        ),
      },
      null,
      2
    )
  );
  console.log(
    `Built & verified ${outPath} (${written.bytes} bytes, ${verified.tiles} compressed MVT tiles, z${minZoom}-z${maxZoom}). Manifest -> ${manifestOut}`
  );
}

await buildArchive(parseArgs());
