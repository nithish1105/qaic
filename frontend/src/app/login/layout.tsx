import * as React from "react";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Q-WATER AP — Portal Sign In",
  description: "Sign in to Q-WATER AP Administrator Governance Portal or Farmer Mobile Passbook.",
  robots: { index: false, follow: false },
};

export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return children;
}
