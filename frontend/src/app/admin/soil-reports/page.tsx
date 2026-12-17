import type { Metadata } from "next";
import { SoilReportsQueueView } from "@/components/admin/SoilReportsQueueView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Soil Reports Verification Queue",
};

export default function AdminSoilReportsPage() {
  return <SoilReportsQueueView />;
}
