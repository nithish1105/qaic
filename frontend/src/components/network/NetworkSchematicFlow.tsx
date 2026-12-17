"use client";

import * as React from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useTranslations } from "next-intl";
import type { NetworkEdgeItem, NetworkNodeItem } from "@/lib/api";

export interface SelectedSchematicEntity {
  kind: "node" | "edge";
  node?: NetworkNodeItem;
  edge?: NetworkEdgeItem;
}

interface NetworkSchematicFlowProps {
  nodes: NetworkNodeItem[];
  edges: NetworkEdgeItem[];
  onSelectEntity: (entity: SelectedSchematicEntity) => void;
}

function getColumnForNode(node: NetworkNodeItem): number {
  switch (node.node_type) {
    case "reservoir":
      return 0;
    case "river_gauge":
    case "transfer_pump_station":
      return 1;
    case "barrage":
    case "headworks":
      return 2;
    case "regulator":
    case "canal_junction":
    case "bifurcation":
      return node.reach_position === "head" ? 3 : 4;
    case "outlet":
      return 5;
    case "village_demand_point":
      return 6;
    default:
      return 3;
  }
}

function getEdgeColor(lining: string): string {
  if (lining === "lined") return "#2DE2E6";
  if (lining === "partially_lined" || lining === "partial") return "#7BD389";
  if (lining === "unlined") return "#FFB454";
  return "#9BB4C7";
}

function getReachBorderColor(reach: string | null | undefined): string {
  if (reach === "head") return "#2DE2E6";
  if (reach === "middle") return "#7BD389";
  if (reach === "tail") return "#FFB454";
  return "#8FD6E8";
}

export function NetworkSchematicFlow({
  nodes,
  edges,
  onSelectEntity,
}: NetworkSchematicFlowProps) {
  const t = useTranslations("networkUi");

  const { flowNodes, flowEdges } = React.useMemo(() => {
    const colBuckets = new Map<number, NetworkNodeItem[]>();
    for (const n of nodes) {
      const col = getColumnForNode(n);
      const arr = colBuckets.get(col) || [];
      arr.push(n);
      colBuckets.set(col, arr);
    }

    const reachRank = (r: string | null | undefined) =>
      r === "head" ? 0 : r === "middle" ? 1 : r === "tail" ? 2 : 3;

    const positionedNodes: Node[] = [];
    for (const [col, items] of colBuckets.entries()) {
      items.sort(
        (a, b) =>
          reachRank(a.reach_position) - reachRank(b.reach_position) ||
          a.node_code.localeCompare(b.node_code)
      );
      items.forEach((n, idx) => {
        const borderCol = getReachBorderColor(n.reach_position);
        positionedNodes.push({
          id: n.id,
          position: { x: col * 240 + 40, y: idx * 78 + 40 },
          data: {
            label: `${n.name_en || n.node_code}\n[${n.node_type}${n.reach_position ? ` · ${n.reach_position}` : ""}]`,
          },
          style: {
            background: "#071A2C",
            color: "#ECF6FA",
            border: `1px solid ${borderCol}`,
            borderRadius: "8px",
            fontSize: "11px",
            padding: "8px 10px",
            width: 190,
            whiteSpace: "pre-line",
            boxShadow:
              n.node_type === "reservoir"
                ? "0 0 18px rgba(45, 226, 230, 0.25)"
                : "none",
          },
        });
      });
    }

    const mappedEdges: Edge[] = edges.map((e) => {
      const stroke = getEdgeColor(e.lining_status);
      const cap = e.capacity_cumecs ?? 2;
      const strokeWidth = Math.max(1.5, Math.min(5.5, Math.sqrt(cap) * 0.45));
      return {
        id: e.id,
        source: e.from_node_id,
        target: e.to_node_id,
        animated: e.is_active,
        label: e.capacity_cumecs ? `${e.capacity_cumecs.toFixed(1)} m³/s` : undefined,
        labelStyle: { fill: "#A5BED0", fontSize: 10 },
        labelBgStyle: { fill: "#04121F", fillOpacity: 0.85 },
        style: { stroke, strokeWidth },
      };
    });

    return { flowNodes: positionedNodes, flowEdges: mappedEdges };
  }, [nodes, edges]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#9BB4C7]">
        <span>{t("schematicHint")}</span>
        <div className="flex flex-wrap items-center gap-2 font-mono-tech text-[10px]">
          <span className="rounded border border-[#2DE2E6]/50 bg-[#2DE2E6]/10 px-2 py-0.5 text-[#2DE2E6]">
            {t("reachBands.head")}
          </span>
          <span className="rounded border border-[#7BD389]/50 bg-[#7BD389]/10 px-2 py-0.5 text-[#7BD389]">
            {t("reachBands.middle")}
          </span>
          <span className="rounded border border-[#FFB454]/50 bg-[#FFB454]/10 px-2 py-0.5 text-[#FFB454]">
            {t("reachBands.tail")}
          </span>
        </div>
      </div>

      <div className="h-[620px] w-full overflow-hidden rounded-xl border border-[#8FD6E8]/20 bg-[#04121F]">
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          fitView
          className="dark"
          onNodeClick={(_evt, node) => {
            const match = nodes.find((n) => n.id === node.id);
            if (match) onSelectEntity({ kind: "node", node: match });
          }}
          onEdgeClick={(_evt, edge) => {
            const match = edges.find((e) => e.id === edge.id);
            if (match) onSelectEntity({ kind: "edge", edge: match });
          }}
        >
          <Background color="#173852" gap={24} />
          <Controls />
          <MiniMap
            nodeStrokeColor="#2DE2E6"
            nodeColor="#0B243B"
            maskColor="rgba(4, 18, 31, 0.72)"
          />
        </ReactFlow>
      </div>
    </div>
  );
}
