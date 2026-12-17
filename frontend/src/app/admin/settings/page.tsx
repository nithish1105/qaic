import type { Metadata } from "next";
import { UsersAndSettingsView } from "@/components/admin/UsersAndSettingsView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Users, Roles, Governance & Alert Settings",
};

export default function AdminSettingsPage() {
  return <UsersAndSettingsView />;
}
