# Q-WATER AP — Environment Configuration Guide

All secrets must be supplied at runtime via environment variables or a mounted `.env` (never committed to git).

## Complete Variable Reference

| Variable | Default | Secret? | Purpose & Production Requirement |
|---|---|---|---|
| `APP_ENV` | `development` | No | `development \| test \| staging \| production`. Startup refuses weak keys when `staging`/`production`. |
| `LOG_LEVEL` | `INFO` | No | Structured JSON log threshold (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `APP_GIT_SHA` | `local` | No | Build commit SHA exposed on `/api/v1/version`. |
| `APP_BUILD_DATE` | `2026-12-17` | No | ISO build date exposed on `/api/v1/version`. |
| `SENTRY_DSN` | `""` | Optional | Error-tracking DSN (disabled cleanly when blank; `send_default_pii=false`). |
| `SECRET_KEY` | *(dev ephemeral)* | **YES** | JWT / HMAC signing key. **Must be ≥32 random chars** in staging/prod. |
| `ENCRYPTION_KEY` | *(dev ephemeral)* | **YES** | Fernet encryption key for farmer mobile numbers & TOTP secrets at rest. **≥32 chars required** in prod. |
| `MOBILE_HMAC_KEY` | *(defaults to ENCRYPTION_KEY)* | **YES** | Deterministic blind-index key for mobile lookups without decrypting table rows. |
| `POSTGRES_DB` | `qwater_ap` | No | PostgreSQL database name for Docker Compose. |
| `POSTGRES_USER` | `qwater` | No | PostgreSQL user for Docker Compose. |
| `POSTGRES_PASSWORD` | *(none)* | **YES** | Database password (must be set before running Compose). |
| `DATABASE_URL` | `sqlite+aiosqlite:///.../qwater_dev.db` | Partial | Async SQLAlchemy DSN (`postgresql+asyncpg://...` in Compose/prod). |
| `REDIS_URL` | *(none in dev)* | Partial | Redis DSN (`redis://redis:6379/0` or `rediss://...`). Mandatory in staging/prod. |
| `ALLOW_FAKE_REDIS` | `true` | No | **Set `false` in production.** Enables in-memory `fakeredis` only in dev/test. |
| `CORS_ORIGINS` | `localhost:3000,3005` | No | Comma-separated exact HTTPS origins allowed to send credentials. |
| `COOKIE_SECURE` | `false` (`true` in prod) | No | Enforces HTTPS-only cookies. Auto-set to `true` when `APP_ENV` is staging/prod. |
| `COOKIE_SAMESITE` | `lax` | No | `lax`, `strict`, or `none`. Keep `lax` when frontend & API share domain. |
| `SMS_PROVIDER` / `SMS_WEBHOOK_URL` | `console` / `""` | Webhook token if embedded | `console` mock vs external DLT webhook (`https://` enforced in prod, SSRF checked). |
| `WHATSAPP_PROVIDER` / `WHATSAPP_WEBHOOK_URL` | `console` / `""` | Optional | Pluggable WhatsApp Business provider. |
| `PUSH_PROVIDER` / `PUSH_WEBHOOK_URL` | `console` / `""` | Optional | Pluggable Web Push relay. |
| `EMAIL_PROVIDER` / `EMAIL_WEBHOOK_URL` | `console` / `""` | Optional | Pluggable scheduled governance report mail relay. |
| `STORAGE_BACKEND` | `local` | No | `local` disk (`UPLOAD_DIR`) vs `s3` object storage (`S3_BUCKET`, `S3_REGION`). |
| `UPLOAD_DIR` | `./server/uploads` | No | Directory outside web root storing sanitized farmer uploads. |
| `MAX_UPLOAD_MB` | `10` | No | Max attachment size per request/soil report upload. |
| `VIRUS_SCANNER` | `noop` | No | `noop` (EICAR check) or `clamav` (`CLAMAV_HOST`, `CLAMAV_PORT`). |
| `OCR_PROVIDER` / `OCR_CLOUD_URL` / `OCR_CLOUD_API_KEY` | `local` | **API key is secret** | Local deterministic pixel/PDF OCR, `tesseract`, or SSRF-checked external cloud OCR. |
| `ENABLE_LIVE_EXTERNAL_CONNECTORS` | `false` | No | Keep `false` offline; when `true`, NASA POWER / CDS ERA5 / CHIRPS / STAC fetch live data. |
| `CDSAPI_KEY`, `SENTINEL_API_TOKEN` | `""` | **YES** | Optional Copernicus / Earth-Search API tokens. |
| `MAX_QAOA_QUBITS` | `24` | No | Hard guard preventing QAOA simulator memory exhaustion. |
| `ENABLE_QUANTUM_HARDWARE_PROVIDER` | `false` | No | **Must remain `false` unless explicitly authorized.** Hardware provider stub. |
| `QUANTUM_HARDWARE_TOKEN` | `""` | **YES** | Optional external quantum hardware provider credential. |
| `MQTT_BROKER_HOST` / `PORT` / `MQTT_TLS_ENABLED` | `127.0.0.1` / `1883` / `false` | No | Mosquitto broker connection for IoT ingestion worker (`8883` + TLS recommended in prod). |
| `ASSISTANT_LLM_PROVIDER` | `groq` | No | `groq`, `openai_compatible`, or `deterministic`. |
| `GROQ_API_KEY` | `""` | **YES** | Groq inference API key; assistant falls back cleanly to deterministic tool templates if absent. |
| `GROQ_MODEL` / `GROQ_STT_MODEL` | `qwen/qwen3.8-27b` / `whisper-large-v3-turbo` | No | Chat + speech transcription models used when Groq is active. |
| `ASSISTANT_RETAIN_AUDIO_DEFAULT` | `false` | No | Voice audio is not persisted unless user explicitly opts in. |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3005` | No | Public site origin used for Open Graph / canonical URL metadata. |
| `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | No | API endpoint reachable from browser (`/api/v1` when proxied behind Caddy). |
| `APP_DOMAIN` | `qwater.ap.local` | No | Hostname for Caddy automatic TLS & Kubernetes Ingress. |
| `GRAFANA_ADMIN_USER` / `PASSWORD` | `admin` / `change-me-local` | **YES** | Local Grafana UI credentials in `docker-compose.prod.yml`. |

## Secret Generation & Production Checklist
1. Never copy `.env` into Docker image layers or git commits.
2. Generate secrets cleanly:
   ```bash
   openssl rand -base64 48   # run 3 times for SECRET_KEY, ENCRYPTION_KEY, MOBILE_HMAC_KEY
   ```
3. Before going live: `APP_ENV=production`, `ALLOW_FAKE_REDIS=false`, `COOKIE_SECURE=true`, `VIRUS_SCANNER=clamav`, `ENABLE_QUANTUM_HARDWARE_PROVIDER=false`, `ASSISTANT_RETAIN_AUDIO_DEFAULT=false`, and remove any `SEED_ADMIN_*` variables.
