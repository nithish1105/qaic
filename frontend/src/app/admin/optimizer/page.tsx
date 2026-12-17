import type { Metadata } from "next";
import { AdminOptimizerWorkspace } from "@/components/optimizer/AdminOptimizerWorkspace";

export const metadata: Metadata = {
  title: "Q-WATER AP — Water Allocation Optimizer & Quantum Lab",
};

export default function AdminOptimizerPage() {
  return <AdminOptimizerWorkspace />;
}
