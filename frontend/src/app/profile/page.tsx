import type { Metadata } from "next";
import { ProfileView } from "@/components/portal/ProfileView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Profile & Active Sessions",
};

export default function ProfilePage() {
  return <ProfileView />;
}
