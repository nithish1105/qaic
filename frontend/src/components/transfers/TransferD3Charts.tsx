"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { line, max, min, scaleBand, scaleLinear } from "d3";
import { Activity, TrendingDown } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type BasinImpactMetrics,
  type SensitivityPoint,
  type TransferRiskSummary,
  type TransferScenarioItem,
  type TransferSensitivityReport,
  type TransferWeeklyRow,
} from "@/lib/api";
import { TMC_TO_M3, computeParetoCoordinates } from "./transferUtils";

interface TrajectoryPoint {
  period_index: number;
  godavariTmc: number;
  krishnaTmc: number;
  godavariDeadTmc: number;
  krishnaDeadTmc: number;
}

function buildBasinStorageSeries(scenario: TransferScenarioItem): TrajectoryPoint[] {
  const rows = (scenario.reservoir_trajectories || []) as Array<Record<string, unknown>>;
  if (!rows.length) return [];

  const byWeek = new Map<
    number,
    { gSum: number; kSum: number; gDead: number; kDead: number }
  >();

  for (const r of rows) {
    const wk = Number(r.period_index ?? 1);
    const code = String(r.reservoir_code || "").toUpperCase();
    const netTr = Number(r.net_transfer_m3 ?? 0);
    const isGodavari =
      code.includes("GDV") ||
      code.includes("POL") ||
      code.includes("PAT") ||
      code.includes("DOW") ||
      netTr < -1.0;

    const endTmc = Number(r.end_storage_m3 ?? 0) / TMC_TO_M3;
    const deadTmc = Number(r.dead_storage_m3 ?? 0) / TMC_TO_M3;

    const cur = byWeek.get(wk) || { gSum: 0, kSum: 0, gDead: 0, kDead: 0 };
    if (isGodavari) {
      cur.gSum += endTmc;
      cur.gDead += deadTmc;
    } else {
      cur.kSum += endTmc;
      cur.kDead += deadTmc;
    }
    byWeek.set(wk, cur);
  }

  return Array.from(byWeek.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([wk, v]) => ({
      period_index: wk,
      godavariTmc: v.gSum,
      krishnaTmc: v.kSum,
      godavariDeadTmc: v.gDead,
      krishnaDeadTmc: v.kDead,
    }));
}

