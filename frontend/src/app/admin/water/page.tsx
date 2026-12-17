import type { Metadata } from "next";
import { WaterAvailabilityView } from "@/components/admin/WaterAvailabilityView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Water Availability & Reservoir Telemetry",
};

export default function AdminWaterPage() {
  return <WaterAvailabilityView />;
}
