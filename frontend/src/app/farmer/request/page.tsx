import * as React from "react";
import type { Metadata } from "next";
import { FarmerGuidedRequestView } from "@/components/portal/FarmerGuidedRequestView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Ask for Extra Water",
};

export default function FarmerRequestPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[#04121F] p-6 text-sm text-[#9BB4C7]">Loading...</div>}>
      <FarmerGuidedRequestView />
    </React.Suspense>
  );
}
