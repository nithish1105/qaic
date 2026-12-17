# Q-WATER AP — Deployment Guide (Prepared, Not Executed)

> **Important Scope Notice:** This guide documents deployment paths for a future operator. No cloud infrastructure, DNS records, containers, or hosted deployments have been created or executed by the development workspace.

---

## Prerequisites Across All Topologies

1. **PostgreSQL 16+ with PostGIS 3.4+ & TimescaleDB 2.x**:
   - Check extensions before migrating:
     ```sql
     CREATE EXTENSION IF NOT EXISTS postgis;
     CREATE EXTENSION IF NOT EXISTS timescaledb;
     SELECT postgis_full_version(), extversion FROM pg_extension WHERE extname = 'timescaledb';
     ```
2. **Redis 7.x**: Required (`ALLOW_FAKE_REDIS=false` outside local dev/test) for Arq job queues, OTP/assistant rate limits, and read-through response caching.
3. **Environment Secrets**: Generate distinct ≥32-byte cryptographic keys for `SECRET_KEY`, `ENCRYPTION_KEY`, and `MOBILE_HMAC_KEY` (`openssl rand -base64 48`). See [`docs/env-guide.md`](./env-guide.md).
4. **TLS Certificates & Domain**: Ensure DNS points to the ingress load balancer or Caddy node and TLS 1.2+/HSTS is enforced.

---

## Option A: Single-VM / On-Premises Government Data Center (`docker-compose.prod.yml`)

Recommended for state irrigation NIC/SDC single-server pilot or air-gapped intranet deployments.

1. Copy `.env.example` → `.env` and populate production secrets (`APP_ENV=production`, `APP_DOMAIN=qwater.ap.gov.in`, strong DB/Redis/secret keys, `COOKIE_SECURE=true`).
2. Validate compose & manifests offline before startup:
   ```bash
   python scripts/validate_manifests.py
   ```
3. Build containers locally without pushing to public registries:
   ```bash
   docker compose -f docker-compose.prod.yml build
   ```
4. Initialize database schema & administrative boundaries (do **NOT** run `seed-demo` in production):
   ```bash
   docker compose -f docker-compose.prod.yml run --rm api alembic upgrade head
   docker compose -f docker-compose.prod.yml run --rm api python -m app.cli load-boundaries
   ```
5. Start full stack (`caddy`, `web`, `api`, `worker`, `iot-ingestion`, `postgres`, `redis`, `mosquitto`, `prometheus`, `grafana`):
   ```bash
   docker compose -f docker-compose.prod.yml up -d
   ```
6. Verify health endpoints:
   - `curl -fsS https://$APP_DOMAIN/api/v1/health/ready`
   - Grafana ops UI runs on internal port `3001` (bind to VPN/SSH tunnel only in production).

**Cost Drivers (Option A):** Fixed VM compute (minimum 4 vCPU / 8–16 GB RAM recommended for HiGHS MILP + PostGIS), block storage for PostgreSQL + automated snapshots, and outbound SMS DLT credits.

---

## Option B: Managed Database + Container Orchestration (Kubernetes / Helm)

Chart path: [`deploy/helm/qwater-ap/`](../deploy/helm/qwater-ap/) and raw manifests [`deploy/k8s/qwater-ap.yaml`](../deploy/k8s/qwater-ap.yaml).

1. **Managed PostgreSQL Check**: Confirm your managed PostgreSQL tier (AWS RDS, GCP Cloud SQL, Azure Flexible Server) supports **both PostGIS and TimescaleDB**. *Note: Standard AWS RDS PostgreSQL includes PostGIS but does not include TimescaleDB; Timescale Cloud, self-managed PG+Timescale on VMs, or Azure extensions may be required if hypertable compression policies are enabled.* If TimescaleDB extension is unavailable, standard PostgreSQL partitions/B-tree indexes still operate cleanly via Alembic.
2. **Managed Redis**: Enable TLS (`rediss://`) and AOF persistence.
3. **Object Storage**: Switch `STORAGE_BACKEND=s3` and configure private bucket encryption (`S3_BUCKET`, `S3_REGION`) rather than ephemeral container local disk.
4. **Provision Secrets & Apply Manifests**:
   ```bash
   kubectl create secret generic qwater-secrets --from-env-file=.env -n qwater-ap
   helm upgrade --install qwater-ap deploy/helm/qwater-ap -n qwater-ap --create-namespace
   ```

**Cost Drivers (Option B):** Managed HA database + IOPS, managed Redis node, Kubernetes worker nodes (`api`, `worker`, `web`), ingress NAT traffic, and S3/EBS snapshots.

---

## Option C: Vercel Frontend + Independently Hosted FastAPI Backend

1. **Host FastAPI API + Arq Worker + PostGIS + Redis** on an independent container host or VM (Option A/B backend components) behind HTTPS (e.g., `https://api.qwater.example.org`). Notice long-running MILP/QAOA/report PDF tasks and persistent MQTT consumers cannot run reliably in short serverless functions.
2. **Configure Next.js Frontend on Vercel** (`frontend/` root directory):
   - Set `NEXT_PUBLIC_API_URL=https://api.qwater.example.org/api/v1` and `NEXT_PUBLIC_API_BASE_URL=https://api.qwater.example.org`.
   - Set `NEXT_PUBLIC_SITE_URL=https://qwater.example.org`.
   - Add Vercel domain to backend `CORS_ORIGINS` (`https://qwater.example.org`) and configure cross-origin `COOKIE_SAMESITE=none` + `COOKIE_SECURE=true` if API and frontend sit on different registrable domains (prefer custom subdomain `api.` under the same apex domain so `COOKIE_SAMESITE=lax` remains valid).

**Cost Drivers (Option C):** Vercel Pro/Team bandwidth + Edge middleware invocations, plus dedicated backend DB/Redis/worker hosting.
