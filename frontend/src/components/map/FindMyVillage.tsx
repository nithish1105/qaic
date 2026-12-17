"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { LocateFixed, Navigation, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import type { IndexedHierarchy } from "@/lib/geo/hierarchy";
import { getRegionName } from "@/lib/geo/naming";
import { lookupPointInAndhraPradesh } from "@/lib/geo/point-in-polygon";
import type { AnyRegionNode, MapMode } from "@/lib/geo/types";
import { useMapStore } from "@/store/mapStore";

export interface FindMyVillageProps {
  hierarchy: IndexedHierarchy | null;
  mode: MapMode;
  onLocated?: (node: AnyRegionNode) => void;
}

export function FindMyVillage({ hierarchy, mode, onLocated }: FindMyVillageProps) {
  const t = useTranslations("map");
  const { language, selectRegion } = useMapStore();
  const [busy, setBusy] = React.useState(false);
  const [statusMessage, setStatusMessage] = React.useState<string | null>(null);
  const [showManualFallback, setShowManualFallback] = React.useState(false);

  const [manualDist, setManualDist] = React.useState<string>("");
  const [manualMandal, setManualMandal] = React.useState<string>("");
  const [manualVillage, setManualVillage] = React.useState<string>("");

  if (mode === "farmer") return null;

  const districts = hierarchy?.raw.state.districts || [];
  const selectedDistObj = districts.find((d) => String(d.lgdCode) === manualDist) || null;
  const mandals = selectedDistObj?.mandals || [];
  const selectedMandalObj = mandals.find((m) => String(m.lgdCode) === manualMandal) || null;
  const villages = selectedMandalObj?.villages || [];

  const handleLocate = () => {
    if (!hierarchy || busy) return;
    setStatusMessage(null);

    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setStatusMessage(t("findVillage.unsupported"));
      setShowManualFallback(true);
      return;
    }

    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const { longitude, latitude } = pos.coords;
          const result = await lookupPointInAndhraPradesh(longitude, latitude, hierarchy);
          if (!result.district) {
            setStatusMessage(t("findVillage.outsideAp"));
            setShowManualFallback(true);
            return;
          }

          if (result.village) {
            selectRegion({
              id: result.village.id,
              level: "village",
              districtLgd: result.district.lgdCode,
              mandalLgd: result.mandal?.lgdCode ?? result.village.parentLgd,
              villageLgd: result.village.lgdCode,
            });
            onLocated?.(result.village);
            setStatusMessage(
              `${getRegionName(result.village.name, language)}${
                result.approximate ? ` (${t("approximateShort")})` : ""
              }`
            );
          } else if (result.mandal) {
            selectRegion({
              id: result.mandal.id,
              level: "mandal",
              districtLgd: result.district.lgdCode,
              mandalLgd: result.mandal.lgdCode,
            });
            onLocated?.(result.mandal);
            setStatusMessage(
              `${getRegionName(result.mandal.name, language)} · ${t("findVillage.mandalOnly")}`
            );
          } else {
            selectRegion({
              id: result.district.id,
              level: "district",
              districtLgd: result.district.lgdCode,
            });
            onLocated?.(result.district);
          }
        } finally {
          setBusy(false);
        }
      },
      () => {
        setBusy(false);
        setStatusMessage(t("findVillage.permissionDenied"));
        setShowManualFallback(true);
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 }
    );
  };

  const applyManualSelection = () => {
    if (!hierarchy) return;
    if (manualVillage && selectedMandalObj && selectedDistObj) {
      const v = selectedMandalObj.villages.find((item) => String(item.lgdCode) === manualVillage);
      if (v) {
        selectRegion({
          id: v.id,
          level: "village",
          districtLgd: selectedDistObj.lgdCode,
          mandalLgd: selectedMandalObj.lgdCode,
          villageLgd: v.lgdCode,
        });
        onLocated?.(v);
        setShowManualFallback(false);
      }
      return;
    }
    if (selectedMandalObj && selectedDistObj) {
      selectRegion({
        id: selectedMandalObj.id,
        level: "mandal",
        districtLgd: selectedDistObj.lgdCode,
        mandalLgd: selectedMandalObj.lgdCode,
      });
      onLocated?.(selectedMandalObj);
      setShowManualFallback(false);
      return;
    }
    if (selectedDistObj) {
      selectRegion({
        id: selectedDistObj.id,
        level: "district",
        districtLgd: selectedDistObj.lgdCode,
      });
      onLocated?.(selectedDistObj);
      setShowManualFallback(false);
    }
  };

  return (
    <div className="relative">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="aqua"
          size="sm"
          magnetic={false}
          disabled={!hierarchy || busy}
          onClick={handleLocate}
        >
          <LocateFixed className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{busy ? t("findVillage.locating") : t("findVillage.button")}</span>
        </Button>

        <button
          type="button"
          onClick={() => setShowManualFallback((prev) => !prev)}
          className="rounded-md border border-[#8FD6E8]/20 bg-[#04121F]/80 px-2.5 py-2 text-[11px] text-[#9BB4C7] backdrop-blur-md transition-colors hover:border-[#2DE2E6]/50 hover:text-[#ECF6FA]"
        >
          {t("findVillage.manualButton")}
        </button>
      </div>

      {statusMessage ? (
        <div
          role="status"
          className="mt-2 max-w-xs rounded-md border border-[#FFB454]/35 bg-[#04121F]/92 px-3 py-1.5 text-[11px] text-[#FFB454] backdrop-blur-md"
        >
          {statusMessage}
        </div>
      ) : null}

      {showManualFallback ? (
        <GlassPanel
          tone="aqua"
          ticks
          className="absolute left-0 z-50 mt-2 w-72 bg-[#04121F]/96 p-4 backdrop-blur-xl sm:left-auto sm:right-0 sm:w-80"
        >
          <div className="flex items-center justify-between border-b border-[#8FD6E8]/14 pb-2.5">
            <span className="font-mono-tech text-[11px] uppercase tracking-[0.16em] text-[#2DE2E6]">
              {t("findVillage.manualTitle")}
            </span>
            <button
              type="button"
              aria-label={t("close")}
              onClick={() => setShowManualFallback(false)}
              className="rounded p-1 text-[#9BB4C7] hover:text-[#ECF6FA]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-3 space-y-2.5 text-xs">
            <label className="block">
              <span className="mb-1 block text-[11px] text-[#9BB4C7]">
                {t("levels.district")}
              </span>
              <select
                value={manualDist}
                onChange={(e) => {
                  setManualDist(e.target.value);
                  setManualMandal("");
                  setManualVillage("");
                }}
                className="w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1.5 text-xs text-[#ECF6FA]"
              >
                <option value="">{t("findVillage.selectDistrict")}</option>
                {districts.map((d) => (
                  <option key={d.lgdCode} value={d.lgdCode}>
                    {getRegionName(d.name, language)} (LGD {d.lgdCode})
                  </option>
                ))}
              </select>
            </label>

            {selectedDistObj ? (
              <label className="block">
                <span className="mb-1 block text-[11px] text-[#9BB4C7]">
                  {t("levels.mandal")}
                </span>
                <select
                  value={manualMandal}
                  onChange={(e) => {
                    setManualMandal(e.target.value);
                    setManualVillage("");
                  }}
                  className="w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1.5 text-xs text-[#ECF6FA]"
                >
                  <option value="">{t("findVillage.selectMandal")}</option>
                  {mandals.map((m) => (
                    <option key={m.lgdCode} value={m.lgdCode}>
                      {getRegionName(m.name, language)} (LGD {m.lgdCode})
                    </option>
                  ))}
                </select>
              </label>
            ) : null}

            {selectedMandalObj && villages.length > 0 ? (
              <label className="block">
                <span className="mb-1 block text-[11px] text-[#9BB4C7]">
                  {t("levels.village")}
                </span>
                <select
                  value={manualVillage}
                  onChange={(e) => setManualVillage(e.target.value)}
                  className="w-full rounded border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1.5 text-xs text-[#ECF6FA]"
                >
                  <option value="">{t("findVillage.selectVillage")}</option>
                  {villages.map((v) => (
                    <option key={v.lgdCode} value={v.lgdCode}>
                      {getRegionName(v.name, language)}
                      {v.approximate ? ` (${t("approximateShort")})` : ""}
                    </option>
                  ))}
                </select>
              </label>
            ) : selectedMandalObj ? (
              <p className="rounded border border-[#FFB454]/30 bg-[#FFB454]/10 p-2 text-[11px] text-[#FFB454]">
                {t("findVillage.noVillageSample")}
              </p>
            ) : null}

            <Button
              type="button"
              variant="amber"
              size="sm"
              magnetic={false}
              disabled={!selectedDistObj}
              onClick={applyManualSelection}
              className="mt-2 w-full"
            >
              <Navigation className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("findVillage.flyToRegion")}</span>
            </Button>
          </div>
        </GlassPanel>
      ) : null}
    </div>
  );
}
