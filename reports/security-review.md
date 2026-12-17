# Q-WATER AP — Security Review & Hardening Report

**Version:** `0.4.0` · **Date:** `2026-12-17`  
**Important Scope Statement:** Security testing cannot prove any system universally "secure"; this report records the exact controls verified, static & dependency scan outputs observed in this workspace, fixes applied, and remaining gaps/unavailable CLI scanners on this host.

---

## 1. Executed Scans & Automated Verification Results

| Check | Tool / Scope | Result Observed |
|---|---|---|
| Frontend Dependency Audit | `npm audit --json` in `/frontend` (789 packages) | Initially flagged **1 critical (`cross-spawn` 7.0.0–7.1.0)** and **1 low (`minimatch`)**. Ran `npm audit fix`; re-ran audit → **0 vulnerabilities (`info: 0, low: 0, moderate: 0, high: 0, critical: 0`)**. |
| Python Static Security Scan | Python `ast` walker over all files in `server/app/` (`eval`, `exec`, `pickle`, `yaml.load`, `subprocess(..., shell=True)`, `sqlalchemy.text` f-strings) | **0 findings** across `server/app/**/*.py`. |
| Hardcoded Secret Scan | Regex scan (`gsk_`, `AIza`, `sk-`, `PRIVATE KEY`) across `server/app`, `frontend/src`, `scripts`, `docs`, `reports`, `.github` + `.gitleaks.toml` config added | **0 hits** in source trees; secret-scanner allowlist configured in `.gitleaks.toml`. |
| Security & Hardening Test Suite | `.venv/bin/pytest tests/test_security_matrix_and_hardening.py tests/test_immutability_and_uploads.py -v` | **9 passed** (version endpoint, SSRF blocking, EXIF strip & active PDF block, RBAC matrix + farmer IDOR + cross-district scope, audit payload tamper detection + data retention cleanup, assistant injection + cross-village check + IoT token/ACL/replay/revocation, DB trigger immutability). |
| Type Checking | `npx tsc --noEmit`, `npm run lint`, `.venv/bin/mypy` on hardened security modules | **0 TypeScript errors, 0 ESLint errors** (full `mypy app ml` tracked in `make verify`). |
| Unexecuted Host CLI Scanners | `trivy`, `gitleaks`, `bandit`, `semgrep`, `pip-audit` | **Not installed in host PATH** on this macOS workstation; deferred to GitHub Actions CI workflows (`.github/workflows/ci.yml`) or container hosts. |

---

## 2. Hardening Fixes Implemented in v0.4.0

1. **Image EXIF Stripping & PDF Active-Content Blocking (`server/app/services/storage.py`)**:
   - JPEG and PNG uploads are now decoded, EXIF-transposed, and cleanly re-encoded via Pillow (`ImageOps.exif_transpose` + fresh `save()`), removing GPS/camera metadata and trailing polyglot payloads.
   - PDF uploads are scanned for `/JavaScript`, `/JS`, `/OpenAction`, `/Launch`, `/RichMedia`, and `/EmbeddedFile` tokens and rejected with HTTP `422`.
2. **SSRF Validation on Outbound URLs (`server/app/core/url_safety.py`)**:
   - Enforced on SMS, Email, WhatsApp, Push webhooks, and Cloud OCR endpoints (`sms.py`, `email.py`, `notifications.py`, `ocr/providers.py`).
   - Blocks non-HTTP(S) schemes, plaintext HTTP in staging/production, credentials in URLs, localhost/internal suffixes, link-local metadata endpoints (`169.254.169.254`), and private/loopback IPs.
3. **Strict Tamper-Evident Audit Hash Verification + CLI (`server/app/services/audit.py`, `server/app/cli.py`)**:
   - Upgraded `verify_audit_chain` so it recomputes and verifies the SHA-256 canonical JSON payload digest (`entry_hash`) in addition to monotonic `prev_hash` linkage — detecting row payload tampering even if database triggers were disabled by a privileged DB user.
   - Added CLI command `python -m app.cli verify-audit-chain`.
4. **Scheduled Data Retention Job (`server/app/services/retention.py`, `worker.py`, `cli.py`)**:
   - Added `run_data_retention_cleanup` (wired as Arq worker job `run_retention_cleanup_job` and CLI `python -m app.cli run-retention`) purging expired `OTPAttempt` rows (>24h past expiry), expired `Session` rows (>30 days), and stale temporary voice audio files (>1h).
