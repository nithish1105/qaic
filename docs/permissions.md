# Q-WATER AP — RBAC Permissions & Security Architecture

All authorization rules in `/server` are enforced server-side in a single central policy module (`server/app/policy/rbac.py`) paired with FastAPI dependency guards (`require_permission(...)` in `server/app/api/deps.py`). Every denied authorization check is recorded in the append-only `audit_logs` table.

## Roles

| Role ID | Description | Authentication Flow | Mandatory MFA |
| --- | --- | --- | --- |
| `super_admin` | Platform user, role, regional scope, and system administration. | Email + Argon2id + TOTP | Yes (TOTP) |
| `water_admin` | Operational irrigation management, farmer land verification, request review, scenario execution, and **mandatory human approval** of allocations. | Email + Argon2id + TOTP | Yes (TOTP) |
| `analyst` | Read-only operational/network analytics and scenario optimization runs; cannot approve allocations or mutate network infrastructure. | Email + Argon2id + TOTP | Yes (TOTP) |
| `auditor` | Strictly read-only access to immutable `audit_logs`, data provenance (`data_sources`), and allocation reports. | Email + Argon2id + TOTP | Yes (TOTP) |
| `farmer` | Village-bound stakeholder portal for viewing own village allocation status, submitting requests, and receiving notifications. | Mobile Number + Single-Use OTP | SMS OTP |

## Role-by-Endpoint Matrix

