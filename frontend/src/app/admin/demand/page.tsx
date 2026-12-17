import type { Metadata } from "next";
import { AdminDemandWorkspace } from "@/components/demand/AdminDemandWorkspace";

export const metadata: Metadata = {
  title: "Q-WATER AP — Crop-Water Demand & Stress Intelligence",
};

export default function AdminDemandPage() {
  return <AdminDemandWorkspace />;
}
