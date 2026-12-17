# Q-WATER AP — Operations Runbook

## 1. Recovery Objectives (Recommended Targets)
- **RPO (Recovery Point Objective):** **15 minutes** (enabled in production via continuous PostgreSQL WAL archiving + 15-minute incremental snapshot interval).
- **RTO (Recovery Time Objective):** **30 minutes** (restore verified backup, run `alembic upgrade head`, verify `GET /health/ready` and `verify-audit-chain`).

## 2. Starting & Stopping Services
- **Local Development Stack (`docker-compose.yml`):**
  ```bash
  docker compose up -d
  docker compose down
  ```
- **Production Single-Server Stack (`docker-compose.prod.yml`):**
  ```bash
  docker compose -f docker-compose.prod.yml up -d
  docker compose -f docker-compose.prod.yml ps
  docker compose -f docker-compose.prod.yml logs -f api worker iot-ingestion
  docker compose -f docker-compose.prod.yml down
  ```
- **Graceful Shutdown:** Uvicorn and Arq handle `SIGTERM` cleanly, finishing in-flight transactions before exit. Never `SIGKILL` Postgres or Redis during active writes.

## 3. Backup & Restore Verification Drill
Run automated backup + scratch restore verification:
- **Local SQLite:**
  ```bash
  server/.venv/bin/python scripts/backup_and_verify.py --sqlite-path server/qwater_dev.db
  ```
- **PostgreSQL (`pg_dump` / `pg_restore` installed):**
  ```bash
  server/.venv/bin/python scripts/backup_and_verify.py --pg-url "$DATABASE_URL_SYNC"
  ```
Verify every backup emits `integrity_check: ok` and a matching `.sha256` checksum file.

## 4. Secret & Credential Rotation
1. **`SECRET_KEY` (JWT signing):** Rotating invalidates active access tokens cleanly; warn users or rotate during low-traffic maintenance windows (02:00 IST) so browsers refresh or re-authenticate.
2. **`ENCRYPTION_KEY` / `MOBILE_HMAC_KEY`:** Requires a dual-key re-encryption maintenance script before retiring the previous key (cannot blindly overwrite without re-encrypting stored `mobile_encrypted`, `mobile_hash`, and `totp_secret_encrypted` rows).
3. **Database / Redis / Groq / SMS Webhook Tokens:** Update secrets in vault/`.env`, recreate affected containers (`docker compose -f docker-compose.prod.yml up -d api worker iot-ingestion`), and verify `/health/ready`.

## 5. User Management, Data Loading & Model Operations
- **Add Official User / Reset 2FA:** Navigate to **Admin Portal → Users & Settings** (`super_admin` only), invite official account with ≥12-character password + district scope, scan generated TOTP QR/secret.
- **Load Administrative Boundaries:** `python -m app.cli load-boundaries` (from `server/`).
- **Import Crop Areas / Network Graph / CSVs:** Use **Admin Portal → Data Health & Imports** Guided CSV Import Wizard (dry-run validates rows cleanly before commit and supports rollback).
- **Retrain & Activate ML Models:** Run `make train` (or `make train-fast` in CI) → inspect `/reports/training_summary.md` → activate explicitly in **Admin Portal → Demand & Stress → Model Registry** (`analyst` or `water_admin`). Models never auto-activate.

## 6. Incident Playbooks
### A. Failed Optimizer or Demand Job
1. Open **Admin Portal → Users & Settings → Failed Jobs & DLQ** (`GET /api/v1/admin/jobs/failed`).
2. Inspect `error_message` and `worker` logs (`request_id` correlation).
3. Verify network graph passes `/api/v1/network/validate` and seasonal demand exists (`GET /api/v1/optimizer/precheck`). Re-queue with adjusted weights/horizon.

### B. Silent IoT Sensor Network
1. Check **Admin Portal → Groundwater & Sensors → Live Health**.
2. Inspect `GET /metrics` (`qwater_iot_device_online_ratio`, `qwater_iot_ingestion_lag_seconds`).
3. Verify Mosquitto broker logs and `iot-ingestion` container health; check `/api/v1/iot/dead-letters` for schema/timestamp drift. Mark damaged field units `maintenance` or `faulty` cleanly without deleting raw historical readings.

### C. Suspected Security Incident
1. **Immediate Audit Verification:** Run `python -m app.cli verify-audit-chain` (`GET /api/v1/audit/verify-chain`). Confirm `intact=true`.
2. **Revoke Compromised Identities:**
   - Official/Farmer user: **Admin Portal → Users & Settings → Force Sign-Out & Disable**.
   - IoT field gateway/device: `PATCH /api/v1/iot/devices/{id}/status` → `revoked` (blocks ingestion immediately with HTTP 403).
3. Preserve append-only audit logs and export compliance ledger (`GET /api/v1/audit/export?format=json`).
4. Run `python -m app.cli run-retention` if temporary data purge is needed cleanly.
