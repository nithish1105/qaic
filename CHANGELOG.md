# Changelog

All notable releases of **Q-WATER AP** are documented in this file.
Versioning follows [Semantic Versioning](https://semver.org/).

## [0.4.0] — 2026-12-17 (Release Packaging, Security Hardening & Operations Readiness)

### Added
- **Security Hardening**: Pillow EXIF stripping + image re-encoding and PDF `/JavaScript`/`/OpenAction` script blocking (`server/app/services/storage.py`); outbound SSRF validation on webhooks & cloud connectors (`server/app/core/url_safety.py`); cryptographic SHA-256 payload digest audit verification (`verify_audit_chain` + CLI `verify-audit-chain`); scheduled retention cleanup (`retention.py` + worker + CLI `run-retention`); CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, HSTS, and route-scoped `Permissions-Policy` in `frontend/src/proxy.ts`.
- **Observability, Performance & Reliability**: Prometheus `/metrics`, `/health/live`, `/health/ready`, `/api/v1/version`, optional `SENTRY_DSN` hook, Redis read cache with prefix invalidation + ETag support, Alembic index migration `009_performance_and_ops.py`, failed-jobs/DLQ admin tab (`/admin/settings`), Prometheus + Grafana configs (`ops/monitoring/`), backup & scratch-restore verification script (`scripts/backup_and_verify.py`).
- **UI/UX & i18n Polish**: Custom `/offline`, `error.tsx`, `global-error.tsx`, `loading.tsx`, Open Graph/Twitter social cards (`opengraph-image.tsx`), Apple Touch icon, 930-key 4-language parity (`en`/`te`/`hi`/`ta` verified by `scripts/check_i18n.mjs`), WebGL offscreen/hidden pause + `prefers-reduced-motion` fallback, and dynamic chunk splitting for voice assistants.
- **Deployment Packaging & Documentation**: Multi-stage non-root Dockerfiles (`frontend/Dockerfile`, `server/Dockerfile`), `docker-compose.prod.yml` with Caddy TLS proxy, Kubernetes & Helm manifests (`deploy/k8s/`, `deploy/helm/qwater-ap/`), CI workflow (`.github/workflows/ci.yml`), Dependabot, Gitleaks config, `make verify`, STRIDE threat model, performance report, security review, deployment guide, runbook, release checklist, and handover documentation.

### Security Fixes
- Resolved transitive `cross-spawn` (critical) and `minimatch` (low) npm advisories (`npm audit` now reports 0 vulnerabilities).

---

## [0.3.0] — 2026-12-15 (ML Real-Dataset Pipeline, Admin Quick Login & Groq Assistant)
- Audited `/datasets` and trained/validated real-data + baseline ML models in `server/ml/`; exposed model metrics and activation workflow.
- Added development-only quick admin login cards and localized UI OTP fallback hints.
- Integrated multilingual Groq voice & text assistant (`qwen/qwen3.8-27b`, fallback `openai/gpt-oss-120b`/`20b`, STT `whisper-large-v3-turbo`) with strict numeric grounding.

## [0.2.0] — 2026-12-05 (Crop Demand, Optimizer, Admin/Farmer Portals, Transfers & IoT/GW)
- Built FAO-56 Penman-Monteith crop demand engine, classical HiGHS MILP optimizer + QUBO/QAOA simulator lab, full RBAC Admin Portal, PWA Farmer Portal with OCR Soil Health Card pipeline & assistive evidence checker, Godavari–Krishna Transfer Scenarios module, and simulated IoT piezometer/groundwater analytics.

## [0.1.0] — 2026-12-04 (Foundation, Interactive AP GIS Map & Validated Water Network)
- Created deep-ocean WebGL landing page (`en`/`te`/`hi`/`ta`), MapLibre + PMTiles Andhra Pradesh LGD explorer (`districts`/`mandals`/`villages`), FastAPI/PostGIS backend with Argon2id + TOTP 2FA + append-only audit logs, and validated irrigation network graph.
