import type { Metadata } from "next";
import { AdminOverviewView } from "@/components/admin/AdminOverviewView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Administrator Portal Overview",
};

export default function AdminPortalPage() {
  return <AdminOverviewView />;
}
