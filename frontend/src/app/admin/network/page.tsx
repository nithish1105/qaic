import type { Metadata } from "next";
import { AdminNetworkWorkspace } from "@/components/network/AdminNetworkWorkspace";

export const metadata: Metadata = {
  title: "Q-WATER AP — Physical Water Network Graph",
};

export default function AdminNetworkPage() {
  return <AdminNetworkWorkspace />;
}
