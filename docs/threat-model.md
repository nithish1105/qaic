# Q-WATER AP — Threat Model (STRIDE)

**Version:** `0.4.0` · **Review Date:** `2026-12-17` · **Scope:** Web Portal (`/frontend`), FastAPI Backend & Workers (`/server`), IoT Telemetry Ingestion, Voice/Text Assistant, Optimization Queue

> **Governance Boundary:** Q-WATER AP is strictly a **decision-support and recommendation platform**. It has no physical telemetry actuators, SCADA write channels, dam spillway controls, or automated canal gate interfaces. All allocation plans require explicit, non-repudiable `water_admin` (and configurable two-person) sign-off.

---

## 1. Trust Boundaries & Data Flows

1. **TB-1 Public Internet ↔ Next.js App (`frontend/src/proxy.ts`)**: Serves landing experience, public GIS map, login, offline page, and role-gated shells (`/admin/*`, `/farmer/*`, `/profile`).
2. **TB-2 Browser ↔ FastAPI API (`server/app/main.py`, `/api/v1/*`)**: HttpOnly JWT access & rotating refresh cookies + double-submit `X-CSRF-Token` on state-changing routes.
3. **TB-3 Field IoT Gateways & Sensors ↔ MQTT Broker / `/api/v1/iot/ingest`**: Per-device bearer tokens / X.509 fingerprint headers + MQTT topic ACLs (`qwater/ap/{district}/devices/{code}/*`).
4. **TB-4 Internal Workers & Storage ↔ PostgreSQL/PostGIS + TimescaleDB, Redis, Disk/S3 Uploads**: Encrypted farmer PII (`Fernet` AES-128-CBC+HMAC-SHA256) and SHA-256 hash-chained `audit_logs`.
5. **TB-5 External Connectors / LLMs (Optional)**: Outbound webhooks (`SMS`, `WhatsApp`, `Push`, `Email`, `Cloud OCR`), NASA POWER / ERA5 / STAC connectors, and Groq LLM inference — disabled or mocked locally by default, URL-checked against SSRF when enabled.

---

## 2. STRIDE Analysis per Asset Domain

