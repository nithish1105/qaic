import type { Metadata } from "next";
import { AllocationsConsoleView } from "@/components/admin/AllocationsConsoleView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Allocation Plans & Human Approvals",
};

export default function AdminAllocationsPage() {
  return <AllocationsConsoleView />;
}