| Endpoint Group | Unauthenticated | `super_admin` | `water_admin` | `analyst` | `auditor` | `farmer` (Verified) | `farmer` (Unverified) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/health` | Allow | Allow | Allow | Allow | Allow | Allow | Allow |
| `GET /api/v1/regions/public/villages` | Allow | Allow | Allow | Allow | Allow | Allow | Allow |
| `POST /api/v1/auth/admin/login`, `farmer/otp/*` | Allow (Rate-limited) | Allow | Allow | Allow | Allow | Allow | Allow |
| `GET /api/v1/auth/me`, `sessions`, `logout*` | `401` | Self | Self | Self | Self | Self | Self |
| `GET /api/v1/users` | `401` | All | Scoped farmers | `403` | `403` | `403` | `403` |
| `POST /api/v1/users`, `PATCH /{id}/role`, `PUT /{id}/scopes` | `401` | Allow | `403` | `403` | `403` | `403` | `403` |
| `POST /api/v1/users/{id}/verify-farmer` | `401` | Allow | In-scope only | `403` | `403` | `403` | `403` |
| `GET /api/v1/regions/*` (`/districts`, `/mandals`, `/villages`, `/locate`) | `401` | Scoped | Scoped | Scoped | Scoped | Own village/district only | Own village/district only |
| `GET /api/v1/network/*` | `401` | Scoped | Scoped | Scoped | Scoped | `403` | `403` |
| `POST /api/v1/network/reservoirs` | `401` | `403` | In-scope only | `403` | `403` | `403` | `403` |
| `GET /api/v1/requests` | `401` | Scoped | Scoped | `403` | `403` | Own requests only | Own requests only |
| `POST /api/v1/requests` | `401` | `403` | `403` | `403` | `403` | Own village (`all` types) | Own village (`verification` type only; `403` on others) |
| `POST /api/v1/requests/{id}/attachments` | `401` | `403` | `403` | `403` | `403` | Request owner only | Request owner only |
| `POST /api/v1/requests/{id}/review` | `401` | `403` | In-scope only | `403` | `403` | `403` | `403` |
| `GET /api/v1/allocations/runs*` | `401` | Scoped | Scoped | Scoped | Scoped | Own village rows only | Own village rows only |
| `POST /api/v1/allocations/runs` | `401` | Allow | In-scope only | In-scope only | `403` | `403` | `403` |
| `POST /api/v1/allocations/runs/{id}/approval` | `401` | `403` | **In-scope only (Human-in-the-loop)** | `403` | `403` | `403` | `403` |
| `GET /api/v1/notifications*` | `401` | Own only | Own only | Own only | Own only | Own only | Own only |
| `GET /api/v1/audit/logs`, `data-sources`, `verify-chain`, `export` | `401` | Scoped | `403` | `403` | Scoped | `403` | `403` |
| `GET /api/v1/admin/overview`, `alert-rules`, `events/stream` | `401` | Scoped | Scoped | Scoped | Scoped | `403` | `403` |
| `GET/PUT /api/v1/admin/settings*`, `PUT /alert-rules/{id}`, `POST /evaluate` | `401` | Allow | `403` | `403` | `403` | `403` | `403` |
| `PATCH/POST/DELETE /api/v1/users/{id}/status|reset-2fa|sessions` | `401` | Allow | `403` | `403` | `403` | `403` | `403` |
| `GET /api/v1/water/reservoirs*`, `canals/flow-summary` | `401` | Scoped | Scoped | Scoped | Scoped | `403` | `403` |
| `POST /api/v1/water/reservoirs/{id}/manual-observation` | `401` | Allow | In-scope only | `403` | `403` | `403` | `403` |
| `POST /api/v1/requests/bulk-review` | `401` | `403` | In-scope only | `403` | `403` | `403` | `403` |
| `GET /api/v1/soil-reports` | `401` | Scoped | Scoped | Scoped | `403` | `403` | `403` |
| `POST /api/v1/soil-reports/{id}/verify` | `401` | `403` | In-scope only | `403` | `403` | `403` | `403` |
| `POST /api/v1/optimizer/runs/{id}/approve|reject|withdraw` | `401` | `403` | **In-scope only (1 or 2 sign-offs)** | `403` | `403` | `403` | `403` |
| `GET /api/v1/optimizer/runs/{id}/approvals|pdf` | `401` | Scoped | Scoped | Scoped | Scoped | `403` | `403` |
| `GET /api/v1/reports/templates|generate|schedules` | `401` | Scoped | Scoped | Scoped | Scoped | `403` | `403` |
| `POST /api/v1/reports/schedules*` | `401` | Allow | In-scope only | `403` | `403` | `403` | `403` |
| `GET /api/v1/imports/sources|jobs` | `401` | Allow | Allow | Allow | `403` | `403` | `403` |
| `POST /api/v1/imports/wizard/*` (`preview`, `commit`, `rollback`) | `401` | Allow | Allow | `403` | `403` | `403` | `403` |

## Role-by-Screen Portal Visibility Matrix (`/admin/*`)

| Portal Route | `super_admin` | `water_admin` | `analyst` | `auditor` | `farmer` |
| --- | --- | --- | --- | --- | --- |
| `/admin` (Overview) | Full | Scoped | Full / Scoped | Read-only | Redirect `/farmer` |
| `/admin/map`, `/admin/network`, `/admin/water` | Full | Scoped (+ manual entry) | Read (+ dry-run) | Read-only | Redirect `/farmer` |
| `/admin/demand`, `/admin/optimizer` | Read / Recompute / Run | Scoped (+ run) | Full run & QAOA sim | Read-only | Redirect `/farmer` |
| `/admin/allocations` | Read + PDF | **Approve / Co-Sign / Reject / Withdraw + PDF** | Read + Compare + PDF | Read + PDF | Redirect `/farmer` |
| `/admin/requests` | Read | **Triage + Bulk Review (in-scope)** | Read | Read | Redirect `/farmer` |
| `/admin/soil-reports` | Read | **Verify / Reject / Resample** | Read | Hidden (`403`) | Redirect `/farmer` |
| `/admin/groundwater`, `/admin/transfers` | Visible (Prompt 9/10) | Visible (Prompt 9/10) | Visible (Prompt 9/10) | Visible (Prompt 9/10) | Redirect `/farmer` |
| `/admin/reports` | Export + Schedules | Export + Schedules | Export only | Export only | Redirect `/farmer` |
| `/admin/imports` | Health + CSV Wizard + Rollback | Health + CSV Wizard + Rollback | Health view only | Hidden (`403`) | Redirect `/farmer` |
| `/admin/audit` | Full Ledger + Verify Chain + Export | Hidden (`403`) | Hidden (`403`) | **Full Ledger + Verify Chain + Export** | Redirect `/farmer` |
| `/admin/settings` | **Users + 2FA Reset + Settings + Alerts** | Hidden (`403`) | Hidden (`403`) | Hidden (`403`) | Redirect `/farmer` |

## Regional Scoping & Verification Rules

1. **District & Project Scopes (`user_region_scopes`)**:
   - Officials with zero rows in `user_region_scopes` have **statewide access**.
   - Officials assigned one or more `district` LGD codes or `project_code` entries can inspect and act **only** within their assigned regions. Requests targeting another district return `403 Forbidden`.
2. **Farmer Village Binding & Verification Gate**:
   - Every farmer registers with an official `village_lgd_code` and begins in `verification_status = "pending"`.
   - Unverified farmers can view only their own linked village context and submit `"verification"` requests on their own village. Operational request types (`irrigation_release`, `canal_repair`, `tail_end_deficit`) or any action targeting another village fail with `403 Forbidden` until an authorized `water_admin` or `super_admin` verifies the account.
3. **Human-in-the-Loop Allocation Guarantee**:
   - Creating an allocation scenario (`POST /api/v1/allocations/runs`) sets status to `completed_pending_approval` and **never** transitions to `approved`.
   - Only a `water_admin` (authorized for that district/project scope) calling `POST /api/v1/allocations/runs/{run_id}/approval` writes an immutable `AllocationApproval` row containing their `user_id`, justification, timestamp, and SHA-256 signature hash.

## Transport, Session & Upload Security Controls

- **Cookies & CSRF**: Access JWTs (15m) and rotating opaque refresh tokens (14d) live exclusively in `httpOnly`, `SameSite=Lax`, `Secure` (production) cookies — never in `localStorage`. Mutating cookie-authenticated requests require matching `X-CSRF-Token` against the `qwater_csrf` cookie.
- **Refresh Reuse Detection**: Consumed refresh tokens are marked rotated; replaying a rotated token immediately revokes the entire `token_family_id` session tree and emits a `auth.refresh_reuse_detected` audit alert.
- **Rate Limiting & Lockout Backoff**: Login, OTP request, and OTP verification endpoints apply Redis IP + account rate limits (`429 Retry-After`) plus exponential lockout backoff (`423 Locked`) after repeated failures.
- **File Uploads**: Attachments (`/requests/{id}/attachments`) enforce allowed MIME types (`application/pdf`, `image/png`, `image/jpeg`), extension/magic-byte verification, max MB limit, SHA-256 checksums, pluggable virus scanner hook (`NoopVirusScanner` or `ClamAVVirusScanner`), and storage outside the web root using random UUID keys.