| Asset / Component | **S**poofing | **T**ampering | **R**epudiation | **I**nformation Disclosure | **D**enial of Service | **E**levation of Privilege | Primary Mitigations Implemented |
|---|---|---|---|---|---|---|---|
| **Farmer Accounts & Personal Data (Mobile, Parcel, Soil Cards)** | Forged OTP or brute-force verification against `/auth/farmer/otp/verify` | Changing village linkage or editing another farmer's request (`IDOR`) | Farmer denying submission or withdrawal | Exposing plaintext phone numbers in logs or cross-farmer queries | OTP SMS flooding | Farmer invoking admin review/approval routes | Argon2id / HMAC blind index (`mobile_hash`), `Fernet` encrypted PII, 5-attempt OTP limit (`otp_max_verify_attempts`), Redis rate limits, strict `farmer_user_id == principal.user_id` IDOR guards, route RBAC checks. |
| **Admin Accounts, Roles & 2FA** | Password stuffing without MFA | Cookie theft via XSS or CSRF | Denying approval or 2FA reset | Leaking TOTP seed or session tokens in logs | Credential lockout DoS | Analyst approving own plan or scoped `water_admin` touching another district | Mandatory TOTP 2FA (`pyotp`) for all non-farmer roles, exponential account lockout, `HttpOnly` + `SameSite` cookies, double-submit CSRF, strict CSP headers, secret redaction in `JSONFormatter`, `assert_district_in_scope`. |
| **Allocation Approvals & Audit Ledger** | Impersonating approver session | `UPDATE`/`DELETE` on `audit_logs` or `allocation_approvals` | Claiming plan was altered after sign-off | Audit diffs containing secrets | Flooding audit table | Self-approving two-person threshold runs | Append-only DB triggers (`trg_*_no_update`/`delete`), SHA-256 hash chaining (`verify_audit_chain` + CLI `verify-audit-chain`), optional two-person distinct `water_admin` enforcement, secret redaction (`SENSITIVE_KEYS`). |
| **IoT Devices & Telemetry Gateways** | Rogue sensor impersonating piezometer | Injecting forged canal flows or replaying old readings | Device claiming it did not publish reading | Exposing `device_token` after provisioning | High-rate telemetry burst flooding ingestion | Gateway publishing to another device's topic | Single-use `claim_code` -> hashed `device_token` (`sha256`), X.509 cert fingerprint check, immediate `revoked` check (HTTP 403), `topic_is_authorized` ACLs, `idempotency_key` + timestamp duplicate suppression, Redis device rate limit (`240`/`1200` rpm). |
| **Uploaded Files (Photos & Soil PDFs)** | Spoofed `.png`/`.pdf` extension over executable | Polyglot image/EXIF payload or PDF `/JavaScript` `/OpenAction` | Upload tampering dispute | EXIF GPS/device camera leakage in downloads | Multi-hundred-MB file exhaustion | Serving active HTML/JS from web root | Magic-byte inspection + `ALLOWED_CONTENT_TYPES`, 10 MB limit, Pillow image verify + `exif_transpose` lossless re-encoding (strips EXIF), PDF active-token blocking (`/JavaScript`, `/OpenAction`, `/EmbeddedFile`), UUID storage outside web root, VirusScanner hook. |
| **Multilingual Voice & Text Assistant** | Cross-village identity probing via prompt injection | Manipulating LLM output with fabricated allocations ("999999 m3") | Disputed policy claim | System prompt / tool schema or cross-farmer PII leak | Rapid voice/chat spamming saturating Groq quota | Convincing assistant to write DB/approve plans | Read-only tool catalog (zero mutation tools), backend `Principal` RBAC scoping inside every tool call, `verify_numeric_grounding` check blocking ungrounded numbers, injection/refusal pattern handler, per-user rate limit (`30`/min chat, `15`/min voice), no audio persistence by default. |
| **Optimizer & Transfer Worker Queue** | Unauthorized client queuing compute-heavy QAOA | Changing seed/snapshot post-completion | Disputing inputs used for published plan | Reading confidential benchmark configs across roles | Queue exhaustion via huge >24-qubit QUBO requests | Analyst triggering real quantum hardware stub | `max_qaoa_qubits` (24) guard before queueing, `enable_quantum_hardware_provider=false` default, `input_snapshot_hash` + reproducible seed stored on `AllocationRun`, async `arq` queue separation + cancellation endpoint, non-blocking HTTP 202 acceptance. |

---

## 3. Outbound Webhook & Connector SSRF Controls

All configurable external URLs (`sms_webhook_url`, `whatsapp_webhook_url`, `push_webhook_url`, `email_webhook_url`, `ocr_cloud_url`) pass through `server/app/core/url_safety.py:validate_safe_external_url`, blocking:
- Non-HTTP(S) schemes (`file://`, `ftp://`, etc.) and plaintext HTTP when `app_env` is `staging` or `production`.
- Embedded URL credentials (`user:pass@host`).
- Localhost, `.local`/`.internal` suffixes, cloud metadata endpoints (`169.254.169.254`, `100.100.100.200`, `metadata.google.internal`), loopback, link-local, multicast, and RFC-1918 private IPs (both literal and DNS-resolved).

---

## 4. Residual Risks & Operational Assumptions

1. **Next.js Static Prerendered Routes & Inline Scripts**: Because static marketing routes (`/` and `/offline`) emit inline Next.js hydration scripts during `next build` without SSR request nonces, `frontend/src/proxy.ts` sets `script-src 'self' 'unsafe-inline'` alongside strict `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, `X-Frame-Options: DENY`, and route-scoped `Permissions-Policy`. Full strict `'nonce-' 'strict-dynamic'` requires switching root `layout.tsx` to dynamic rendering (`await headers()`).
2. **Offline Local Dev Mode Defaults**: `APP_ENV=development` enables console OTP preview exposure in test mocks and permits local dev passwords/HTTP loopback CORS origins; staging and production startup validators in `Settings._validate_security_defaults` refuse weak or default secrets and require `REDIS_URL`.
3. **Antivirus Hook**: `VIRUS_SCANNER=noop` checks the EICAR test signature locally; production deployments handling untrusted citizen uploads should enable `VIRUS_SCANNER=clamav` against an isolated `clamd` daemon.
