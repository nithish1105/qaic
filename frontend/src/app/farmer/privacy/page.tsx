import type { Metadata } from "next";
import { FarmerPrivacyView } from "@/components/portal/FarmerPrivacyView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Language & Privacy",
};

export default function FarmerPrivacyPage() {
  return <FarmerPrivacyView />;
}
