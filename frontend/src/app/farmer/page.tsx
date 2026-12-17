import type { Metadata } from "next";
import { FarmerPortalView } from "@/components/portal/FarmerPortalView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Farmer Village Portal",
};

export default function FarmerPortalPage() {
  return <FarmerPortalView />;
}
