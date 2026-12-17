import * as React from "react";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: {
    default: "Q-WATER AP — Farmer Village Portal",
    template: "%s | Q-WATER AP",
  },
  description:
    "Mobile-first multilingual village water passbook, crop water requirements, request workflow, and soil health card tracker for Andhra Pradesh farmers.",
  robots: { index: false, follow: false },
};

export default function FarmerLayout({ children }: { children: React.ReactNode }) {
  return children;
}
