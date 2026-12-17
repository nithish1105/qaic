export interface BasinMetric {
  id: string;
  value: number;
  decimals: number;
  suffix?: string;
}

export interface PipelineStageMeta {
  id: "data" | "demand" | "qubo" | "qaoa" | "allocation";
  code: string;
  metric: string;
}

export const LANDING_TELEMETRY = {
  isDemoData: true,
  coordinates: "16.5062° N · 80.6480° E",
  metrics: [
    { id: "basins", value: 2, decimals: 0 },
    { id: "nodes", value: 48, decimals: 0 },
    { id: "budget", value: 14.8, decimals: 1 },
    { id: "equity", value: 94.2, decimals: 1 },
  ] satisfies BasinMetric[],
  pipelineStages: [
    { id: "data", code: "01", metric: "14 telemetry feeds (demo)" },
    { id: "demand", code: "02", metric: "ETc = Kc × ET0 − Pe" },
    { id: "qubo", code: "03", metric: "H = E(x) + P·Σg(x)²" },
    { id: "qaoa", code: "04", metric: "p=3 · Statevector + MILP" },
    { id: "allocation", code: "05", metric: "Signed human release" },
  ] satisfies PipelineStageMeta[],
} as const;
