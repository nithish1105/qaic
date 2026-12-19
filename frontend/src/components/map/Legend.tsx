"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { GlassPanel } from "@/components/ui/glass-panel";
import { useMapStore } from "@/store/mapStore";

export interface LegendProps {
  choroplethRange?: {
    mode: "demand_per_ha" | "total_demand" | "stress";
    minLabel: string;
    maxLabel: string;
  } | null;
}

export function Legend({ choroplethRange }: LegendProps = {}) {
  const t = useTranslations("map");
  const { activeLayers } = useMapStore();

  const hasAny = Object.values(activeLayers).some(Boolean) || Boolean(choroplethRange);
  if (!hasAny) return null;

  return (
    <GlassPanel
      tone="default"
      className="max-w-xs bg-[#04121F]/88 px-3.5 py-2.5 text-[11px] text-[#A5BED0] backdrop-blur-xl"
    >
      <div className="mb-1.5 font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#7696AF]">
        {t("legend.title")}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
        {activeLayers.boundaries ? (
          <div className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-3.5 rounded-[2px] border border-[#2DE2E6] bg-[#0B243B]" />
            <span>{t("legend.boundaries")}</span>
          </div>
        ) : null}

        {activeLayers.rivers ? (
          <>
            <div className="flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 rounded-full bg-[#2DE2E6] shadow-[0_0_8px_#2DE2E6]" />
              <span>{t("legend.rivers")}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 rounded-full bg-[#7BD389]" />
              <span>{t("legend.canals")}</span>
            </div>
          </>
        ) : null}

        {activeLayers.reservoirs ? (
          <div className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full border border-[#04121F] bg-[#2DE2E6] shadow-[0_0_8px_#2DE2E6]" />
            <span>{t("legend.reservoirs")}</span>
          </div>
        ) : null}

        {activeLayers.commandAreas ? (
          <div className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-3.5 border border-dashed border-[#2DE2E6] bg-[#0FA3B1]/25" />
            <span>{t("legend.commandAreas")}</span>
          </div>
        ) : null}
      </div>

      {activeLayers.waterStress ? (
        <div className="mt-2 border-t border-[#8FD6E8]/12 pt-2">
          <div className="flex items-center justify-between text-[10px]">
            <span className="text-[#FFB454]">
              {t("legend.waterStress")} ({t("demoDataBadge")})
            </span>
            <span className="font-mono-tech text-[#9BB4C7]">20% – 85%</span>
          </div>
          <div
            className="mt-1 h-1.5 w-full rounded-full"
            style={{
              background:
                "linear-gradient(90deg, #0FA3B1 0%, #7BD389 35%, #FFB454 70%, #FF7340 100%)",
            }}
          />
        </div>
      ) : null}

      {choroplethRange && (activeLayers.cropDemand || choroplethRange.mode !== "stress") ? (
        <div className="mt-2 border-t border-[#8FD6E8]/12 pt-2">
          <div className="flex items-center justify-between gap-2 text-[10px]">
            <span className="text-[#2DE2E6]">
              {choroplethRange.mode === "total_demand"
                ? t("legend.cropDemandTotal")
                : choroplethRange.mode === "stress"
                  ? t("legend.waterStress")
                  : t("legend.cropDemand")}
            </span>
            <span className="font-mono-tech text-[#9BB4C7]">
              {choroplethRange.minLabel} – {choroplethRange.maxLabel}
            </span>
          </div>
          <div
            className="mt-1 h-1.5 w-full rounded-full"
            style={{
              background:
                "linear-gradient(90deg, #0FA3B1 0%, #2DE2E6 35%, #7BD389 70%, #FFB454 100%)",
            }}
          />
        </div>
      ) : null}
    </GlassPanel>
  );
}
