"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { ArrowRight, Bot, MapPin, Search, X } from "lucide-react";
import { apiClient, type RegionSummary } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";

const AdminAssistantPanel = dynamic(
  () => import("@/components/assistant/AdminAssistantPanel").then((m) => m.AdminAssistantPanel),
  { ssr: false }
);

export interface NavItemSpec {
  id: string;
  href: string;
  labelKey: string;
  roles: string[];
  keywords: string;
}

export const ADMIN_NAV_SPECS: NavItemSpec[] = [
  { id: "overview", href: "/admin", labelKey: "nav.overview", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "overview home kpi attention gauges" },
  { id: "map", href: "/admin/map", labelKey: "nav.map", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "map gis districts mandals villages terrain" },
  { id: "network", href: "/admin/network", labelKey: "nav.network", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "network canals schematic graph legal constraints" },
  { id: "water", href: "/admin/water", labelKey: "nav.water", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "reservoirs water availability telemetry manual observation canal flow" },
  { id: "demand", href: "/admin/demand", labelKey: "nav.demand", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "demand stress fao56 crops forecasting" },
  { id: "optimizer", href: "/admin/optimizer", labelKey: "nav.optimizer", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "optimizer milp qaoa quantum qubo benchmark" },
  { id: "allocations", href: "/admin/allocations", labelKey: "nav.allocations", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "allocations plans approve reject withdraw pdf two person" },
  { id: "requests", href: "/admin/requests", labelKey: "nav.requests", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "farmer requests queue sla bulk review" },
  { id: "soil", href: "/admin/soil-reports", labelKey: "nav.soilReports", roles: ["super_admin", "water_admin", "analyst"], keywords: "soil reports verification ocr queue" },
  { id: "groundwater", href: "/admin/groundwater", labelKey: "nav.groundwater", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "groundwater piezometer sensors prompt 10" },
  { id: "transfers", href: "/admin/transfers", labelKey: "nav.transfers", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "transfer scenarios inter-basin prompt 9" },
  { id: "reports", href: "/admin/reports", labelKey: "nav.reports", roles: ["super_admin", "water_admin", "analyst", "auditor"], keywords: "reports export pdf xlsx csv scheduled email" },
  { id: "imports", href: "/admin/imports", labelKey: "nav.imports", roles: ["super_admin", "water_admin", "analyst"], keywords: "data health provenance csv import wizard rollback" },
  { id: "audit", href: "/admin/audit", labelKey: "nav.audit", roles: ["super_admin", "auditor"], keywords: "audit logs compliance hash chain verify export" },
  { id: "settings", href: "/admin/settings", labelKey: "nav.settings", roles: ["super_admin", "water_admin"], keywords: "users roles scopes 2fa farmer verification reset settings alert rules" },
];

