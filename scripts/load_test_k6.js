import http from "k6/http";
import { check, sleep } from "k6";

// K6 Load Test Script for Q-WATER AP
// Usage (in CI / container host with k6 installed):
//   K6_BASE_URL=http://localhost:8000 k6 run scripts/load_test_k6.js

const BASE = __ENV.K6_BASE_URL || "http://localhost:8000";

export const options = {
  scenarios: {
    read_heavy_users: {
      executor: "constant-vus",
      vus: 500,
      duration: "30s",
      exec: "readWorkload",
    },
    iot_burst: {
      executor: "constant-arrival-rate",
      rate: 50,
      timeUnit: "1s",
      duration: "20s",
      preAllocatedVUs: 50,
      exec: "iotWorkload",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.02"],
    http_req_duration: ["p(95)<500"],
  },
};

export function readWorkload() {
  const r1 = http.get(`${BASE}/api/v1/health`);
  check(r1, { "health 200": (r) => r.status === 200 });

  const r2 = http.get(`${BASE}/api/v1/regions/public/villages?limit=50`);
  check(r2, { "villages 200": (r) => r.status === 200 });

  const r3 = http.get(`${BASE}/api/v1/version`);
  check(r3, { "version 200": (r) => r.status === 200 });
  sleep(0.1);
}

export function iotWorkload() {
  const now = new Date().toISOString();
  const payload = JSON.stringify({
    frames: Array.from({ length: 10 }, (_, idx) => ({
      device_code: `SIM-K6-${idx}`,
      device_type: "piezometer_dwlr",
      observed_at: now,
      idempotency_key: `k6-${__VU}-${__ITER}-${idx}`,
      measurements: [{ metric_type: "depth_to_water_m", value: 9.2 + idx * 0.1, unit: "m" }],
    })),
  });
  const res = http.post(`${BASE}/api/v1/iot/ingest`, payload, {
    headers: { "Content-Type": "application/json" },
  });
  check(res, { "iot handled cleanly": (r) => r.status === 200 || r.status === 401 });
}
