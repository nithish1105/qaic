"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { AlertTriangle, ChevronRight, MapPin } from "lucide-react";
import type { IndexedHierarchy } from "@/lib/geo/hierarchy";
import { getRegionName } from "@/lib/geo/naming";
import type { AnyRegionNode, MapMode } from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";

export interface AccessibleRegionListProps {
  hierarchy: IndexedHierarchy | null;
  mode: MapMode;
  onSelectNode?: (node: AnyRegionNode) => void;
}

export function AccessibleRegionList({
  hierarchy,
  mode,
  onSelectNode,
}: AccessibleRegionListProps) {
  const t = useTranslations("map");
  const {
    language,
    selectedDistrictLgd,
    selectedMandalLgd,
    selectedVillageLgd,
    selectRegion,
    setViewMode,
  } = useMapStore();

  if (!hierarchy) return null;

  const districts =
    mode === "farmer" && selectedDistrictLgd
      ? hierarchy.raw.state.districts.filter((d) => d.lgdCode === selectedDistrictLgd)
      : hierarchy.raw.state.districts;

  return (
    <div
      role="region"
      aria-label={t("accessibleList.heading")}
      className="h-full overflow-y-auto bg-[#04121F] px-4 py-24 sm:px-8 lg:px-12"
    >
      <div className="mx-auto max-w-4xl">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#8FD6E8]/18 pb-4">
          <div>
            <h2 className="font-display text-2xl text-[#ECF6FA]">
              {t("accessibleList.heading")}
            </h2>
            <p className="mt-1 text-xs text-[#9BB4C7]">
              {t("accessibleList.description")}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setViewMode("map")}
            className="rounded-md border border-[#2DE2E6]/45 bg-[#2DE2E6]/12 px-3 py-1.5 font-mono-tech text-xs text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
          >
            {t("controls.mapView")}
          </button>
        </div>

        <ul className="mt-6 space-y-4">
          {districts.map((dist) => {
            const isDistExpanded = selectedDistrictLgd === dist.lgdCode;
            const mandals =
              mode === "farmer" && selectedMandalLgd
                ? dist.mandals.filter((m) => m.lgdCode === selectedMandalLgd)
                : dist.mandals;

            return (
              <li
                key={dist.id}
                className="rounded-lg border border-[#8FD6E8]/15 bg-[#071A2C]/70 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <button
                    type="button"
                    disabled={mode === "farmer"}
                    onClick={() => {
                      selectRegion({
                        id: dist.id,
                        level: "district",
                        districtLgd: dist.lgdCode,
                      });
                      onSelectNode?.(dist);
                    }}
                    className="flex items-center gap-2 text-left text-base font-medium text-[#ECF6FA] hover:text-[#2DE2E6]"
                  >
                    <ChevronRight
                      className={cn(
                        "h-4 w-4 text-[#2DE2E6] transition-transform",
                        isDistExpanded ? "rotate-90" : ""
                      )}
                      aria-hidden="true"
                    />
                    <span>{getRegionName(dist.name, language)}</span>
                    <span className="font-mono-tech text-xs text-[#7696AF]">
                      LGD {dist.lgdCode}
                    </span>
                  </button>

                  <div className="flex items-center gap-3 font-mono-tech text-xs text-[#9BB4C7]">
                    <span>{dist.areaSqKm} km²</span>
                    <span className="text-[#FFB454]">
                      {t("demoDataBadge")}: {Math.round(dist.demoStressIndex * 100)}%
                    </span>
                  </div>
                </div>

                {(isDistExpanded || mode === "farmer") && mandals.length > 0 ? (
                  <ul className="mt-3 space-y-2 border-l border-[#2DE2E6]/25 pl-4">
                    {mandals.map((mandal) => {
                      const isMandalExpanded = selectedMandalLgd === mandal.lgdCode;
                      const villages =
                        mode === "farmer" && selectedVillageLgd
                          ? mandal.villages.filter((v) => v.lgdCode === selectedVillageLgd)
                          : mandal.villages;

                      return (
                        <li key={mandal.id} className="rounded bg-[#04121F]/65 p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <button
                              type="button"
                              disabled={mode === "farmer"}
                              onClick={() => {
                                selectRegion({
                                  id: mandal.id,
                                  level: "mandal",
                                  districtLgd: dist.lgdCode,
                                  mandalLgd: mandal.lgdCode,
                                });
                                onSelectNode?.(mandal);
                              }}
                              className="flex items-center gap-2 text-left text-sm font-medium text-[#ECF6FA] hover:text-[#7BD389]"
                            >
                              <span>{getRegionName(mandal.name, language)}</span>
                              <span className="font-mono-tech text-[11px] text-[#7696AF]">
                                LGD {mandal.lgdCode}
                              </span>
                            </button>
                            {!mandal.hasVillagePolygons ? (
                              <span className="inline-flex items-center gap-1 font-mono-tech text-[10px] text-[#FFB454]">
                                <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                                {t("approximateShort")}
                              </span>
                            ) : null}
                          </div>

                          {(isMandalExpanded || mode === "farmer") && villages.length > 0 ? (
                            <ul className="mt-2.5 grid gap-1.5 sm:grid-cols-2">
                              {villages.map((village) => (
                                <li key={village.id}>
                                  <button
                                    type="button"
                                    disabled={mode === "farmer"}
                                    onClick={() => {
                                      selectRegion({
                                        id: village.id,
                                        level: "village",
                                        districtLgd: dist.lgdCode,
                                        mandalLgd: mandal.lgdCode,
                                        villageLgd: village.lgdCode,
                                      });
                                      onSelectNode?.(village);
                                    }}
                                    className="flex w-full items-center justify-between gap-2 rounded border border-[#8FD6E8]/12 bg-[#071A2C]/60 px-2.5 py-1.5 text-left text-xs text-[#A5BED0] hover:border-[#FFB454]/50 hover:text-[#ECF6FA]"
                                  >
                                    <span className="flex items-center gap-1.5 truncate">
                                      <MapPin className="h-3 w-3 shrink-0 text-[#7BD389]" aria-hidden="true" />
                                      <span className="truncate">
                                        {getRegionName(village.name, language)}
                                      </span>
                                    </span>
                                    <span className="font-mono-tech text-[10px] text-[#7696AF]">
                                      {village.lgdCode}
                                    </span>
                                  </button>
                                </li>
                              ))}
                            </ul>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
