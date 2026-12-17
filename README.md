# Q-WATER AP

**Equitable, Audit-Ready Water Governance Decision Support for Andhra Pradesh** (`v0.4.0`)

Q-WATER AP combines physics-based crop demand modeling (**FAO-56 Penman-Monteith**), classical **HiGHS MILP** irrigation allocation optimization, an experimental **QUBO / QAOA quantum simulator research track**, **Godavari–Krishna inter-basin transfer scenario analysis**, **IoT & groundwater telemetry**, an OCR-assisted **360px Mobile Farmer PWA**, and a role-scoped **Administrator Governance Portal** — unified behind strict RBAC, human-only approvals, and cryptographic auditability.

> **Operational Notice:** Q-WATER AP provides **recommendations and decision support only**. Nothing in this system operates dam spillways, barrages, pumps, or canal gates automatically. All allocation plans remain under authorized human control.

---

## Architecture Overview

```mermaid
flowchart LR
    Citizen["Public & Farmer PWA (EN/TE/HI/TA)"] --> Proxy["Caddy / Next.js 16 Edge Proxy"]
    Official["Admin Portal (RBAC + TOTP 2FA)"] --> Proxy
    Sensors["IoT Gateways (MQTTS / HTTP)"] --> Broker["Mosquitto Broker"]

    Proxy --> Web["Next.js Web App (:3005)"]
    Proxy --> API["FastAPI REST + SSE (:8000)"]
    Broker --> Ingestion["IoT Ingestion Worker"]

    API --> DB[("PostgreSQL 16 + PostGIS + TimescaleDB")]
    API --> Cache[("Redis 7 Cache & Arq Queue")]
    Worker["Arq Worker (MILP / QAOA / FAO-56 / Retention)"] --> DB
    Ingestion --> DB
    Prom["Prometheus + Grafana"] --> API
```

---

## What Is Real vs. Demo / Simulated

| Component | Status Today | Details & Provenance Labeling |
|---|---|---|
| **Andhra Pradesh Spatial Hierarchy & Krishna Sample Polygons** | **Real Structure + Sample Boundaries** | Districts (`26`) & Mandals from LGD hierarchy; full village polygons bundled for Krishna (`510`), other districts use centroids/mandals (`approximate` badge). |
| **RBAC Auth, 2FA, CSRF, Audit Hash Chain & Upload Sanitization** | **Production Code Verified** | Argon2id, PyOTP TOTP, rotating HttpOnly JWTs, Pillow EXIF stripping, PDF script blocking, SSRF URL safety, immutable DB triggers & SHA-256 chain. |
| **FAO-56 Physics Demand & HiGHS MILP Optimizer** | **Deterministic Core on Demo Telemetry** | Real Penman-Monteith physics and HiGHS MILP constraints operating on seeded demo hydrology/reservoir/crop datasets (`is_demo=true`). |
| **ML Demand Refinement & OCR Evaluation** | **Surrogate / Demo-Validated Only** | Trained and benchmarked reproducibly in `/server/ml/` on available datasets/synthetic labels; manual admin activation required; falls back safely to FAO-56. |
| **Quantum QUBO/QAOA Track** | **Simulated Research Benchmark** | Reduced instances (`<=24` qubits) solved on Qiskit Aer/statevector simulator; honestly benchmarked against MILP; hardware stub disabled by default. |
| **SMS / WhatsApp / Email / Live Satellite Feeds** | **Pluggable Mock Defaults** | Console providers and offline fixtures enabled out of the box (`SMS_PROVIDER=console`, `ENABLE_LIVE_EXTERNAL_CONNECTORS=false`). |

---

## Quick Start (Local Development)

### Option 1: Docker Compose (PostgreSQL + PostGIS + TimescaleDB + Redis + Mosquitto)
```bash
cp .env.example .env
docker compose up -d
make verify
```

### Option 2: Direct Host Run (No Docker Required — Uses SQLite + FakeRedis)
```bash
# 1. Initialize database, boundaries, and development demo dataset
cd server
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli load-boundaries
.venv/bin/python -m app.cli seed-demo
.venv/bin/python -m app.cli seed-demo-network
.venv/bin/python -m app.cli seed-demo-demand
.venv/bin/python -m app.cli seed-demo-optimizer
.venv/bin/python -m app.cli seed-demo-walkthrough
.venv/bin/python -m app.cli seed-demo-transfer
.venv/bin/python -m app.cli seed-demo-iot

# 2. Start API (:8000) & Web (:3005)
make api   # Terminal 1
make web   # Terminal 2
```

### Seeded Demo Logins (`APP_ENV=development` Only)
- **Officials (`/login?tab=admin`):** One-click development quick-login buttons exist for `super_admin`, `water_admin`, `analyst`, and `auditor` (disabled outside `APP_ENV=development`; manual password + TOTP also supported via seeded secrets).
- **Farmer (`/login?tab=farmer`):** Enter mobile `+919876543210` (`Demo Krishna Farmer`, verified in Krishna district) and copy the OTP printed in the local dev OTP banner / console logs.

---

## Repository Structure

```text
├── frontend/                  # Next.js 16 App Router PWA & Admin Portal (EN/TE/HI/TA)
├── server/                    # FastAPI backend, SQLAlchemy/Alembic, HiGHS MILP, QAOA, FAO-56, ML
│   ├── app/                   # Core API modules (auth, demand, optimizer, transfer, iot, assistant)
│   ├── ml/                    # Real dataset audit, feature pipeline & evaluation harness
│   ├── migrations/            # Alembic revisions 001..009
│   └── tests/                 # Automated pytest suite
├── deploy/                    # Kubernetes manifests & Helm chart (validated offline)
├── ops/                       # Caddy reverse proxy & Prometheus/Grafana monitoring configs
├── scripts/                   # i18n check, query analyzer, load bench, perf profiler, backup/restore
├── docs/                      # Architecture, threat model, runbook, deployment & release checklists
├── reports/                   # Data audit, ML summary, performance & security review reports
├── docker-compose.yml         # Local development stack
├── docker-compose.prod.yml    # Single-server production Compose stack (with Caddy TLS & Grafana)
└── Makefile                   # Unified developer commands (`make verify`, `make train`, etc.)
```

---

## Key Documentation & Reports

- **Architecture & Data Flow:** [`docs/architecture.md`](./docs/architecture.md) · [`docs/data-flow.md`](./docs/data-flow.md)
- **Security & Threat Model:** [`docs/threat-model.md`](./docs/threat-model.md) · [`reports/security-review.md`](./reports/security-review.md)
- **Performance & Benchmarks:** [`reports/performance.md`](./reports/performance.md)
- **Models & Physics Methods:** [`docs/demand-method.md`](./docs/demand-method.md) · [`docs/optimization-model.md`](./docs/optimization-model.md) · [`docs/transfer-model.md`](./docs/transfer-model.md) · [`reports/training_summary.md`](./reports/training_summary.md)
- **Deployment, Operations & Handover:** [`docs/deployment-guide.md`](./docs/deployment-guide.md) · [`docs/env-guide.md`](./docs/env-guide.md) · [`docs/runbook.md`](./docs/runbook.md) · [`docs/release-checklist.md`](./docs/release-checklist.md) · [`docs/limitations.md`](./docs/limitations.md) · [`docs/demo-script.md`](./docs/demo-script.md) · [`docs/contributing.md`](./docs/contributing.md) · [`CHANGELOG.md`](./CHANGELOG.md)
# qaic
