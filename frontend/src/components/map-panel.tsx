"use client";

import { useEffect, useRef, useState } from "react";
import type { Map as MapInstance, StyleSpecification } from "maplibre-gl";
import { api } from "@/lib/api";
import "maplibre-gl/dist/maplibre-gl.css";

type NetworkNode = { id: string; name: string; type: string; coordinates: [number, number] };
type NetworkEdge = { id: string; from: string; to: string; kind: string };
type Network = { nodes: NetworkNode[]; edges: NetworkEdge[]; villages: any[] };
type ScreenNode = NetworkNode & { x: number; y: number };
type ScreenEdge = { id: string; kind: string; from: ScreenNode; to: ScreenNode };

function schematicPosition(node: NetworkNode, nodes: NetworkNode[], width: number, height: number) {
  const padding = 42;
  const longitudes = nodes.map((item) => item.coordinates[0]);
  const latitudes = nodes.map((item) => item.coordinates[1]);
  const minLon = Math.min(...longitudes), maxLon = Math.max(...longitudes);
  const minLat = Math.min(...latitudes), maxLat = Math.max(...latitudes);
  const xRatio = maxLon === minLon ? 0.5 : (node.coordinates[0] - minLon) / (maxLon - minLon);
  const yRatio = maxLat === minLat ? 0.5 : (node.coordinates[1] - minLat) / (maxLat - minLat);
  return { x: padding + xRatio * Math.max(0, width - padding * 2), y: height - padding - yRatio * Math.max(0, height - padding * 2) };
}

