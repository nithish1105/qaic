import type { Metadata } from "next";
import { AdminTransferWorkspace } from "@/components/transfers/AdminTransferWorkspace";

export const metadata: Metadata = {
  title: "Q-WATER AP — Godavari–Krishna Inter-Basin Transfer Scenarios",
};

export default function AdminTransfersPage() {
  return <AdminTransferWorkspace />;
}