export function AdminCommandPalette() {
  const { user, paletteOpen, setPaletteOpen, paletteMode, setPaletteMode, districts } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const router = useRouter();
  const [query, setQuery] = React.useState("");
  const [villages, setVillages] = React.useState<RegionSummary[]>([]);
  const [selectedIdx, setSelectedIdx] = React.useState(0);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const mode = paletteMode;
  const setMode = setPaletteMode;

  React.useEffect(() => {
    if (paletteOpen) {
      setQuery("");
      setSelectedIdx(0);
      setTimeout(() => inputRef.current?.focus(), 20);
      const onKey = (ev: KeyboardEvent) => {
        if (ev.key === "Escape") setPaletteOpen(false);
      };
      window.addEventListener("keydown", onKey);
      return () => window.removeEventListener("keydown", onKey);
    }
  }, [paletteOpen, setPaletteOpen]);

  React.useEffect(() => {
    const onCmdK = (ev: KeyboardEvent) => {
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") {
        setMode("search");
      }
    };
    window.addEventListener("keydown", onCmdK);
    return () => window.removeEventListener("keydown", onCmdK);
  }, [setMode]);

  React.useEffect(() => {
    if (!paletteOpen || query.trim().length < 2) {
      setVillages([]);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await apiClient.listPublicVillages({ q: query.trim(), limit: 6 });
        setVillages(res.items);
      } catch {
        setVillages([]);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [paletteOpen, query]);

  const role = user?.role || "";
  const allowedNav = React.useMemo(
    () => ADMIN_NAV_SPECS.filter((item) => item.roles.includes(role)),
    [role]
  );

  const navMatches = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return allowedNav.slice(0, 8);
    return allowedNav.filter(
      (n) =>
        t(n.labelKey).toLowerCase().includes(q) ||
        n.keywords.includes(q) ||
        n.href.includes(q)
    );
  }, [allowedNav, query, t]);

  const districtMatches = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return districts
      .filter((d) => d.name_en.toLowerCase().includes(q) || String(d.lgd_code).includes(q))
      .slice(0, 4);
  }, [districts, query]);

  const combined = React.useMemo(
    () => [
      ...navMatches.map((n) => ({
        key: `nav:${n.id}`,
        title: t(n.labelKey),
        subtitle: n.href,
        href: n.href,
        kind: "nav" as const,
      })),
      ...districtMatches.map((d) => ({
        key: `dist:${d.lgd_code}`,
        title: `${d.name_en} (LGD ${d.lgd_code})`,
        subtitle: "/admin/water",
        href: `/admin/water?district=${d.lgd_code}`,
        kind: "region" as const,
      })),
      ...villages.map((v) => ({
        key: `vil:${v.lgd_code}`,
        title: `${v.name_en} (Village LGD ${v.lgd_code})`,
        subtitle: "/admin/map",
        href: `/admin/map?village=${v.lgd_code}`,
        kind: "region" as const,
      })),
    ],
    [navMatches, districtMatches, villages, t]
  );

  if (!paletteOpen) return null;

  function go(href: string) {
    setPaletteOpen(false);
    router.push(href);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-[#020A12]/75 px-4 pt-[12vh] backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={t("palette.title")}
      onClick={(e) => {
        if (e.target === e.currentTarget) setPaletteOpen(false);
      }}
    >
      <div className="q-panel w-full max-w-xl overflow-hidden rounded-2xl border border-[#2DE2E6]/35 bg-[#071A2C] shadow-2xl">
        <div className="flex items-center gap-2 border-b border-[#8FD6E8]/15 px-4 py-2 text-xs">
          <button
            type="button"
            onClick={() => setMode("search")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition ${
              mode === "search" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7] hover:text-[#ECF6FA]"
            }`}
          >
            <Search className="h-3.5 w-3.5" /> Command Search
          </button>
          <button
            type="button"
            onClick={() => setMode("assistant")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition ${
              mode === "assistant" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7] hover:text-[#ECF6FA]"
            }`}
          >
            <Bot className="h-3.5 w-3.5" /> Read-Only Official Assistant
          </button>
          <button
            type="button"
            onClick={() => setPaletteOpen(false)}
            aria-label={t("actions.close")}
            className="ml-auto rounded-md p-1 text-[#9BB4C7] hover:bg-[#0B243B] hover:text-[#ECF6FA]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {mode === "assistant" ? (
          <AdminAssistantPanel />
        ) : (
          <>
            <div className="flex items-center gap-3 border-b border-[#8FD6E8]/15 px-4 py-3">
              <Search className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setSelectedIdx(0);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setPaletteOpen(false);
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setSelectedIdx((i) => Math.min(Math.max(0, combined.length - 1), i + 1));
                  }
                  if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setSelectedIdx((i) => Math.max(0, i - 1));
                  }
                  if (e.key === "Enter" && combined[selectedIdx]) {
                    e.preventDefault();
                    go(combined[selectedIdx].href);
                  }
                }}
                placeholder={t("palette.placeholder")}
                aria-label={t("palette.placeholder")}
                className="w-full bg-transparent text-sm text-[#ECF6FA] placeholder-[#9BB4C7]/60 focus:outline-none"
              />
            </div>

            <div className="max-h-80 overflow-y-auto p-2">
              {combined.length === 0 ? (
                <p className="px-3 py-6 text-center text-xs text-[#9BB4C7]">{t("palette.noMatches")}</p>
              ) : (
                <ul role="listbox" className="space-y-1">
                  {combined.map((item, idx) => (
                    <li key={item.key}>
                      <button
                        type="button"
                        onClick={() => go(item.href)}
                        className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left text-xs transition-colors ${
                          idx === selectedIdx
                            ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                            : "text-[#ECF6FA] hover:bg-[#0B243B]"
                        }`}
                      >
                        <span className="flex items-center gap-2.5">
                          {item.kind === "region" ? (
                            <MapPin className="h-3.5 w-3.5 text-[#7BD389]" aria-hidden="true" />
                          ) : (
                            <ArrowRight className="h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
                          )}
                          <span className="font-medium">{item.title}</span>
                        </span>
                        <span className="font-mono-tech text-[10px] text-[#9BB4C7]">{item.subtitle}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="flex items-center justify-between border-t border-[#8FD6E8]/15 px-4 py-2 font-mono-tech text-[10px] text-[#9BB4C7]">
              <span>{t("palette.hintArrows")}</span>
              <span>ESC</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
