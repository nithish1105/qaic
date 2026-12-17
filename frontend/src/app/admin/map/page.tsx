import type { Metadata } from "next";
import { ScopedMapPortal } from "@/components/portal/ScopedMapPortal";

export const metadata: Metadata = {
  title: "Q-WATER AP — Administrator Spatial Workspace",
};

export default function AdminMapPage() {
  return <ScopedMapPortal mode="admin" />;
}
