"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { MapWorkspaceShell } from "@/components/map/MapWorkspaceShell";
import { ApiError, apiClient, type AuthUserSummary } from "@/lib/api";
import type { MapMode, RegionLevel } from "@/lib/geo/types";

interface ScopedMapPortalProps {
  mode: Extract<MapMode, "admin" | "farmer">;
}

export function ScopedMapPortal({ mode }: ScopedMapPortalProps) {
  const router = useRouter();
  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [checked, setChecked] = React.useState(false);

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
      enabledLayers={["boundaries", "rivers", "reservoirs", "waterStress"]}
    />
  );
}
