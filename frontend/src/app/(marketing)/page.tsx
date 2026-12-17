import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { LandingExperience } from "@/components/landing/landing-experience";

const APP_ORIGIN = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3005";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hero");
  return {
    metadataBase: new URL(APP_ORIGIN),
    title: "Q-WATER AP — Equitable Water Governance for Andhra Pradesh",
    description: t("subline"),
    openGraph: {
      title: "Q-WATER AP — Equitable Water Governance for Andhra Pradesh",
      description: t("subline"),
      type: "website",
    },
    twitter: {
      card: "summary_large_image",
      title: "Q-WATER AP — Equitable Water Governance for Andhra Pradesh",
      description: t("subline"),
    },
  };
}

export default function MarketingHomePage() {
  return <LandingExperience />;
}
