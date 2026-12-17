import type { Metadata } from "next";
import { FarmerNotificationsView } from "@/components/portal/FarmerNotificationsView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Messages & Alerts",
};

export default function FarmerNotificationsPage() {
  return <FarmerNotificationsView />;
}
