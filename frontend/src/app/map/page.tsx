import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { MapWorkspaceShell } from "@/components/map/MapWorkspaceShell";

const APP_ORIGIN = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3005";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("map.meta");
  return {
    metadataBase: new URL(APP_ORIGIN),
    title: t("publicTitle"),
    description: t("publicDescription"),
    openGraph: {
      title: t("publicTitle"),
      description: t("publicDescription"),
      type: "website",
    },
  };
}

export default function PublicMapPage() {
  return <MapWorkspaceShell mode="public" />;
}
