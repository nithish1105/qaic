import type { Metadata } from "next";
import { AuditLogsView } from "@/components/admin/AuditLogsView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Append-Only Audit Logs",
};

export default function AdminAuditPage() {
  return <AuditLogsView />;
}
