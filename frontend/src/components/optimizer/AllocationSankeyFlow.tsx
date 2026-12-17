"use client";

import * as React from "react";
import {
  sankey as d3Sankey,
  sankeyLinkHorizontal,
  type SankeyGraph,
  type SankeyLink,
  type SankeyNode,
} from "d3-sankey";
import { Waves } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { OptimizerFlowsResponse } from "@/lib/api";

interface NodeDatum {
  id: string;
  name: string;
  group: string;
}

interface LinkDatum {
  source: string;
  target: string;
  value: number;
  loss_m3: number;
  utilization_pct: number;
}

function groupColor(group: string): string {
  switch (group) {
    case "reservoir":
    case "barrage":
    case "head":
      return "#2DE2E6";
    case "middle":
    case "canal_junction":
    case "regulator":
      return "#0FA3B1";
    case "tail":
      return "#7BD389";
    default:
      return "#8FD6E8";
  }
}

export function AllocationSankeyFlow({
  flows,
  horizonWeeks,
  periodIndex,
  onChangePeriod,
}: {
  flows: OptimizerFlowsResponse | null;
  horizonWeeks: number;
  periodIndex: number;
  onChangePeriod: (week: number) => void;
}) {
  const [hoveredIdx, setHoveredIdx] = React.useState<number | null>(null);

  const layout = React.useMemo(() => {
    if (!flows || flows.sankey_nodes.length === 0 || flows.sankey_links.length === 0) {
      return null;
    }
    const width = 960;
    const height = 460;

    // Clone arrays so d3-sankey in-place mutations stay React-safe
    const nodesCopy: Array<SankeyNode<NodeDatum, LinkDatum>> = flows.sankey_nodes.map((n) => ({
      id: n.id,
      name: n.name,
      group: n.group,
    }));
    const validIds = new Set(nodesCopy.map((n) => n.id));
    const linksCopy: Array<SankeyLink<NodeDatum, LinkDatum>> = flows.sankey_links
      .filter((l) => validIds.has(l.source) && validIds.has(l.target) && l.value > 0 && l.source !== l.target)
      .map((l) => ({
        source: l.source,
        target: l.target,
        value: l.value,
        loss_m3: l.loss_m3 ?? 0,
        utilization_pct: l.utilization_pct ?? 0,
      }));

    if (linksCopy.length === 0) return null;

    const gen = d3Sankey<NodeDatum, LinkDatum>()
      .nodeId((d) => d.id)
      .nodeWidth(16)
      .nodePadding(12)
      .extent([
        [18, 18],
        [width - 18, height - 18],
      ]);

    try {
      const graph: SankeyGraph<NodeDatum, LinkDatum> = gen({
        nodes: nodesCopy,
        links: linksCopy,
      });
      const linkPath = sankeyLinkHorizontal<NodeDatum, LinkDatum>();
      return { width, height, graph, linkPath };
    } catch {
      return null;
    }
  }, [flows]);

  const hoveredLink =
    layout && hoveredIdx !== null ? layout.graph.links[hoveredIdx] ?? null : null;

  return (
    <div className="space-y-5">
      <GlassPanel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#8FD6E8]/15 pb-3.5">
          <div>
            <p className="flex items-center gap-2 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#2DE2E6]">
              <Waves className="h-3.5 w-3.5" aria-hidden="true" />
              <span>PHYSICAL CANAL & RESERVOIR MASS FLOW</span>
            </p>
            <p className="mt-1 text-xs text-[#9BB4C7]">
              D3 Sankey schedule across reservoirs, barrages, distributaries, and outlets (m³/week, losses highlighted in amber near capacity).
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            {Array.from({ length: Math.max(1, horizonWeeks) }, (_, idx) => idx + 1).map((wk) => (
              <button
                key={wk}
                type="button"
                onClick={() => onChangePeriod(wk)}
                className={`rounded border px-2.5 py-1 font-mono-tech text-xs transition ${
                  periodIndex === wk
                    ? "border-[#2DE2E6] bg-[#2DE2E6]/15 text-[#2DE2E6]"
                    : "border-[#8FD6E8]/20 bg-[#04121F] text-[#9BB4C7] hover:border-[#2DE2E6]/50"
                }`}
              >
                W{String(wk).padStart(2, "0")}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono-tech text-[#9BB4C7]">
          <div className="flex flex-wrap gap-4">
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#2DE2E6]" /> Head / Reservoir
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#0FA3B1]" /> Middle Reach
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#7BD389]" /> Tail Reach
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#FFB454]" /> ≥ 95% Bottleneck Utilization
            </span>
          </div>
          {hoveredLink ? (
            <span className="rounded border border-[#2DE2E6]/40 bg-[#071A2C] px-2.5 py-1 text-[#ECF6FA]">
              {(hoveredLink.source as SankeyNode<NodeDatum, LinkDatum>).id} →{" "}
              {(hoveredLink.target as SankeyNode<NodeDatum, LinkDatum>).id}:{" "}
              {Math.round(hoveredLink.value).toLocaleString()} m³ (Loss {Math.round(hoveredLink.loss_m3).toLocaleString()} m³ ·{" "}
              {hoveredLink.utilization_pct.toFixed(1)}% cap)
            </span>
          ) : null}
        </div>

        {layout ? (
          <div className="mt-3 overflow-x-auto rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/80 p-3">
            <svg
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              className="h-auto min-w-[720px] w-full"
              role="img"
              aria-label="Optimized canal water flow Sankey diagram"
            >
              <g>
                {layout.graph.links.map((lk, idx) => {
                  const d = layout.linkPath(lk) || "";
                  const isHighUtil = lk.utilization_pct >= 95.0;
                  const srcGroup = (lk.source as SankeyNode<NodeDatum, LinkDatum>).group;
                  const strokeColor = isHighUtil ? "#FFB454" : groupColor(srcGroup);
                  const active = hoveredIdx === idx;
                  return (
                    <g key={idx}>
                      <path
                        d={d}
                        fill="none"
                        stroke={strokeColor}
                        strokeOpacity={active ? 0.85 : 0.36}
                        strokeWidth={Math.max(2, lk.width ?? 2)}
                        onMouseEnter={() => setHoveredIdx(idx)}
                        onMouseLeave={() => setHoveredIdx(null)}
                        className="cursor-pointer transition-opacity"
                      />
                      <path
                        d={d}
                        fill="none"
                        stroke="#ECF6FA"
                        strokeOpacity={active ? 0.75 : 0.18}
                        strokeWidth={1.2}
                        strokeDasharray="4 10"
                        pointerEvents="none"
                      >
                        <animate
                          attributeName="stroke-dashoffset"
                          from="28"
                          to="0"
                          dur="1.8s"
                          repeatCount="indefinite"
                        />
                      </path>
                    </g>
                  );
                })}
              </g>
              <g>
                {layout.graph.nodes.map((nd, idx) => {
                  const x0 = nd.x0 ?? 0;
                  const x1 = nd.x1 ?? 0;
                  const y0 = nd.y0 ?? 0;
                  const y1 = nd.y1 ?? 0;
                  const h = Math.max(4, y1 - y0);
                  const textLeft = x0 > layout.width * 0.65;
                  return (
                    <g key={idx}>
                      <rect
                        x={x0}
                        y={y0}
                        width={Math.max(4, x1 - x0)}
                        height={h}
                        rx={2}
                        fill={groupColor(nd.group)}
                        stroke="#04121F"
                        strokeWidth={1}
                      />
                      <text
                        x={textLeft ? x0 - 6 : x1 + 6}
                        y={y0 + h / 2}
                        dy="0.35em"
                        textAnchor={textLeft ? "end" : "start"}
                        fill="#ECF6FA"
                        fontSize={10}
                        fontFamily="JetBrains Mono, monospace"
                      >
                        {nd.name.length > 24 ? `${nd.name.slice(0, 22)}..` : nd.name}
                      </text>
                    </g>
                  );
                })}
              </g>
            </svg>
          </div>
        ) : (
          <p className="mt-4 text-xs text-[#9BB4C7]">
            No positive edge flows recorded for Week {periodIndex} in this optimization run.
          </p>
        )}
      </GlassPanel>

      {flows && flows.edges.length > 0 ? (
        <GlassPanel className="p-5">
          <p className="font-mono-tech text-xs uppercase tracking-[0.16em] text-[#7BD389]">
            EDGE UTILIZATION & CONVEYANCE LOSS TABLE (WEEK {periodIndex})
          </p>
          <div className="mt-3 max-h-72 overflow-auto rounded-md border border-[#8FD6E8]/15">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-[#071A2C] font-mono-tech text-[11px] uppercase text-[#8FD6E8]">
                <tr>
                  <th className="px-3 py-2">Edge</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">From → To</th>
                  <th className="px-3 py-2 text-right">Flow (m³)</th>
                  <th className="px-3 py-2 text-right">Loss (m³)</th>
                  <th className="px-3 py-2 text-right">Cap Util %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#8FD6E8]/10 text-[#D3E6F2]">
                {flows.edges.slice(0, 35).map((e) => (
                  <tr key={`${e.edge_id}-${e.period_index}`} className="hover:bg-[#0B253C]/50">
                    <td className="px-3 py-2 font-mono-tech text-[#ECF6FA]">{e.edge_code}</td>
                    <td className="px-3 py-2 text-[#9BB4C7]">{e.edge_type}</td>
                    <td className="px-3 py-2 font-mono-tech text-[11px] text-[#A5BED0]">
                      {e.from_node_code} → {e.to_node_code}
                    </td>
                    <td className="px-3 py-2 text-right font-mono-tech">{Math.round(e.flow_m3).toLocaleString()}</td>
                    <td className="px-3 py-2 text-right font-mono-tech text-[#FFB454]">
                      {Math.round(e.loss_m3).toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono-tech">
                      <span
                        className={
                          e.utilization_pct >= 95
                            ? "text-[#FFB454]"
                            : e.utilization_pct > 1
                              ? "text-[#7BD389]"
                              : "text-[#6D8BA0]"
                        }
                      >
                        {e.utilization_pct.toFixed(1)}%
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </GlassPanel>
      ) : null}
    </div>
  );
}
