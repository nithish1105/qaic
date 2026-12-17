# Q-WATER AP — System Architecture

## High-Level Topology

```mermaid
flowchart LR
    U1["Public & Officials Browser"] --> Proxy["Caddy TLS / Reverse Proxy"]
    U2["Farmer PWA 360px Mobile"] --> Proxy
    IoT["IoT Gateways / Sensors"] -->|MQTTS or HTTP| Mosq["Mosquitto MQTT Broker"]

    Proxy --> Web["Next.js 16 Web Portal (Port 3005)"]
    Proxy --> API["FastAPI REST + SSE API (Port 8000)"]
    Mosq --> Ingest["IoT Ingestion Worker"]

    Web -->|Cookies + CSRF| API
    API --> PG[("PostgreSQL 16 + PostGIS + TimescaleDB")]
    API --> Redis[("Redis 7 Queue & Cache")]
    API --> Uploads[("Sanitized File Storage")]
    API -.->|Optional HTTPS| Groq["Groq LLM / Whisper STT"]

    Redis --> Worker["Arq Async Worker (MILP / QAOA / Demand / Retention)"]
    Worker --> PG
    Ingest --> PG
    Ingest --> Redis

    Prom["Prometheus"] -->|/metrics| API
    Graf["Grafana Dashboards"] --> Prom
```

## Layer Breakdown

1. **Presentation Layer (`/frontend`, Next.js 16 + React 19 + Tailwind CSS + MapLibre + Three.js + Recharts + D3)**:
   - Public routes (`/`, `/map`, `/login`, `/offline`) plus authenticated role-isolated shells (`/admin/*`, `/farmer/*`, `/profile`).
   - Route boundary enforcement & security headers (`CSP`, `Permissions-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `HSTS`) in [`frontend/src/proxy.ts`](../frontend/src/proxy.ts).
2. **API & Policy Layer (`/server/app`, FastAPI + Pydantic v2)**:
   - Enforces Argon2id + mandatory TOTP 2FA (officials) or OTP (farmers), HttpOnly JWT rotation + double-submit CSRF, district/village scopes, IDOR ownership, and append-only SHA-256 `audit_logs`.
   - Houses core engines: `network`, `demand` (FAO-56 Penman-Monteith), `optimizer` (HiGHS MILP + simulated QUBO/QAOA), `transfer` (Godavari–Krishna scenarios), `groundwater` / `iot`, `ocr`, `assistant`, and `reports`.
3. **Async Worker & Ingestion (`/server/app/worker.py`, `/server/app/iot/mqtt_worker.py`)**:
   - Arq background workers keep heavy MILP solves, QAOA simulations, demand recalculations, transfer matrix sweeps, and scheduled data retention non-blocking (`HTTP 202`).
4. **Data & Observability Tier**:
   - PostgreSQL 16 with PostGIS spatial geometry + TimescaleDB time-series tables (SQLite fallback cleanly supported for zero-Docker local development/testing).
   - Redis 7 for job queueing, sliding-window rate limits, and JSON read-through cache with prefix invalidation (`read_cache.py`).
   - Prometheus `/metrics`, `/health/live`, `/health/ready`, Grafana provisioning under [`ops/monitoring/`](../ops/monitoring/).
