"use client";

import * as React from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Droplets,
  FileText,
  Gauge,
  Sprout,
} from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { IndexedHierarchy } from "@/lib/geo/hierarchy";
import { getAncestryChain } from "@/lib/geo/hierarchy";
import { getRegionName, getSecondaryRegionName } from "@/lib/geo/naming";
import type {
  AnyRegionNode,
  DistrictNode,
  MandalNode,
  MapMode,
  VillageNode,
} from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";

export interface RegionPanelProps {
  hierarchy: IndexedHierarchy | null;
  mode: MapMode;
  onSelectNode?: (node: AnyRegionNode) => void;
}

const MODULE_SLOTS = [
  { key: "waterAllocation", icon: Droplets, tone: "text-[#2DE2E6]", adminHref: "/admin/allocations", farmerHref: "/farmer" },
  { key: "cropDemand", icon: Sprout, tone: "text-[#7BD389]", adminHref: "/admin/demand", farmerHref: "/farmer" },
  { key: "groundwater", icon: Gauge, tone: "text-[#0FA3B1]", adminHref: "/admin/groundwater", farmerHref: "/farmer" },
  { key: "requests", icon: FileText, tone: "text-[#FFB454]", adminHref: "/admin/requests", farmerHref: "/farmer/request" },
] as const;

