import type { Metadata } from "next";
import { ReportsBuilderView } from "@/components/admin/ReportsBuilderView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Official Reports & Scheduled Dispatches",
};

export default function AdminReportsPage() {
  return <ReportsBuilderView />;
}
