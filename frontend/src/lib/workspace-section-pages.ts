import type { Metadata } from "next";

export const WORKSPACE_SECTION_META = {
  dashboard: {
    title: "Water overview",
    description: "Review water availability, village demand, allocation stress, and connected source routes.",
  },
  network: {
    title: "Water network",
    description: "Explore connected reservoirs, canals, villages, route capacity, and water demand.",
  },
  optimization: {
    title: "Optimization centre",
    description: "Run and compare source-constrained classical and QAOA water allocation scenarios.",
  },
  crops: {
    title: "Crop water demand",
    description: "Estimate crop evapotranspiration and irrigation demand from crop stage, weather, area, and efficiency.",
  },
  requests: {
    title: "Reallocation requests",
    description: "Submit or review traceable farmer water reallocation requests and supporting evidence.",
  },
  notifications: {
    title: "Notifications",
    description: "Review account updates about water requests and administrative decisions.",
  },
  interbasin: {
    title: "Basin transfer review",
    description: "Evaluate Godavari to Krishna transfer scenarios against protected demand and network limits.",
  },
  monitoring: {
    title: "Groundwater monitoring",
    description: "Review groundwater and sensor observations with their source and reporting status.",
  },
  reports: {
    title: "Water reports",
    description: "Download role-scoped water allocation, demand, stress, monitoring, and optimization reports.",
  },
  assistant: {
    title: "Water assistant",
    description: "Ask questions about authorized water availability, crop demand, and request status.",
  },
  users: {
    title: "Users and audit history",
    description: "Review account roles and administrative actions recorded in the audit history.",
  },
} satisfies Record<string, Metadata>;
