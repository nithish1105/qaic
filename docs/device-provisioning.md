# Q-WATER AP — Device Provisioning, Authentication & Topic Security

---

## 1. Security Model Overview
No anonymous sensor publishing is allowed on production endpoints or MQTT brokers. Every device authenticates with either:
1. **X.509 Client Certificate (mTLS):** Recommended for solar RTUs and IoT gateways; SHA-256 certificate fingerprint verified and stored in `devices.cert_fingerprint_sha256`.
2. **Per-Device Bearer Credential:** Salted/SHA-256 token hash stored in `devices.auth_token_hash` for HTTP fallback or username/password MQTT TLS nodes (`X-Device-Token` header or `device_token` field).

---

## 2. Provisioning Workflow (One-Time Claim Code)
1. **Admin Registration (`POST /api/v1/iot/devices`, `water_admin` / `super_admin`):**
   - Registers `device_code`, `device_type_code`, installation site (`village_lgd_code` or `canal_id`), `elevation_masl`, `measuring_point_height_m`, and `allowed_topics`.
   - Generates a **single-use, time-bounded claim code** (shown once to the commissioning engineer; stored strictly as SHA-256 hash with `claim_expires_at`).
2. **Field Claiming (`POST /api/v1/iot/devices/{device_code}/claim`):**
   - Field gateway submits the one-time `claim_code` and optional X.509 CSR / certificate fingerprint.
   - Server verifies expiry and claim-code match (constant-time hash comparison), transitions status from `provisioned` -> `active`, invalidates the claim code immediately (zero reuse), and returns the scoped per-device bearer token once.
3. **Revocation (`PATCH /api/v1/iot/devices/{id}/status` -> `"revoked"`):**
   - Immediately rejects both HTTP `/iot/ingest` and MQTT topic publishes with `403 Forbidden` and appends an immutable entry in `audit_logs` + `device_maintenance_logs`.

---

## 3. Replay Protection, Rate Limits & Topic ACLs
- **Topic-Level Access Control:** Every payload carries `device_code` and optional `topic`. The backend verifies the submitted topic starts with `devices.allowed_topics_json` prefixes (default: `qwater/ap/{district_lgd}/devices/{device_code}/`). Cross-device or cross-district impersonation is rejected (`403 Forbidden`) and logged to `sensor_dead_letters`.
- **Rate Limiting:** Redis sliding counters cap individual devices (`max_requests=120 / 60s` standard, higher burst for provisioned `iot_gateway` batch relays).
- **Replay & Duplicate Defense:** Every telemetry frame carries `(idempotency_key, observed_at, sequence_no)`. Exact duplicates return idempotent `"duplicate_ignored"` status; out-of-order backfills with valid timestamps in the past are accepted cleanly while timestamps `> now + 10 minutes` are rejected.
- **Audit Trail:** Device registrations, claims, calibration curves, maintenance transitions, credential revocations, and manual QC review decisions (`accept` / `reject` / `annotate`) all write append-only records to `audit_logs`.
