import type { StyleSpecification } from "maplibre-gl";

export interface BuildMapStyleOptions {
  enableTerrain: boolean;
  origin: string;
}

export function buildDarkOceanStyle({
  enableTerrain,
  origin,
}: BuildMapStyleOptions): StyleSpecification {
  const adminUrl = `pmtiles://${origin}/data/ap-admin.pmtiles`;
  const hydroUrl = `pmtiles://${origin}/data/ap-hydro.pmtiles`;

  const sources: StyleSpecification["sources"] = {
    "ap-admin": {
      type: "vector",
      url: adminUrl,
    },
    "ap-hydro": {
      type: "vector",
      url: hydroUrl,
    },
  };

  if (enableTerrain) {
    sources["terrain-dem"] = {
      type: "raster-dem",
      tiles: [
        "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
      ],
      encoding: "terrarium",
      tileSize: 256,
      maxzoom: 13,
      attribution: "Mapzen / AWS Open Terrain",
    };
  }

  const layers: StyleSpecification["layers"] = [
    {
      id: "ocean-abyss",
      type: "background",
      paint: {
        "background-color": "#04121F",
      },
    },
    // Base landmass silhouette from AP districts
    {
      id: "ap-landmass",
      type: "fill",
      source: "ap-admin",
      "source-layer": "districts",
      paint: {
        "fill-color": "#071A2C",
        "fill-opacity": 0.96,
      },
    },
  ];

  if (enableTerrain) {
    layers.push({
      id: "ap-hillshade",
      type: "hillshade",
      source: "terrain-dem",
      paint: {
        "hillshade-shadow-color": "#020A12",
        "hillshade-highlight-color": "#144968",
        "hillshade-accent-color": "#0FA3B1",
        "hillshade-exaggeration": 0.42,
        "hillshade-illumination-direction": 315,
      },
    });
  }

  layers.push(
    // Command / Basin Extent reference polygons
    {
      id: "command-areas-fill",
      type: "fill",
      source: "ap-hydro",
      "source-layer": "command_areas",
      layout: { visibility: "none" },
      paint: {
        "fill-color": [
          "match",
          ["get", "bacode"],
          "03",
          "#0FA3B1",
          "04",
          "#2DE2E6",
          "09",
          "#FFB454",
          "#7BD389",
        ],
        "fill-opacity": 0.12,
      },
    },
    {
      id: "command-areas-outline",
      type: "line",
      source: "ap-hydro",
      "source-layer": "command_areas",
      layout: { visibility: "none" },
      paint: {
        "line-color": "#2DE2E6",
        "line-width": 1,
        "line-opacity": 0.35,
        "line-dasharray": [4, 3],
      },
    },

    // Demo Water-Stress Choropleth (Districts + Mandals, toggled via LayerPanel)
    {
      id: "districts-stress-fill",
      type: "fill",
      source: "ap-admin",
      "source-layer": "districts",
      maxzoom: 8.6,
      layout: { visibility: "none" },
      paint: {
        "fill-color": [
          "interpolate",
          ["linear"],
          ["coalesce", ["get", "demoStressIndex"], 0.4],
          0.2,
          "#0FA3B1",
          0.45,
          "#7BD389",
          0.65,
          "#FFB454",
          0.85,
          "#FF7340",
        ],
        "fill-opacity": 0.42,
      },
    },
    {
      id: "mandals-stress-fill",
      type: "fill",
      source: "ap-admin",
      "source-layer": "mandals",
      minzoom: 8.2,
      layout: { visibility: "none" },
      paint: {
        "fill-color": [
          "interpolate",
          ["linear"],
          ["coalesce", ["get", "demoStressIndex"], 0.4],
          0.2,
          "#0FA3B1",
          0.45,
          "#7BD389",
          0.65,
          "#FFB454",
          0.85,
          "#FF7340",
        ],
        "fill-opacity": 0.48,
      },
    },

    // Interactive Admin Boundary Layers (State > District > Mandal > Village)
    {
      id: "districts-fill",
      type: "fill",
      source: "ap-admin",
      "source-layer": "districts",
      paint: {
        "fill-color": "#0B243B",
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.35, 9, 0.08],
      },
    },
    {
      id: "districts-line",
      type: "line",
      source: "ap-admin",
      "source-layer": "districts",
      paint: {
        "line-color": "#2DE2E6",
        "line-width": ["interpolate", ["linear"], ["zoom"], 5, 1.1, 9, 1.8],
        "line-opacity": 0.42,
      },
    },
    {
      id: "districts-active",
      type: "line",
      source: "ap-admin",
      "source-layer": "districts",
      filter: ["==", ["get", "lgdCode"], -1],
      paint: {
        "line-color": "#2DE2E6",
        "line-width": 2.4,
        "line-opacity": 0.95,
      },
    },

    // Mandal layer (visible from z6+ or when district selected)
    {
      id: "mandals-fill",
      type: "fill",
      source: "ap-admin",
      "source-layer": "mandals",
      minzoom: 6,
      paint: {
        "fill-color": "#102D47",
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], 6, 0.05, 8.5, 0.25, 12, 0.08],
      },
    },
    {
      id: "mandals-line",
      type: "line",
      source: "ap-admin",
      "source-layer": "mandals",
      minzoom: 6,
      paint: {
        "line-color": "#8FD6E8",
        "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.5, 10, 1.2],
        "line-opacity": ["interpolate", ["linear"], ["zoom"], 6, 0.22, 9, 0.45],
      },
    },
    {
      id: "mandals-active",
      type: "line",
      source: "ap-admin",
      "source-layer": "mandals",
      minzoom: 6,
      filter: ["==", ["get", "lgdCode"], -1],
      paint: {
        "line-color": "#7BD389",
        "line-width": 2.3,
        "line-opacity": 0.96,
      },
    },

    // Village polygons (strictly minzoom 9 — never loaded at state overview!)
    {
      id: "villages-fill",
      type: "fill",
      source: "ap-admin",
      "source-layer": "villages",
      minzoom: 9,
      paint: {
        "fill-color": "#0FA3B1",
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], 9, 0.08, 12, 0.2],
      },
    },
    {
      id: "villages-line",
      type: "line",
      source: "ap-admin",
      "source-layer": "villages",
      minzoom: 9,
      paint: {
        "line-color": "#7BD389",
        "line-width": 0.9,
        "line-opacity": 0.45,
      },
    },
    {
      id: "villages-active",
      type: "line",
      source: "ap-admin",
      "source-layer": "villages",
      minzoom: 9,
      filter: ["==", ["get", "lgdCode"], -1],
      paint: {
        "line-color": "#FFB454",
        "line-width": 2.4,
        "line-opacity": 0.98,
      },
    },
    // Approximate point-only villages (flagged clearly in UI)
    {
      id: "village-points-circle",
      type: "circle",
      source: "ap-admin",
      "source-layer": "village_points",
      minzoom: 9,
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 3.5, 13, 6],
        "circle-color": "#FFB454",
        "circle-stroke-width": 1.5,
        "circle-stroke-color": "#04121F",
        "circle-opacity": 0.9,
      },
    },

    // WRIS Reservoir Polygons
    {
      id: "reservoirs-poly-fill",
      type: "fill",
      source: "ap-hydro",
      "source-layer": "reservoirs",
      minzoom: 6,
      paint: {
        "fill-color": "#2DE2E6",
        "fill-opacity": 0.45,
      },
    },
    {
      id: "reservoirs-poly-line",
      type: "line",
      source: "ap-hydro",
      "source-layer": "reservoirs",
      minzoom: 6,
      paint: {
        "line-color": "#7FF3F6",
        "line-width": 1,
        "line-opacity": 0.75,
      },
    },

    // Rivers & Major Canals + Animated Flow Overlay
    {
      id: "rivers-glow",
      type: "line",
      source: "ap-hydro",
      "source-layer": "rivers",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": "#0FA3B1",
        "line-width": [
          "interpolate",
          ["linear"],
          ["zoom"],
          5,
          ["case", ["==", ["get", "rank"], "major"], 4, 2],
          10,
          ["case", ["==", ["get", "rank"], "major"], 8, 4],
        ],
        "line-blur": 4,
        "line-opacity": 0.42,
      },
    },
    {
      id: "rivers-base",
      type: "line",
      source: "ap-hydro",
      "source-layer": "rivers",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": "#2DE2E6",
        "line-width": [
          "interpolate",
          ["linear"],
          ["zoom"],
          5,
          ["case", ["==", ["get", "rank"], "major"], 1.8, 0.9],
          10,
          ["case", ["==", ["get", "rank"], "major"], 3.4, 1.8],
        ],
        "line-opacity": 0.88,
      },
    },
    {
      id: "rivers-flow",
      type: "line",
      source: "ap-hydro",
      "source-layer": "rivers",
      layout: { "line-cap": "butt", "line-join": "round" },
      paint: {
        "line-color": "#D4FDFF",
        "line-width": 1.4,
        "line-opacity": 0.65,
        "line-dasharray": [0, 3, 2, 1],
      },
    },
    {
      id: "canals-base",
      type: "line",
      source: "ap-hydro",
      "source-layer": "canals",
      minzoom: 5,
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": "#7BD389",
        "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.9, 10, 2.2],
        "line-opacity": 0.8,
      },
    },
    {
      id: "canals-flow",
      type: "line",
      source: "ap-hydro",
      "source-layer": "canals",
      minzoom: 5,
      layout: { "line-cap": "butt", "line-join": "round" },
      paint: {
        "line-color": "#ECF6FA",
        "line-width": 1.1,
        "line-opacity": 0.55,
        "line-dasharray": [0, 3, 2, 1],
      },
    }
  );

  const style: StyleSpecification = {
    version: 8,
    name: "Q-WATER AP Deep Ocean Hydro-Quantum",
    sources,
    layers,
  };

  if (enableTerrain) {
    style.terrain = {
      source: "terrain-dem",
      exaggeration: 1.5,
    };
    style.sky = {
      "sky-color": "#04121F",
      "horizon-color": "#0A2A42",
      "fog-color": "#04121F",
      "fog-ground-blend": 0.45,
      "horizon-fog-blend": 0.72,
      "sky-horizon-blend": 0.7,
      "atmosphere-blend": 0.72,
    };
  }

  return style;
}
