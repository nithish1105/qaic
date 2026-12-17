"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { ChevronRight, Home, Lock } from "lucide-react";
import type { IndexedHierarchy } from "@/lib/geo/hierarchy";
import { getAncestryChain } from "@/lib/geo/hierarchy";
import { getRegionName } from "@/lib/geo/naming";
import type { AnyRegionNode, MapMode } from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";

export interface BreadcrumbProps {
  hierarchy: IndexedHierarchy | null;
  mode: MapMode;
  onSelectNode?: (node: AnyRegionNode) => void;
}

export function Breadcrumb({ hierarchy, mode, onSelectNode }: BreadcrumbProps) {
  const t = useTranslations("map");
  const { selectedRegionId, language, selectRegion, resetToState } = useMapStore();

  const chain = React.useMemo(() => {
    if (!hierarchy) return [];
    return getAncestryChain(hierarchy, selectedRegionId);
  }, [hierarchy, selectedRegionId]);

  const handleClick = (node: AnyRegionNode) => {
    if (mode === "farmer") return;
    if (node.level === "state") {
      resetToState();
    } else if (node.level === "district") {
      selectRegion({
        id: node.id,
        level: "district",
        districtLgd: node.lgdCode,
      });
    } else if (node.level === "mandal") {
      selectRegion({
        id: node.id,
        level: "mandal",
        districtLgd: node.parentLgd,
        mandalLgd: node.lgdCode,
      });
    } else {
      selectRegion({
        id: node.id,
        level: "village",
        districtLgd: node.distLgd,
        mandalLgd: node.parentLgd,
        villageLgd: node.lgdCode,
      });
    }
    onSelectNode?.(node);
  };

  return (
    <nav
      aria-label={t("breadcrumbAria")}
      className="flex flex-wrap items-center gap-1.5 rounded-lg border border-[#8FD6E8]/20 bg-[#04121F]/82 px-3 py-2 backdrop-blur-md shadow-[0_14px_40px_rgba(2,10,18,0.5)]"
    >
      <span className="mr-1 inline-flex items-center gap-1.5 rounded border border-[#2DE2E6]/30 bg-[#2DE2E6]/10 px-2 py-0.5 font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#2DE2E6]">
        {mode === "farmer" ? (
          <>
            <Lock className="h-3 w-3" aria-hidden="true" />
            <span>{t(`modes.${mode}`)}</span>
          </>
        ) : (
          <span>{t(`modes.${mode}`)}</span>
        )}
      </span>

      <ol className="flex flex-wrap items-center gap-1 text-xs sm:text-sm">
        {chain.map((node, index) => {
          const isLast = index === chain.length - 1;
          const label = getRegionName(node.name, language);
          return (
            <li key={node.id} className="flex items-center gap-1">
              {index > 0 ? (
                <ChevronRight className="h-3.5 w-3.5 text-[#7696AF]" aria-hidden="true" />
              ) : null}
              <button
                type="button"
                disabled={isLast || mode === "farmer"}
                onClick={() => handleClick(node)}
                aria-current={isLast ? "location" : undefined}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded px-2 py-0.5 transition-colors",
                  isLast
                    ? "font-medium text-[#ECF6FA]"
                    : mode === "farmer"
                      ? "cursor-default text-[#9BB4C7]"
                      : "text-[#9BB4C7] hover:bg-[#0B243B] hover:text-[#2DE2E6]"
                )}
              >
                {index === 0 ? (
                  <Home className="h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
                ) : null}
                <span>{label}</span>
                {isLast ? (
                  <span className="font-mono-tech ml-1 rounded bg-[#0B243B] px-1.5 py-0.2 text-[10px] text-[#7BD389]">
                    LGD {node.lgdCode}
                  </span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
