import * as React from "react";
import type { Metadata } from "next";
import { AdminPortalProviders } from "@/components/admin/AdminPortalContext";
import { AdminShell } from "@/components/admin/AdminShell";

export const metadata: Metadata = {
  title: {
    default: "Q-WATER AP — Administrator Portal",
    template: "%s | Q-WATER AP",
  },
  description:
    "Role-scoped water governance workspace for Andhra Pradesh reservoirs, canals, demand, optimizer runs, transfers, and audits.",
  robots: { index: false, follow: false },
};

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <AdminPortalProviders>
      <AdminShell>{children}</AdminShell>
    </AdminPortalProviders>
  );
}
