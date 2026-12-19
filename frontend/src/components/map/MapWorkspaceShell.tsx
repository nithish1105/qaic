"use client";

import * as React from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { ArrowLeft } from "lucide-react";
import { LanguageSwitcher } from "@/components/language-switcher";
import { useInsideAdminShell } from "@/components/admin/AdminPortalContext";
import { MapCanvas } from "./MapCanvas";
import type { MapLayerId, MapMode, RegionLevel } from "@/lib/geo/types";

export interface MapWorkspaceShellProps {
  mode: MapMode;
  initialRegion?: {
    level: RegionLevel;
    lgdCode: number;
  };
  enabledLayers?: MapLayerId[];
  choroplethGeoJson?: GeoJSON.FeatureCollection | null;
  choroplethMode?: "demand_per_ha" | "total_demand" | "stress";
  onDemandPointClick?: (villageLgdCode: number) => void;
}

export function MapWorkspaceShell({
  mode,
  initialRegion,
  enabledLayers,
  choroplethGeoJson,
  choroplethMode,
  onDemandPointClick,
}: MapWorkspaceShellProps) {
  const t = useTranslations("map");
  const navT = useTranslations("nav");
  const insideAdminShell = useInsideAdminShell();

  if (insideAdminShell && mode === "admin") {
    return (
      <div className="relative h-[calc(100dvh-8.5rem)] min-h-[600px] w-full overflow-hidden rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] text-[#ECF6FA]">
        <MapCanvas
          mode={mode}
          initialRegion={initialRegion}
          enabledLayers={enabledLayers}
          choroplethGeoJson={choroplethGeoJson}
          choroplethMode={choroplethMode}
          onDemandPointClick={onDemandPointClick}
        />
      </div>
    );
  }

  return (
    <div className="relative h-[100dvh] w-full overflow-hidden bg-[#04121F] text-[#ECF6FA]">
      <header className="fixed inset-x-0 top-0 z-40 border-b border-[#8FD6E8]/15 bg-[#04121F]/85 backdrop-blur-lg">
        <div className="mx-auto flex h-14 max-w-[96rem] items-center justify-between gap-3 px-4 sm:h-16 sm:px-6">
          <div className="flex items-center gap-3 sm:gap-5">
            <Link
              href="/"
              className="group flex items-center gap-2.5 focus-visible:rounded-md"
            >
              <span className="grid h-8 w-8 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-base font-semibold text-[#2DE2E6]">
                Q
              </span>
              <span className="font-mono-tech hidden text-xs font-semibold tracking-[0.18em] text-[#ECF6FA] sm:inline">
                {navT("brand")}
              </span>
            </Link>

            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-md border border-[#8FD6E8]/20 bg-[#071A2C]/70 px-2.5 py-1 text-xs text-[#A5BED0] transition-colors hover:border-[#2DE2E6]/50 hover:text-[#ECF6FA]"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("backToOverview")}</span>
            </Link>

            {mode === "admin" ? (
              <span className="hidden rounded-full border border-[#FFB454]/40 bg-[#FFB454]/10 px-3 py-0.5 font-mono-tech text-[10px] tracking-wider text-[#FFB454] md:inline-flex">
                {t("adminStubNotice")}
              </span>
            ) : null}
          </div>

          <div className="flex items-center gap-2.5">
            <Link
              href={mode === "admin" ? "/map" : "/admin/map"}
              className="hidden rounded-md border border-[#8FD6E8]/20 px-2.5 py-1.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#9BB4C7] transition-colors hover:border-[#2DE2E6]/50 hover:text-[#2DE2E6] sm:inline-flex"
            >
              {mode === "admin" ? "/map" : "/admin/map"}
            </Link>
            <LanguageSwitcher compact />
          </div>
        </div>
      </header>

      <main className="h-full w-full">
        <MapCanvas
          mode={mode}
          initialRegion={initialRegion}
          enabledLayers={enabledLayers}
          choroplethGeoJson={choroplethGeoJson}
          choroplethMode={choroplethMode}
          onDemandPointClick={onDemandPointClick}
        />
      </main>
    </div>
  );
}
