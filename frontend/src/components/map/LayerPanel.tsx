"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import {
  ChevronDown,
  ChevronUp,
  Droplets,
  Layers,
  List,
  Map as MapIcon,
  Mountain,
  Radio,
  Shield,
  Sprout,
  Waves,
} from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { MapLayerId } from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";
import { Legend } from "./Legend";

export interface LayerPanelProps {
  supports3D: boolean;
  hasCropDemandLayer?: boolean;
}

const LAYER_CONFIG: {
  id: MapLayerId;
  icon: typeof Layers;
  accent: string;
  isDemo?: boolean;
}[] = [
  { id: "boundaries", icon: Shield, accent: "#2DE2E6" },
  { id: "rivers", icon: Waves, accent: "#2DE2E6" },
  { id: "reservoirs", icon: Droplets, accent: "#7FF3F6" },
  { id: "commandAreas", icon: Layers, accent: "#7BD389" },
  { id: "cropDemand", icon: Sprout, accent: "#2DE2E6", isDemo: true },
  { id: "waterStress", icon: Mountain, accent: "#FFB454", isDemo: true },
  { id: "sensors", icon: Radio, accent: "#7FF3F6", isDemo: true },
];

export function LayerPanel({ supports3D, hasCropDemandLayer = false }: LayerPanelProps) {
  const t = useTranslations("map");
  const {
    activeLayers,
    toggleLayer,
    pitchEnabled,
    setPitchEnabled,
    viewMode,
    setViewMode,
  } = useMapStore();
  const [open, setOpen] = React.useState(true);

  React.useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setOpen(false);
    }
  }, []);

  return (
    <GlassPanel
      tone="default"
      ticks
      className="w-[310px] max-w-[calc(100vw-24px)] overflow-hidden bg-[#04121F]/88 backdrop-blur-xl sm:w-[348px]"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls="layer-panel-body"
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-white/5"
      >
        <span className="flex items-center gap-2 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#2DE2E6]">
          <Layers className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t("layers.title")}</span>
        </span>
        {open ? (
          <ChevronUp className="h-4 w-4 text-[#9BB4C7]" aria-hidden="true" />
        ) : (
          <ChevronDown className="h-4 w-4 text-[#9BB4C7]" aria-hidden="true" />
        )}
      </button>

      {open ? (
        <div
          id="layer-panel-body"
          className="max-h-[38dvh] space-y-2 overflow-y-auto border-t border-[#8FD6E8]/14 px-3.5 py-3 lg:max-h-[46dvh]"
        >
          {LAYER_CONFIG.filter((item) => item.id !== "cropDemand" || hasCropDemandLayer).map((item) => {
            const Icon = item.icon;
            const checked = activeLayers[item.id];
            return (
              <label
                key={item.id}
                className={cn(
                  "flex cursor-pointer items-center justify-between gap-2.5 rounded-md border px-2.5 py-2 transition-colors",
                  checked
                    ? "border-[#2DE2E6]/35 bg-[#0B243B]/75 text-[#ECF6FA]"
                    : "border-transparent bg-transparent text-[#9BB4C7] hover:bg-white/5"
                )}
              >
                <span className="flex min-w-0 items-center gap-2.5">
                  <Icon
                    className="h-3.5 w-3.5 shrink-0"
                    style={{ color: checked ? item.accent : "#7696AF" }}
                    aria-hidden="true"
                  />
                  <span className="text-xs leading-snug">
                    {t(`layers.${item.id}`)}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {item.isDemo ? (
                    <span className="font-mono-tech whitespace-nowrap rounded border border-[#FFB454]/45 bg-[#FFB454]/12 px-1.5 py-0.5 text-[9px] uppercase text-[#FFB454]">
                      {t("demoDataBadge")}
                    </span>
                  ) : null}
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleLayer(item.id)}
                    className="h-3.5 w-3.5 shrink-0 rounded border-[#8FD6E8]/40 bg-[#04121F] accent-[#2DE2E6]"
                  />
                </span>
              </label>
            );
          })}

          <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-[#8FD6E8]/12 pt-2.5">
            {supports3D ? (
              <button
                type="button"
                aria-pressed={pitchEnabled}
                onClick={() => setPitchEnabled(!pitchEnabled)}
                className={cn(
                  "inline-flex flex-1 items-center justify-center gap-1.5 rounded-md border px-2.5 py-1.5 font-mono-tech text-[10px] uppercase tracking-wider transition-colors",
                  pitchEnabled
                    ? "border-[#2DE2E6]/45 bg-[#2DE2E6]/12 text-[#2DE2E6]"
                    : "border-[#8FD6E8]/20 text-[#9BB4C7] hover:text-[#ECF6FA]"
                )}
              >
                <Mountain className="h-3 w-3" aria-hidden="true" />
                <span>{t("controls.terrain3d")}</span>
              </button>
            ) : null}

            <button
              type="button"
              aria-pressed={viewMode === "list"}
              onClick={() => setViewMode(viewMode === "map" ? "list" : "map")}
              className={cn(
                "inline-flex flex-1 items-center justify-center gap-1.5 rounded-md border px-2.5 py-1.5 font-mono-tech text-[10px] uppercase tracking-wider transition-colors",
                viewMode === "list"
                  ? "border-[#7BD389]/45 bg-[#7BD389]/14 text-[#7BD389]"
                  : "border-[#8FD6E8]/20 text-[#9BB4C7] hover:text-[#ECF6FA]"
              )}
            >
              {viewMode === "map" ? (
                <>
                  <List className="h-3 w-3" aria-hidden="true" />
                  <span>{t("controls.listView")}</span>
                </>
              ) : (
                <>
                  <MapIcon className="h-3 w-3" aria-hidden="true" />
                  <span>{t("controls.mapView")}</span>
                </>
              )}
            </button>
          </div>

          <div className="md:hidden">
            <Legend />
          </div>
        </div>
      ) : null}
    </GlassPanel>
  );
}