export function TransferWeeklyAndTrajectoriesD3({
  scenario,
}: {
  scenario: TransferScenarioItem;
}) {
  const t = useTranslations("transferModule");
  const weekly = (scenario.weekly_profile || []) as unknown as TransferWeeklyRow[];
  const traj = React.useMemo(() => buildBasinStorageSeries(scenario), [scenario]);
  const [hoverWeek, setHoverWeek] = React.useState<number | null>(null);

  const gImpact = (scenario.godavari_impact || {}) as BasinImpactMetrics;
  const gCarryFloorTmc = (Number(gImpact.carry_over_floor_mcm ?? 0) * 1_000_000) / TMC_TO_M3;
  const risk = (scenario.risk_summary || {}) as TransferRiskSummary;

  // Weekly transfer D3 scales
  const wWidth = 540;
  const wHeight = 250;
  const m = { top: 18, right: 16, bottom: 32, left: 46 };
  const iw = wWidth - m.left - m.right;
  const ih = wHeight - m.top - m.bottom;

  const weekLabels = weekly.map((w) => w.label || `W${w.period_index}`);
  const xBand = scaleBand<string>().domain(weekLabels).range([0, iw]).padding(0.28);
  const maxWeeklyTmc = Math.max(0.5, max(weekly, (d) => d.transfer_tmc) ?? 0.5) * 1.15;
  const yWeekly = scaleLinear().domain([0, maxWeeklyTmc]).nice().range([ih, 0]);

  // Storage trajectory D3 scales
  const tWidth = 540;
  const tHeight = 250;
  const tiw = tWidth - m.left - m.right;
  const tih = tHeight - m.top - m.bottom;
  const wkNums = traj.map((d) => d.period_index);
  const xSto = scaleLinear()
    .domain([min(wkNums) ?? 1, Math.max(2, max(wkNums) ?? 2)])
    .range([0, tiw]);

  const allStoVals = traj.flatMap((d) => [
    d.godavariTmc,
    d.krishnaTmc,
    d.godavariDeadTmc,
    gCarryFloorTmc,
  ]);
  const yMaxSto = Math.max(1.0, max(allStoVals) ?? 1.0) * 1.12;
  const ySto = scaleLinear().domain([0, yMaxSto]).nice().range([tih, 0]);

  const gLineGen = line<TrajectoryPoint>()
    .x((d) => xSto(d.period_index))
    .y((d) => ySto(d.godavariTmc));
  const kLineGen = line<TrajectoryPoint>()
    .x((d) => xSto(d.period_index))
    .y((d) => ySto(d.krishnaTmc));

  const hoveredRow =
    hoverWeek !== null ? weekly.find((w) => w.period_index === hoverWeek) || null : null;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {/* 1. Weekly Transfer Schedule Bar Chart */}
      <GlassPanel className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
            {t("charts.weeklyHeading")}
          </h3>
          <span className="font-mono-tech text-[11px] text-[#2DE2E6]">
            {scenario.total_transfer_tmc.toFixed(2)} TMC Total
          </span>
        </div>

        <svg
          viewBox={`0 0 ${wWidth} ${wHeight}`}
          className="w-full overflow-visible"
          role="img"
          aria-label="Weekly transfer volume chart in TMC"
        >
          <g transform={`translate(${m.left},${m.top})`}>
            {yWeekly.ticks(4).map((tk) => (
              <g key={tk} transform={`translate(0,${yWeekly(tk)})`}>
                <line x1={0} x2={iw} stroke="#8FD6E8" strokeOpacity={0.14} />
                <text
                  x={-8}
                  y={3}
                  textAnchor="end"
                  fill="#9BB4C7"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {tk.toFixed(1)}
                </text>
              </g>
            ))}

            {weekly.map((w) => {
              const lbl = w.label || `W${w.period_index}`;
              const xPos = xBand(lbl) ?? 0;
              const bw = xBand.bandwidth();
              const yPos = yWeekly(w.transfer_tmc);
              const barH = Math.max(0, ih - yPos);
              const isHover = hoverWeek === w.period_index;
              return (
                <g
                  key={w.period_index}
                  onMouseEnter={() => setHoverWeek(w.period_index)}
                  onMouseLeave={() => setHoverWeek(null)}
                >
                  <rect
                    x={xPos}
                    y={yPos}
                    width={bw}
                    height={barH}
                    rx={4}
                    fill={w.transfer_tmc > 0.005 ? (isHover ? "#7BD389" : "#2DE2E6") : "#233B4E"}
                    fillOpacity={isHover ? 1 : 0.88}
                  />
                  <text
                    x={xPos + bw / 2}
                    y={ih + 16}
                    textAnchor="middle"
                    fill="#9BB4C7"
                    fontSize="10"
                    fontFamily="monospace"
                  >
                    {lbl}
                  </text>
                </g>
              );
            })}
            <text x={-32} y={-5} fill="#9BB4C7" fontSize="9" fontFamily="monospace">
              TMC/wk
            </text>
          </g>
        </svg>

        <div className="min-h-[24px] rounded-lg border border-[#8FD6E8]/15 bg-[#04121F] px-3 py-1.5 font-mono-tech text-[11px] text-[#B7CEDA]">
          {hoveredRow ? (
            <span>
              {hoveredRow.label}:{" "}
              <strong className="text-[#2DE2E6]">
                {hoveredRow.transfer_tmc.toFixed(3)} TMC
              </strong>{" "}
              ({hoveredRow.transfer_mcm.toFixed(2)} MCM) ·{" "}
              {Math.round(hoveredRow.flow_cusecs).toLocaleString()} cusecs (
              {hoveredRow.flow_m3s.toFixed(1)} m³/s) · {hoveredRow.energy_mwh.toFixed(1)} MWh
            </span>
          ) : (
            <span>Hover bars for weekly discharge in cusecs, m³/s, MCM, and pump MWh.</span>
          )}
        </div>
      </GlassPanel>

      {/* 2. Synchronized Basin Reservoir Trajectories */}
      <GlassPanel className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
            {t("charts.trajectoryHeading")}
          </h3>
          <div className="flex items-center gap-3 font-mono-tech text-[10px]">
            <span className="inline-flex items-center gap-1 text-[#56B4E9]">
              <span className="h-2 w-3 rounded-sm bg-[#56B4E9]" /> GDV Storage
            </span>
            <span className="inline-flex items-center gap-1 text-[#7BD389]">
              <span className="h-2 w-3 rounded-sm bg-[#7BD389]" /> KRS Storage
            </span>
          </div>
        </div>

        <svg
          viewBox={`0 0 ${tWidth} ${tHeight}`}
          className="w-full overflow-visible"
          role="img"
          aria-label="Synchronized Godavari and Krishna reservoir storage trajectories"
        >
          <g transform={`translate(${m.left},${m.top})`}>
            {ySto.ticks(4).map((tk) => (
              <g key={tk} transform={`translate(0,${ySto(tk)})`}>
                <line x1={0} x2={tiw} stroke="#8FD6E8" strokeOpacity={0.14} />
                <text
                  x={-8}
                  y={3}
                  textAnchor="end"
                  fill="#9BB4C7"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {tk.toFixed(1)}
                </text>
              </g>
            ))}

            {/* 3x3 Envelope Band when available */}
            {risk.worst_case_godavari_end_tmc !== undefined && gImpact.end_storage_tmc ? (
              <rect
                x={0}
                y={ySto(Math.max(Number(gImpact.end_storage_tmc), risk.worst_case_godavari_end_tmc))}
                width={tiw}
                height={Math.max(
                  2,
                  Math.abs(
                    ySto(risk.worst_case_godavari_end_tmc) -
                      ySto(Number(gImpact.end_storage_tmc))
                  )
                )}
                fill="#56B4E9"
                fillOpacity={0.1}
              />
            ) : null}

            {/* Godavari Carry-Over Reserve Floor */}
            {gCarryFloorTmc > 0 ? (
              <g transform={`translate(0,${ySto(gCarryFloorTmc)})`}>
                <line
                  x1={0}
                  x2={tiw}
                  stroke="#FFB454"
                  strokeDasharray="4 4"
                  strokeWidth={1.3}
                />
                <text x={tiw - 4} y={-4} textAnchor="end" fill="#FFB454" fontSize="9">
                  GDV Carry-Over Floor ({gCarryFloorTmc.toFixed(2)} TMC)
                </text>
              </g>
            ) : null}

            {/* Lines */}
            {traj.length > 0 ? (
              <>
                <path
                  d={gLineGen(traj) || ""}
                  fill="none"
                  stroke="#56B4E9"
                  strokeWidth={2.5}
                />
                <path
                  d={kLineGen(traj) || ""}
                  fill="none"
                  stroke="#7BD389"
                  strokeWidth={2.5}
                />
                {traj.map((pt) => (
                  <g key={pt.period_index}>
                    <circle
                      cx={xSto(pt.period_index)}
                      cy={ySto(pt.godavariTmc)}
                      r={3.5}
                      fill="#56B4E9"
                    />
                    <circle
                      cx={xSto(pt.period_index)}
                      cy={ySto(pt.krishnaTmc)}
                      r={3.5}
                      fill="#7BD389"
                    />
                    <text
                      x={xSto(pt.period_index)}
                      y={tih + 16}
                      textAnchor="middle"
                      fill="#9BB4C7"
                      fontSize="10"
                      fontFamily="monospace"
                    >
                      W{pt.period_index}
                    </text>
                  </g>
                ))}
              </>
            ) : null}
            <text x={-32} y={-5} fill="#9BB4C7" fontSize="9" fontFamily="monospace">
              TMC
            </text>
          </g>
        </svg>

        <div className="min-h-[24px] rounded-lg border border-[#8FD6E8]/15 bg-[#04121F] px-3 py-1.5 font-mono-tech text-[11px] text-[#B7CEDA]">
          Dashed line: Godavari carry-over floor. Shaded band appears when 3×3 matrix envelope is computed.
        </div>
      </GlassPanel>
    </div>
  );
}