5. **CSP, Security Headers & Route-Scoped Permissions-Policy (`frontend/src/proxy.ts`)**:
   - Applied `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy`, `Strict-Transport-Security` (in production), and route-scoped `Permissions-Policy`:
     - `/farmer*`: `camera=(self), microphone=(self), geolocation=(self), payment=(), usb=()`
     - `/admin*`: `camera=(), microphone=(self), geolocation=(), payment=(), usb=()`
     - `/map*`: `camera=(), microphone=(), geolocation=(self), payment=(), usb=()`
     - Public/marketing/auth routes: `camera=(), microphone=(), geolocation=(), payment=(), usb=()`

---

## 3. OWASP ASVS-Aligned Verification Checklist

| ASVS Domain | Control Requirement | Status | Implementation / Verification Evidence |
|---|---|---|---|
| **V2 Authentication** | Argon2id password hashing + 12-char complexity policy | **PASS** | `server/app/core/security.py`, tested in `test_auth_and_security.py` |
| **V2 Authentication** | Mandatory TOTP 2FA for official/admin logins | **PASS** | `server/app/api/v1/auth.py`, verified in login tests |
| **V2 Authentication** | OTP expiry (300s), 5-attempt cap & lockout backoff | **PASS** | `config.py`, `auth.py`, tested in `test_auth_and_security.py` |
| **V3 Session Mgmt** | HttpOnly cookies, refresh rotation + token family reuse revocation | **PASS** | `models/auth.py:Session`, `auth.py`, retention cleanup in `retention.py` |
| **V3 Session Mgmt** | Double-submit CSRF cookie + header check on mutations | **PASS** | `app/api/deps.py`, verified in multi-client tests |
| **V4 Access Control** | Default-deny RBAC across every protected route | **PASS** | `app/policy/rbac.py`, tested in `test_rbac_and_scope.py` + `test_security_matrix_and_hardening.py` |
| **V4 Access Control** | Object-level ownership (IDOR prevention on requests/files/village scope) | **PASS** | Verified in `test_rbac_route_matrix_and_farmer_idor_enforcement` |
| **V5 Validation** | Parameterized ORM queries only; Pydantic v2 strict input validation | **PASS** | Confirmed via Python AST scan (`0` f-string SQL `text()` calls) |
| **V7 Logging & Audit** | Structured JSON logs with sensitive field redaction | **PASS** | `server/app/core/logging.py:SENSITIVE_KEYS` |
| **V7 Logging & Audit** | Append-only audit triggers + cryptographic SHA-256 chain check | **PASS** | `app/db/triggers.py`, `services/audit.py`, `cli.py verify-audit-chain` |
| **V10 Malicious Code** | Magic-byte checks, Pillow image re-encode, PDF script filter, EICAR/ClamAV hook | **PASS (Fixed)** | Upgraded in `server/app/services/storage.py` |
| **V12 SSRF & Webhooks** | Outbound URL allowlist + private/metadata IP blocking | **PASS (Fixed)** | Added `server/app/core/url_safety.py`, verified in tests |
| **V14 Headers** | Strict CSP, X-Frame-Options, nosniff, Referrer-Policy, scoped Permissions-Policy | **PASS (Fixed)** | Applied in `frontend/src/proxy.ts` |
| **AI & IoT Safety** | Grounded read-only tool calling + injection refusal; device revocation, topic ACL & replay protection | **PASS** | Verified in `test_assistant_injection_cross_village_and_iot_security` |

---

## 4. Residual Risks Requiring Action Before Production Go-Live

- Enable `VIRUS_SCANNER=clamav` with a reachable `clamd` container/sidecar before accepting public uploads at scale.
- Run `gitleaks`, `trivy image`, `bandit -r server/app`, and `pip-audit` inside CI (`.github/workflows/ci.yml`) or on a Docker host where those scanners are installed.
- Decide whether to convert root `frontend/src/app/layout.tsx` to dynamic SSR (`headers()`) if strict `'nonce-<id>'` without `'unsafe-inline'` in `script-src` is mandated by state security audit policy (trading off static ISR caching on `/`).
- Commission an independent third-party penetration test and CERT-In audit (tracked in `/docs/release-checklist.md`).
