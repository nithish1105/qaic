import type { Metadata } from "next";
import { DataImportsView } from "@/components/admin/DataImportsView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Data Health & Import Wizard",
};

export default function AdminImportsPage() {
  return <DataImportsView />;
}