export function TransferParetoAndSensitivityD3({
  scenarios,
  selectedScenario,
  onSelectScenario,
}: {
  scenarios: TransferScenarioItem[];
  selectedScenario: TransferScenarioItem;
  onSelectScenario: (id: string) => void;
}) {
  const t = useTranslations("transferModule");
  const [axis, setAxis] = React.useState<"inflow" | "capacity" | "demand">("inflow");

  const baseline = React.useMemo(
    () => scenarios.find((s) => s.family_type === "no_transfer") || null,
    [scenarios]
  );

  // Compute Pareto coordinates
  const paretoPoints = React.useMemo(
    () =>
      scenarios.map((s) => ({
        scenario: s,
        ...computeParetoCoordinates(s, baseline),
      })),
    [scenarios, baseline]
  );

  const sensitivityQuery = useQuery<TransferSensitivityReport>({
    queryKey: ["transfer-sensitivity", selectedScenario.id],
    queryFn: () => apiClient.getTransferScenarioSensitivity(selectedScenario.id),
    enabled: Boolean(selectedScenario.id),
  });

  // Pareto D3 geometry
  const pW = 540;
  const pH = 260;
  const pm = { top: 20, right: 24, bottom: 38, left: 50 };
  const piw = pW - pm.left - pm.right;
  const pih = pH - pm.top - pm.bottom;
  const xPar = scaleLinear().domain([0, 100]).range([0, piw]);
  const yMinPar = Math.min(-5, min(paretoPoints, (d) => d.krishnaReliefPct) ?? 0);
  const yMaxPar = Math.max(25, max(paretoPoints, (d) => d.krishnaReliefPct) ?? 25) * 1.15;
  const yPar = scaleLinear().domain([yMinPar, yMaxPar]).nice().range([pih, 0]);

  // Sensitivity D3 geometry
  const sensData = sensitivityQuery.data;
  const activeCurve: SensitivityPoint[] = React.useMemo(() => {
    if (!sensData) return [];
    if (axis === "capacity") return sensData.link_capacity_curve || [];
    if (axis === "demand") return sensData.demand_surge_curve || [];
    return sensData.godavari_inflow_curve || [];
  }, [sensData, axis]);

  const sW = 540;
  const sH = 250;
  const sm = { top: 20, right: 24, bottom: 38, left: 50 };
  const siw = sW - sm.left - sm.right;
  const sih = sH - sm.top - sm.bottom;

  const sDeltas = activeCurve.map((d) => d.delta_pct);
  const minDelta = min(sDeltas) ?? -45;
  const maxDelta = max(sDeltas) ?? 30;
  const xSens = scaleLinear()
    .domain([Math.min(minDelta, maxDelta) - 2, Math.max(minDelta, maxDelta) + 2])
    .range([0, siw]);
  const maxSensTmc = Math.max(0.5, max(activeCurve, (d) => d.transfer_tmc) ?? 0.5) * 1.18;
  const ySens = scaleLinear().domain([0, maxSensTmc]).nice().range([sih, 0]);

  const sortedCurve = React.useMemo(
    () => [...activeCurve].sort((a, b) => a.delta_pct - b.delta_pct),
    [activeCurve]
  );
  const sensLineGen = line<SensitivityPoint>()
    .x((d) => xSens(d.delta_pct))
    .y((d) => ySens(d.transfer_tmc));

  const matchingTips = (sensData?.tipping_points || []).filter((tp) => {
    if (axis === "inflow") return tp.axis === "godavari_inflow";
    if (axis === "demand") return tp.axis === "demand_surge";
    return tp.axis === "link_capacity";
  });

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {/* 1. Pareto Trade-Off Frontier D3 */}
      <GlassPanel className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
            <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
              {t("charts.paretoHeading")}
            </h3>
          </div>
          <span className="font-mono-tech text-[10px] text-[#9BB4C7]">
            Square = Baseline · Circle = Feasible · Cross = Blocked/Infeasible
          </span>
        </div>

        <svg
          viewBox={`0 0 ${pW} ${pH}`}
          className="w-full overflow-visible"
          role="img"
          aria-label="Godavari Security Index vs Krishna Shortage Relief trade-off frontier"
        >
          <g transform={`translate(${pm.left},${pm.top})`}>
            {xPar.ticks(5).map((tk) => (
              <g key={`x-${tk}`} transform={`translate(${xPar(tk)},0)`}>
                <line y1={0} y2={pih} stroke="#8FD6E8" strokeOpacity={0.12} />
                <text
                  y={pih + 16}
                  textAnchor="middle"
                  fill="#9BB4C7"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {tk}%
                </text>
              </g>
            ))}
            {yPar.ticks(4).map((tk) => (
              <g key={`y-${tk}`} transform={`translate(0,${yPar(tk)})`}>
                <line x1={0} x2={piw} stroke="#8FD6E8" strokeOpacity={0.12} />
                <text
                  x={-8}
                  y={3}
                  textAnchor="end"
                  fill="#9BB4C7"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {tk}%
                </text>
              </g>
            ))}

            {paretoPoints.map(({ scenario: sc, godavariSecurityIdx, krishnaReliefPct }) => {
              const cx = xPar(godavariSecurityIdx);
              const cy = yPar(krishnaReliefPct);
              const isSelected = sc.id === selectedScenario.id;
              const isBase = sc.family_type === "no_transfer";
              const isFeas = sc.feasibility_status === "feasible";
              return (
                <g
                  key={sc.id}
                  transform={`translate(${cx},${cy})`}
                  onClick={() => onSelectScenario(sc.id)}
                  className="cursor-pointer"
                >
                  {isBase ? (
                    <rect
                      x={-7}
                      y={-7}
                      width={14}
                      height={14}
                      fill="#56B4E9"
                      stroke={isSelected ? "#FFFFFF" : "#04121F"}
                      strokeWidth={isSelected ? 2.5 : 1.5}
                    />
                  ) : isFeas ? (
                    <circle
                      r={isSelected ? 8 : 6}
                      fill={sc.family_type === "recommended" ? "#7BD389" : "#2DE2E6"}
                      stroke={isSelected ? "#FFFFFF" : "#04121F"}
                      strokeWidth={isSelected ? 2.5 : 1.5}
                    />
                  ) : (
                    <polygon
                      points="0,-7 7,0 0,7 -7,0"
                      fill="#FFB454"
                      stroke={isSelected ? "#FFFFFF" : "#04121F"}
                      strokeWidth={isSelected ? 2 : 1.2}
                    />
                  )}
                  <text
                    y={-11}
                    textAnchor="middle"
                    fill="#ECF6FA"
                    fontSize="9"
                    fontFamily="monospace"
                  >
                    {sc.family_type === "no_transfer" ? "Base" : sc.family_type.slice(0, 5)}
                  </text>
                </g>
              );
            })}

            <text x={piw / 2} y={pih + 32} textAnchor="middle" fill="#B7CEDA" fontSize="10">
              {t("charts.securityIndex")} →
            </text>
            <text
              transform={`translate(-36,${pih / 2}) rotate(-90)`}
              textAnchor="middle"
              fill="#B7CEDA"
              fontSize="10"
            >
              {t("charts.shortageRelief")} →
            </text>
          </g>
        </svg>

        <p className="text-[11px] text-[#9BB4C7]">
          Click any marker to inspect that scenario. Optimal trade-offs push toward the top-right without losing Godavari carry-over safety.
        </p>
      </GlassPanel>

      {/* 2. Sensitivity & Tipping-Point Chart */}
      <GlassPanel className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingDown className="h-4 w-4 text-[#FFB454]" aria-hidden="true" />
            <h3 className="font-display text-sm font-semibold text-[#ECF6FA]">
              {t("charts.sensitivityHeading")}
            </h3>
          </div>
          <div className="inline-flex rounded-lg border border-[#8FD6E8]/20 bg-[#04121F] p-0.5 text-[10px]">
            {(["inflow", "capacity", "demand"] as const).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => setAxis(k)}
                className={`rounded-md px-2 py-1 font-mono-tech transition-colors ${
                  axis === k
                    ? "bg-[#2DE2E6] font-semibold text-[#04121F]"
                    : "text-[#B7CEDA] hover:text-[#ECF6FA]"
                }`}
              >
                {k === "inflow"
                  ? t("charts.inflowAxis")
                  : k === "capacity"
                  ? t("charts.capacityAxis")
                  : t("charts.demandAxis")}
              </button>
            ))}
          </div>
        </div>

        {sensitivityQuery.isLoading ? (
          <div className="flex h-[240px] items-center justify-center rounded-xl border border-[#8FD6E8]/15 bg-[#04121F] text-xs text-[#9BB4C7]">
            Computing solver-verified sensitivity perturbations...
          </div>
        ) : (
          <svg
            viewBox={`0 0 ${sW} ${sH}`}
            className="w-full overflow-visible"
            role="img"
            aria-label="Sensitivity curve and tipping points for active transfer scenario"
          >
            <g transform={`translate(${sm.left},${sm.top})`}>
              {ySens.ticks(4).map((tk) => (
                <g key={tk} transform={`translate(0,${ySens(tk)})`}>
                  <line x1={0} x2={siw} stroke="#8FD6E8" strokeOpacity={0.14} />
                  <text
                    x={-8}
                    y={3}
                    textAnchor="end"
                    fill="#9BB4C7"
                    fontSize="10"
                    fontFamily="monospace"
                  >
                    {tk.toFixed(1)}
                  </text>
                </g>
              ))}

              {/* Tipping point vertical lines */}
              {matchingTips.map((tp, idx) => (
                <g key={idx} transform={`translate(${xSens(tp.threshold_delta_pct)},0)`}>
                  <line
                    y1={0}
                    y2={sih}
                    stroke="#FFB454"
                    strokeWidth={1.6}
                    strokeDasharray="4 4"
                  />
                  <text x={4} y={10} fill="#FFB454" fontSize="9" fontFamily="monospace">
                    Tipping ({tp.threshold_delta_pct}%)
                  </text>
                </g>
              ))}

              {sortedCurve.length > 0 ? (
                <>
                  <path
                    d={sensLineGen(sortedCurve) || ""}
                    fill="none"
                    stroke="#2DE2E6"
                    strokeWidth={2.5}
                  />
                  {sortedCurve.map((pt) => (
                    <g
                      key={pt.delta_pct}
                      transform={`translate(${xSens(pt.delta_pct)},${ySens(pt.transfer_tmc)})`}
                    >
                      <circle
                        r={5}
                        fill={pt.feasible && !pt.harmful_to_source ? "#7BD389" : "#D55E00"}
                        stroke="#04121F"
                        strokeWidth={1.5}
                      />
                      <text
                        y={sih - ySens(pt.transfer_tmc) + 16}
                        textAnchor="middle"
                        fill="#9BB4C7"
                        fontSize="10"
                        fontFamily="monospace"
                      >
                        {pt.delta_pct > 0 ? `+${pt.delta_pct}%` : `${pt.delta_pct}%`}
                      </text>
                    </g>
                  ))}
                </>
              ) : null}

              <text x={-32} y={-5} fill="#9BB4C7" fontSize="9" fontFamily="monospace">
                TMC
              </text>
              <text x={siw / 2} y={sih + 32} textAnchor="middle" fill="#B7CEDA" fontSize="10">
                Perturbation (%)
              </text>
            </g>
          </svg>
        )}

        {/* Tipping Point Descriptions */}
        <div className="space-y-1.5">
          {(sensData?.tipping_points || []).map((tp, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-[#FFB454]/35 bg-[#FFB454]/10 px-3 py-2 text-xs text-[#ECF6FA]"
            >
              <span className="font-mono-tech text-[10px] font-bold uppercase text-[#FFB454]">
                {tp.title} ({tp.threshold_delta_pct}%):
              </span>{" "}
              <span className="text-[#B7CEDA]">{tp.description}</span>
            </div>
          ))}
        </div>
      </GlassPanel>
    </div>
  );
}
