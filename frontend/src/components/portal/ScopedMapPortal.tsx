"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { MapWorkspaceShell } from "@/components/map/MapWorkspaceShell";
import { ApiError, apiClient, type AuthUserSummary } from "@/lib/api";
import { loadHierarchy } from "@/lib/geo/hierarchy";
import type { MapMode, RegionLevel } from "@/lib/geo/types";

interface ScopedMapPortalProps {
  mode: Extract<MapMode, "admin" | "farmer">;
}

export function ScopedMapPortal({ mode }: ScopedMapPortalProps) {
  const router = useRouter();
  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [checked, setChecked] = React.useState(false);
  const [demandGeoJson, setDemandGeoJson] = React.useState<GeoJSON.FeatureCollection | null>(null);

  React.useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await apiClient.getMe();
        if (!active) return;
        if (mode === "farmer" && me.role !== "farmer") {
          router.replace("/admin/map");
          return;
        }
        if (mode === "admin" && me.role === "farmer") {
          router.replace("/farmer/map");
          return;
        }
        setUser(me);
        setChecked(true);

        if (mode === "admin") {
          const scopeLgd = me.district_scopes?.[0] ?? 28;
          apiClient
            .getRegionDemandSummary(scopeLgd, {
              season: "kharif",
              scenario: "normal",
              year: 2025,
            })
            .then((sum) => {
              if (active && sum?.choropleth_geojson) {
                setDemandGeoJson(sum.choropleth_geojson as unknown as GeoJSON.FeatureCollection);
              }
            })
            .catch(() => undefined);
        } else if (mode === "farmer" && me.village_lgd_code) {
          Promise.all([
            apiClient.getVillageDemand(me.village_lgd_code, {
              season: "kharif",
              scenario: "normal",
              year: 2025,
            }),
            loadHierarchy(),
          ])
            .then(([dem, h]) => {
              if (!active) return;
              const vNode = h.villageByLgd.get(me.village_lgd_code!);
              if (!vNode) return;
              const weeklyNeed = dem.simplified_farmer?.weekly_need_m3 ?? dem.total_demand_m3;
              setDemandGeoJson({
                type: "FeatureCollection",
                features: [
                  {
                    type: "Feature",
                    geometry: { type: "Point", coordinates: vNode.centroid },
                    properties: {
                      entityType: "demand_point",
                      villageLgdCode: vNode.lgdCode,
                      name: vNode.name.en,
                      totalDemandM3: weeklyNeed,
                      demandPerHaM3: weeklyNeed,
                      stressScore: vNode.demoStressIndex,
                      isDemo: dem.is_demo,
                    },
                  },
                ],
              });
            })
            .catch(() => undefined);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          router.replace(`/login?next=${mode === "farmer" ? "/farmer/map" : "/admin/map"}`);
        } else {
          setChecked(true);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [mode, router]);

  if (!checked) {
    return <div className="h-[100dvh] w-full bg-[#04121F]" />;
  }

  let initialRegion: { level: RegionLevel; lgdCode: number } | undefined;
  if (mode === "farmer" && user?.village_lgd_code) {
    initialRegion = { level: "village", lgdCode: user.village_lgd_code };
  } else if (mode === "admin" && user?.district_scopes?.length === 1) {
    initialRegion = { level: "district", lgdCode: user.district_scopes[0] };
  }

  return (
    <MapWorkspaceShell
      mode={mode}
      initialRegion={initialRegion}
      enabledLayers={["boundaries", "rivers", "reservoirs", "cropDemand", "waterStress"]}
      choroplethGeoJson={demandGeoJson}
      choroplethMode="demand_per_ha"
    />
  );
}