export function RegionPanel({ hierarchy, mode, onSelectNode }: RegionPanelProps) {
  const t = useTranslations("map");
  const { selectedRegionId, language, selectRegion } = useMapStore();
  const [mobileExpanded, setMobileExpanded] = React.useState(false);

  const region = React.useMemo(() => {
    if (!hierarchy) return null;
    return hierarchy.byId.get(selectedRegionId) ?? hierarchy.raw.state;
  }, [hierarchy, selectedRegionId]);

  const ancestry = React.useMemo(() => {
    if (!hierarchy || !region) return [];
    return getAncestryChain(hierarchy, region.id);
  }, [hierarchy, region]);

  const children = React.useMemo<(DistrictNode | MandalNode | VillageNode)[]>(() => {
    if (!region || mode === "farmer") return [];
    if (region.level === "state") return region.districts;
    if (region.level === "district") return region.mandals;
    if (region.level === "mandal") return region.villages;
    return [];
  }, [region, mode]);

  if (!region) {
    return (
      <GlassPanel className="w-full p-5 lg:w-[370px]">
        <div className="h-4 w-32 animate-pulse rounded bg-[#0B243B]" />
        <div className="mt-3 h-7 w-48 animate-pulse rounded bg-[#0B243B]" />
      </GlassPanel>
    );
  }

  const primaryName = getRegionName(region.name, language);
  const secondaryName = getSecondaryRegionName(region.name, language);
  const isVillage = region.level === "village";
  const isMandal = region.level === "mandal";
  const isApproximate = isVillage && region.approximate;
  const missingVillagePolys = isMandal && !region.hasVillagePolygons;

  const handleChildClick = (child: DistrictNode | MandalNode | VillageNode) => {
    if (child.level === "district") {
      selectRegion({ id: child.id, level: "district", districtLgd: child.lgdCode });
    } else if (child.level === "mandal") {
      selectRegion({
        id: child.id,
        level: "mandal",
        districtLgd: child.parentLgd,
        mandalLgd: child.lgdCode,
      });
    } else {
      selectRegion({
        id: child.id,
        level: "village",
        districtLgd: child.distLgd,
        mandalLgd: child.parentLgd,
        villageLgd: child.lgdCode,
      });
    }
    onSelectNode?.(child);
  };

  return (
    <GlassPanel
      tone="aqua"
      ticks
      className={cn(
        "flex w-full flex-col bg-[#04121F]/90 backdrop-blur-xl lg:h-full lg:w-[380px]",
        "rounded-t-2xl lg:rounded-lg"
      )}
    >
      {/* Mobile Bottom-Sheet Pull Handle */}
      <button
        type="button"
        onClick={() => setMobileExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between border-b border-[#8FD6E8]/12 px-5 py-3.5 lg:hidden"
        aria-expanded={mobileExpanded}
      >
        <span className="flex min-w-0 items-center gap-2.5 text-xs font-medium text-[#ECF6FA]">
          <span className="h-1 w-7 shrink-0 rounded-full bg-[#8FD6E8]/40" />
          <span className="truncate">{primaryName}</span>
          <span className="font-mono-tech shrink-0 rounded bg-[#0B243B] px-1.5 py-0.5 text-[10px] text-[#2DE2E6]">
            LGD {region.lgdCode}
          </span>
        </span>
        {mobileExpanded ? (
          <ChevronDown className="h-4 w-4 shrink-0 text-[#9BB4C7]" />
        ) : (
          <ChevronUp className="h-4 w-4 shrink-0 text-[#9BB4C7]" />
        )}
      </button>

      <div
        className={cn(
          "overflow-y-auto p-5 sm:p-6",
          mobileExpanded
            ? "max-h-[58dvh]"
            : "hidden lg:block lg:max-h-none lg:flex-1"
        )}
      >
        {/* Header Metadata */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono-tech text-[10px] uppercase tracking-[0.2em] text-[#2DE2E6]">
            {`${t(`levels.${region.level}`)} // LGD ${region.lgdCode}`}
          </span>
          <span className="font-mono-tech rounded border border-[#FFB454]/40 bg-[#FFB454]/10 px-2 py-0.5 text-[10px] text-[#FFB454]">
            {t("demoDataBadge")}: {Math.round(region.demoStressIndex * 100)}%
          </span>
        </div>

        <h2 className="mt-2.5 font-display text-2xl font-normal text-[#ECF6FA] sm:text-3xl">
          {primaryName}
        </h2>
        {secondaryName ? (
          <p className="mt-0.5 text-sm text-[#9BB4C7]">{secondaryName}</p>
        ) : null}

        {/* Parent Hierarchy */}
        {ancestry.length > 1 ? (
          <p className="mt-2 text-xs text-[#7696AF]">
            {ancestry
              .slice(0, -1)
              .map((n) => getRegionName(n.name, language))
              .join(" → ")}
          </p>
        ) : null}

        {/* Approximate / Partial Boundary Transparency Banner */}
        {isApproximate ? (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-[#FFB454]/40 bg-[#FFB454]/10 p-2.5 text-xs text-[#FFB454]">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("approximateNotice")}</span>
          </div>
        ) : null}

        {missingVillagePolys ? (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-[#8FD6E8]/25 bg-[#0B243B]/75 p-2.5 text-xs text-[#A5BED0]">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
            <span>{t("sampleBoundaryNotice")}</span>
          </div>
        ) : null}

        {/* Key Spatial Specs */}
        <dl className="mt-5 grid grid-cols-2 gap-3 border-y border-[#8FD6E8]/14 py-4">
          <div>
            <dt className="font-mono-tech text-[10px] uppercase tracking-[0.15em] text-[#7696AF]">
              {t("regionPanel.area")}
            </dt>
            <dd className="font-mono-tech mt-1 text-base font-medium text-[#ECF6FA]">
              {region.areaSqKm > 0
                ? `${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(region.areaSqKm)} km²`
                : t("approximateShort")}
            </dd>
          </div>
          <div>
            <dt className="font-mono-tech text-[10px] uppercase tracking-[0.15em] text-[#7696AF]">
              {t("regionPanel.lgdCode")}
            </dt>
            <dd className="font-mono-tech mt-1 text-base font-medium text-[#2DE2E6]">
              {region.lgdCode}
            </dd>
          </div>
        </dl>

        {/* Connected Portal Modules */}
        <div className="mt-5">
          <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#7696AF]">
            {t("regionPanel.slotsHeading")}
          </div>
          <div className="mt-2.5 grid grid-cols-2 gap-2.5">
            {MODULE_SLOTS.map(({ key, icon: Icon, tone, adminHref, farmerHref }) => (
              <Link
                key={key}
                href={mode === "farmer" ? farmerHref : adminHref}
                className="group rounded-md border border-[#8FD6E8]/22 bg-[#071A2C]/65 p-3 transition-colors hover:border-[#2DE2E6]/50 hover:bg-[#0B243B]"
              >
                <div className="flex items-center justify-between">
                  <Icon className={cn("h-3.5 w-3.5", tone)} aria-hidden="true" />
                  <span className="h-1.5 w-1.5 rounded-full bg-[#7BD389]/80" />
                </div>
                <div className="mt-2 text-xs font-medium text-[#ECF6FA] group-hover:text-[#2DE2E6]">
                  {t(`regionPanel.slots.${key}`)}
                </div>
                <div className="mt-1 text-[10px] leading-snug text-[#9BB4C7]">
                  {t("regionPanel.openModule")}
                </div>
              </Link>
            ))}
          </div>
        </div>

        {/* Drill-down Children Directory */}
        {children.length > 0 ? (
          <div className="mt-6">
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#7696AF]">
                {region.level === "state"
                  ? t("regionPanel.districtsCount", { count: children.length })
                  : region.level === "district"
                    ? t("regionPanel.mandalsCount", { count: children.length })
                    : t("regionPanel.villagesCount", { count: children.length })}
              </span>
            </div>
            <ul className="mt-2.5 max-h-56 space-y-1 overflow-y-auto pr-1">
              {children.map((child) => (
                <li key={child.id}>
                  <button
                    type="button"
                    onClick={() => handleChildClick(child)}
                    className="flex w-full items-center justify-between gap-2 rounded-md border border-[#8FD6E8]/10 bg-[#071A2C]/55 px-3 py-2 text-left text-xs text-[#A5BED0] transition-colors hover:border-[#2DE2E6]/45 hover:bg-[#0B243B] hover:text-[#ECF6FA]"
                  >
                    <span className="truncate font-medium">
                      {getRegionName(child.name, language)}
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5 font-mono-tech text-[10px] text-[#7696AF]">
                      {"approximate" in child && child.approximate ? (
                        <span className="text-[#FFB454]">~</span>
                      ) : null}
                      <span>{child.lgdCode}</span>
                      <ChevronRight className="h-3 w-3 text-[#2DE2E6]" aria-hidden="true" />
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </GlassPanel>
  );
}
