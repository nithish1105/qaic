import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Q-WATER AP — Farmer Portal",
    short_name: "Q-WATER AP",
    description: "Andhra Pradesh Village Irrigation Schedule, Water Requests & Soil Health Card Portal",
    start_url: "/farmer",
    scope: "/",
    display: "standalone",
    background_color: "#04121F",
    theme_color: "#04121F",
    orientation: "portrait",
    icons: [
      {
        src: "/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "any",
      },
    ],
  };
}
