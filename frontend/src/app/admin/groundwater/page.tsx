import type { Metadata } from "next";
import { AdminGroundwaterWorkspace } from "@/components/groundwater/AdminGroundwaterWorkspace";

export const metadata: Metadata = {
  title: "Q-WATER AP — Groundwater Analytics & IoT Sensor Network",
};

export default function AdminGroundwaterPage() {
  return <AdminGroundwaterWorkspace />;
}
