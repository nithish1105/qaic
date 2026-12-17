"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Droplets, Gauge } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { ReservoirDetailItem } from "@/lib/api";

interface ReservoirPanelProps {
  reservoirs: ReservoirDetailItem[];
}

export function ReservoirPanel({ reservoirs }: ReservoirPanelProps) {
  const t = useTranslations("networkUi");
  const portalT = useTranslations("portal");
  const [selectedId, setSelectedId] = React.useState<string>(reservoirs[0]?.id ?? "");
  const [releaseRateM3s, setReleaseRateM3s] = React.useState<number>(60);

  const selected = React.useMemo(
    () => reservoirs.find((r) => r.id === selectedId) ?? reservoirs[0] ?? null,
    [reservoirs, selectedId]
  );

  React.useEffect(() => {
    if (selected?.max_release_rate_m3s) {
      setReleaseRateM3s(Math.round(selected.max_release_rate_m3s * 0.25));
    }
  }, [selected?.id, selected?.max_release_rate_m3s]);

  if (!selected) {
    return (
      <GlassPanel className="p-6 text-sm text-[#9BB4C7]">
        No reservoirs available in current scope.
      </GlassPanel>
    );
  }

  const deadMcm = selected.dead_storage_mcm ?? 0;
  const liveMcm = selected.live_capacity_mcm ?? 0;
  const maxRel = selected.max_release_rate_m3s ?? 200;
  const currentDemoLiveMcm = Math.round(liveMcm * 0.64 * 10) / 10;
  const releaseCusecs = Math.round(releaseRateM3s * 35.3147);
  const dailyReleaseMcm = (releaseRateM3s * 86400) / 1_000_000;
  const supplyDays =
    dailyReleaseMcm > 0 ? Math.round(currentDemoLiveMcm / dailyReleaseMcm) : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        {reservoirs.map((r) => (
          <button
            key={r.id}
            type="button"
            onClick={() => setSelectedId(r.id)}
            className={`rounded-md border px-3.5 py-2 text-xs transition-colors ${
              r.id === selected.id
                ? "border-[#2DE2E6] bg-[#2DE2E6]/15 text-[#2DE2E6]"
                : "border-[#8FD6E8]/20 bg-[#071A2C]/70 text-[#A5BED0] hover:text-[#ECF6FA]"
            }`}
          >
            {r.name_en}
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <GlassPanel className="space-y-5 p-6 lg:col-span-5">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#2DE2E6]">
                {selected.code}
              </span>
              <h3 className="mt-1 font-display text-2xl text-[#ECF6FA]">
                {selected.name_en}
              </h3>
            </div>
            {selected.is_demo ? (
              <span className="rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                {portalT("demoBadge")}
              </span>
            ) : null}
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                Full Reservoir Level
              </p>
              <p className="mt-1 font-mono-tech text-lg text-[#ECF6FA]">
                {selected.full_reservoir_level_m ?? "-"} m
              </p>
            </div>
            <div className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                Max Release Gate
              </p>
              <p className="mt-1 font-mono-tech text-lg text-[#2DE2E6]">
                {maxRel} m³/s
              </p>
            </div>
            <div className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                Live Storage Capacity
              </p>
              <p className="mt-1 font-mono-tech text-lg text-[#7BD389]">
                {liveMcm.toFixed(1)} MCM
              </p>
              <p className="text-[10px] text-[#7696AF]">
                Est. Current (Demo): {currentDemoLiveMcm} MCM
              </p>
            </div>
            <div className="rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
                Dead Storage Floor
              </p>
              <p className="mt-1 font-mono-tech text-lg text-[#FFB454]">
                {deadMcm.toFixed(1)} MCM
              </p>
            </div>
          </div>

          <div className="rounded-lg border border-[#2DE2E6]/25 bg-[#04121F]/80 p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="flex items-center gap-1.5 font-mono-tech uppercase tracking-wider text-[#2DE2E6]">
                <Gauge className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("reservoirSliderLabel")}</span>
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={maxRel}
              step={Math.max(1, Math.round(maxRel / 50))}
              value={releaseRateM3s}
              onChange={(e) => setReleaseRateM3s(Number(e.target.value))}
              className="mt-3 w-full accent-[#2DE2E6]"
            />
            <div className="mt-2 flex flex-wrap justify-between gap-2 font-mono-tech text-xs text-[#ECF6FA]">
              <span>
                {releaseRateM3s} m³/s ({releaseCusecs.toLocaleString()} cusecs)
              </span>
              <span className="text-[#7BD389]">
                {dailyReleaseMcm.toFixed(2)} MCM/day
                {supplyDays !== null ? ` · ~${supplyDays}d live storage` : ""}
              </span>
            </div>
          </div>
        </GlassPanel>

        <GlassPanel className="p-6 lg:col-span-7">
          <div className="flex items-center justify-between">
            <h4 className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
              <Droplets className="h-4 w-4" aria-hidden="true" />
              <span>Elevation – Area – Capacity Curve (E-A-C)</span>
            </h4>
            {selected.is_demo ? (
              <span className="font-mono-tech text-[10px] text-[#FFB454]">
                {portalT("demoBadge")}
              </span>
            ) : null}
          </div>
          {selected.storage_curve && selected.storage_curve.length > 0 ? (
            <div className="mt-4 h-[300px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={selected.storage_curve}>
                  <CartesianGrid stroke="#173852" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="level_m"
                    stroke="#9BB4C7"
                    fontSize={11}
                    unit=" m"
                  />
                  <YAxis
                    yAxisId="left"
                    stroke="#2DE2E6"
                    fontSize={11}
                    unit=" MCM"
                  />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    stroke="#7BD389"
                    fontSize={11}
                    unit=" ha"
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#04121F",
                      border: "1px solid #2DE2E6",
                      color: "#ECF6FA",
                      fontSize: 12,
                    }}
                  />
                  <Area
                    yAxisId="left"
                    type="monotone"
                    dataKey="volume_mcm"
                    name="Storage (MCM)"
                    fill="rgba(45, 226, 230, 0.2)"
                    stroke="#2DE2E6"
                    strokeWidth={2}
                  />
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="area_ha"
                    name="Surface Area (ha)"
                    stroke="#7BD389"
                    strokeWidth={2}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="mt-6 text-sm text-[#9BB4C7]">
              No level-area-capacity table attached to this reservoir yet.
            </p>
          )}
        </GlassPanel>
      </div>
    </div>
  );
}
