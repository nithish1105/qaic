"use client";

import * as React from "react";
import Fuse from "fuse.js";
import { useTranslations } from "next-intl";
import { MapPin, Search, X } from "lucide-react";
import type { IndexedHierarchy } from "@/lib/geo/hierarchy";
import type { AnyRegionNode, MapMode, SearchEntry } from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";
import { cn } from "@/lib/utils";

export interface SearchBoxProps {
  hierarchy: IndexedHierarchy | null;
  mode: MapMode;
  onSelectNode?: (node: AnyRegionNode) => void;
}

export function SearchBox({ hierarchy, mode, onSelectNode }: SearchBoxProps) {
  const t = useTranslations("map");
  const { language, selectRegion } = useMapStore();
  const [query, setQuery] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const [activeIndex, setActiveIndex] = React.useState(0);
  const containerRef = React.useRef<HTMLDivElement | null>(null);

  const fuse = React.useMemo(() => {
    if (!hierarchy) return null;
    return new Fuse(hierarchy.searchEntries, {
      keys: [
        { name: "nameEn", weight: 2 },
        { name: "nameTe", weight: 2 },
        { name: "nameHi", weight: 1.5 },
        { name: "nameTa", weight: 1.5 },
        { name: "lgdCode", weight: 1 },
      ],
      threshold: 0.34,
      ignoreLocation: true,
      minMatchCharLength: 1,
    });
  }, [hierarchy]);

  const results = React.useMemo<SearchEntry[]>(() => {
    if (!fuse || !query.trim()) return [];
    return fuse
      .search(query.trim(), { limit: 10 })
      .map((r) => r.item);
  }, [fuse, query]);

  React.useEffect(() => {
    setActiveIndex(0);
  }, [results]);

  React.useEffect(() => {
    const onPointerDown = (e: MouseEvent) => {
      if (!containerRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, []);

  if (mode === "farmer") {
    return null;
  }

  const pickEntry = (entry: SearchEntry) => {
    if (!hierarchy) return;
    if (entry.level === "district") {
      selectRegion({
        id: entry.id,
        level: "district",
        districtLgd: entry.distLgd,
      });
    } else if (entry.level === "mandal") {
      selectRegion({
        id: entry.id,
        level: "mandal",
        districtLgd: entry.distLgd,
        mandalLgd: entry.mandalLgd ?? entry.lgdCode,
      });
    } else {
      selectRegion({
        id: entry.id,
        level: "village",
        districtLgd: entry.distLgd,
        mandalLgd: entry.mandalLgd ?? null,
        villageLgd: entry.lgdCode,
      });
    }
    const node = hierarchy.byId.get(entry.id);
    if (node) onSelectNode?.(node);
    setQuery("");
    setOpen(false);
  };

  const getPrimaryLabel = (entry: SearchEntry) => {
    switch (language) {
      case "te":
        return entry.nameTe || entry.nameEn;
      case "hi":
        return entry.nameHi || entry.nameEn;
      case "ta":
        return entry.nameTa || entry.nameEn;
      default:
        return entry.nameEn;
    }
  };

  return (
    <div ref={containerRef} className="relative w-full max-w-sm">
      <div className="relative flex items-center">
        <Search
          className="pointer-events-none absolute left-3 h-4 w-4 text-[#2DE2E6]"
          aria-hidden="true"
        />
        <input
          type="search"
          role="combobox"
          aria-expanded={open && results.length > 0}
          aria-controls="ap-map-search-listbox"
          aria-label={t("searchPlaceholder")}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onFocus={() => {
            if (query.trim()) setOpen(true);
          }}
          onKeyDown={(e) => {
            if (!open || results.length === 0) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActiveIndex((i) => (i + 1) % results.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActiveIndex((i) => (i - 1 + results.length) % results.length);
            } else if (e.key === "Enter" && results[activeIndex]) {
              e.preventDefault();
              pickEntry(results[activeIndex]);
            } else if (e.key === "Escape") {
              setOpen(false);
            }
          }}
          placeholder={t("searchPlaceholder")}
          className="h-10 w-full rounded-lg border border-[#8FD6E8]/22 bg-[#04121F]/85 pl-9 pr-9 text-xs text-[#ECF6FA] placeholder:text-[#7696AF] backdrop-blur-md focus:border-[#2DE2E6] focus:outline-none sm:text-sm"
        />
        {query ? (
          <button
            type="button"
            aria-label={t("clearSearch")}
            onClick={() => {
              setQuery("");
              setOpen(false);
            }}
            className="absolute right-2.5 rounded p-1 text-[#7696AF] hover:text-[#ECF6FA]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {open && query.trim() ? (
        <ul
          id="ap-map-search-listbox"
          role="listbox"
          className="absolute z-50 mt-1.5 max-h-72 w-full overflow-y-auto rounded-lg border border-[#8FD6E8]/25 bg-[#04121F]/96 p-1.5 backdrop-blur-xl shadow-[0_24px_64px_rgba(2,10,18,0.85)]"
        >
          {results.length === 0 ? (
            <li className="px-3 py-2.5 text-xs text-[#7696AF]">
              {t("noSearchResults")}
            </li>
          ) : (
            results.map((entry, idx) => {
              const active = idx === activeIndex;
              const primary = getPrimaryLabel(entry);
              const secondary =
                language === "te"
                  ? entry.nameEn
                  : entry.nameTe !== entry.nameEn
                    ? entry.nameTe
                    : null;
              return (
                <li
                  key={entry.id}
                  role="option"
                  aria-selected={active}
                >
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => pickEntry(entry)}
                    className={cn(
                      "flex w-full items-start justify-between gap-2 rounded-md px-3 py-2 text-left transition-colors",
                      active
                        ? "bg-[#2DE2E6]/14 text-[#ECF6FA]"
                        : "text-[#A5BED0] hover:bg-white/5"
                    )}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 truncate text-xs font-medium text-[#ECF6FA] sm:text-sm">
                        <MapPin className="h-3.5 w-3.5 shrink-0 text-[#2DE2E6]" aria-hidden="true" />
                        <span className="truncate">{primary}</span>
                        {secondary ? (
                          <span className="truncate text-[11px] text-[#9BB4C7]">
                            ({secondary})
                          </span>
                        ) : null}
                      </div>
                      <div className="mt-0.5 pl-5 text-[11px] text-[#7696AF]">
                        {language === "te" ? entry.parentPathTe : entry.parentPathEn} · LGD{" "}
                        {entry.lgdCode}
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-col items-end gap-1">
                      <span className="font-mono-tech rounded border border-[#8FD6E8]/20 bg-[#071A2C] px-1.5 py-0.5 text-[10px] uppercase text-[#2DE2E6]">
                        {t(`levels.${entry.level}`)}
                      </span>
                      {entry.approximate ? (
                        <span className="font-mono-tech text-[9px] text-[#FFB454]">
                          {t("approximateShort")}
                        </span>
                      ) : null}
                    </div>
                  </button>
                </li>
              );
            })
          )}
        </ul>
      ) : null}
    </div>
  );
}