export function MapPanel() {
  const host = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapInstance | null>(null);
  const [network, setNetwork] = useState<Network | null>(null);
  const [screenNodes, setScreenNodes] = useState<ScreenNode[]>([]);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
  const [selectedNode, setSelectedNode] = useState<NetworkNode | null>(null);
  const [mapError, setMapError] = useState(false);
  useEffect(() => {
    let disposed = false;
    let map: MapInstance | null = null;
    let resizeObserver: ResizeObserver | null = null;
    api<Network>("/network").then(async (network) => {
      if (disposed || !host.current) return;
      if (!Array.isArray(network.nodes) || !Array.isArray(network.edges)) throw new Error("Network response is incomplete");
      setNetwork(network);
      const updateDimensions = () => {
        if (!host.current) return;
        const { width, height } = host.current.getBoundingClientRect();
        setDimensions({ width, height });
      };
      updateDimensions();
      resizeObserver = new ResizeObserver(updateDimensions);
      resizeObserver.observe(host.current);
      const maplibregl = await import("maplibre-gl");
      if (disposed || !host.current) return;
      // Serve the version-matched worker from this origin; Turbopack does not reliably
      // discover MapLibre's package worker when the library is dynamically imported.
      maplibregl.setWorkerUrl(new URL("/maplibre-gl-worker.mjs", window.location.href).toString());
      const demoStyle: StyleSpecification = { version: 8, sources: {}, layers: [{ id: "demo-background", type: "background", paint: { "background-color": "#eaf1ed", "background-opacity": 0.78 } }] };
      const style = process.env.NEXT_PUBLIC_MAP_STYLE || demoStyle;
      map = new maplibregl.Map({ container: host.current, style, center: [80.7, 16.8], zoom: 6.1, attributionControl: { compact: true } });
      mapRef.current = map;
      map.addControl(new maplibregl.NavigationControl(), "top-right");
      const updatePositions = () => {
        if (!map || !host.current) return;
        const { width, height } = host.current.getBoundingClientRect();
        setDimensions({ width, height });
        setScreenNodes(network.nodes.map((node) => {
          try {
            const point = map!.project(node.coordinates);
            return { ...node, x: point.x, y: point.y };
          } catch {
            return { ...node, ...schematicPosition(node, network.nodes, width, height) };
          }
        }));
      };
      map.on("load", () => {
        map?.resize();
        const coordinates = network.nodes.map((node) => node.coordinates);
        if (coordinates.length > 1) {
          const longitudes = coordinates.map(([longitude]) => longitude);
          const latitudes = coordinates.map(([, latitude]) => latitude);
          map?.fitBounds([[Math.min(...longitudes), Math.min(...latitudes)], [Math.max(...longitudes), Math.max(...latitudes)]], { padding: 54, maxZoom: 8, duration: 0 });
        }
        updatePositions();
      });
      map.on("move", updatePositions);
      map.on("resize", updatePositions);
      map.on("error", () => setMapError(true));
      map.on("load", () => {
        if (process.env.NEXT_PUBLIC_APSAC_WMS_URL && process.env.NEXT_PUBLIC_APSAC_WMS_LAYER) {
          const base = process.env.NEXT_PUBLIC_APSAC_WMS_URL.replace(/\?$/, "");
          const layer = encodeURIComponent(process.env.NEXT_PUBLIC_APSAC_WMS_LAYER);
          const url = `${base}?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1&LAYERS=${layer}&STYLES=&FORMAT=image/png&TRANSPARENT=true&SRS=EPSG:3857&BBOX={bbox-epsg-3857}&WIDTH=256&HEIGHT=256`;
          map?.addSource("apsac-overlay", { type: "raster", tiles: [url], tileSize: 256, attribution: "APSAC OGC WMS" });
          map?.addLayer({ id: "apsac-overlay", type: "raster", source: "apsac-overlay", paint: { "raster-opacity": 0.58 } });
        }
      });
    }).catch(() => { if (!disposed) setMapError(true); });
    return () => { disposed = true; resizeObserver?.disconnect(); map?.remove(); mapRef.current = null; };
  }, []);
  const positions = screenNodes.length ? screenNodes : network && dimensions.width > 0 && dimensions.height > 0
    ? network.nodes.map((node) => ({ ...node, ...schematicPosition(node, network.nodes, dimensions.width, dimensions.height) }))
    : [];
  const byId = new Map(positions.map((node) => [node.id, node]));
  const routes: ScreenEdge[] = network?.edges.flatMap((edge) => {
    const from = byId.get(edge.from), to = byId.get(edge.to);
    return from && to ? [{ id: edge.id, kind: edge.kind, from, to }] : [];
  }) ?? [];
  return <div className="map-wrap">
    <div ref={host} className="map-canvas" />
    {network && <svg className="map-network-overlay" aria-label="Illustrative water network" role="img">
      {routes.map((route) => <line key={route.id} className={route.kind === "inter-basin transfer" ? "map-route transfer" : "map-route"} x1={route.from.x} y1={route.from.y} x2={route.to.x} y2={route.to.y} />)}
      {positions.map((node) => <g key={node.id} className="map-node" role="button" tabIndex={0} aria-label={`${node.name}, ${node.type}`} onClick={() => setSelectedNode(node)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setSelectedNode(node); }}>
        <circle cx={node.x} cy={node.y} r={node.type === "reservoir" ? 8 : 6} className={`map-node-dot ${node.type}`} />
        <text x={node.type === "river" ? node.x - 11 : node.x + 11} y={node.type === "river" || node.type === "village" ? node.y + 18 : node.y - 10} textAnchor={node.type === "river" ? "end" : "start"}>{node.name.replace(/^Demo /, "")}</text>
      </g>)}
    </svg>}
    {selectedNode && <div className="map-node-popup" role="status"><strong>{selectedNode.name}</strong><span>{selectedNode.type} · illustrative network data</span><button type="button" aria-label="Close location details" onClick={() => setSelectedNode(null)}>×</button></div>}
    {mapError && <div className="map-status">Network schematic shown; interactive map services are unavailable.</div>}
    <div className="map-disclaimer">Illustrative network • no verified village boundaries loaded</div>
    <div className="map-legend"><span><i className="legend-dot reservoir" /> Reservoir</span><span><i className="legend-dot village" /> Village</span><span><i className="legend-line" /> Canal / river</span><span><i className="legend-line transfer" /> Transfer scenario</span></div>
  </div>;
}
