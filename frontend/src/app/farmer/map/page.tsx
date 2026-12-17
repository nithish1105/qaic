import type { Metadata } from "next";
import { ScopedMapPortal } from "@/components/portal/ScopedMapPortal";

export const metadata: Metadata = {
  title: "Q-WATER AP — Farmer Village Map",
};

export default function FarmerMapPage() {
  return <ScopedMapPortal mode="farmer" />;
}
