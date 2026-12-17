# Q-WATER AP — Administrator Portal Operational Guide

> **Governance Notice:** *Recommendations only. Dam and canal operations remain under authorized human control.* Every optimization run, telemetry estimate, and forecast in Q-WATER AP is advisory and carries explicit data provenance (`Demo data`, `Estimated`, `Measured`, `Manual entry`, or `Unverified`).

## 1. Roles & Authentication

Portal officials authenticate under `/login` with:
1. Official email address
2. Argon2id password
3. Mandatory 6-digit TOTP MFA authenticator code (`pyotp` / Google Authenticator / Authy)

Sessions use short-lived HttpOnly JWT access cookies, rotating HttpOnly refresh tokens (with reuse detection), and double-submit `X-CSRF-Token` verification.

| Role | Typical User | Primary Portal Workspace |
| --- | --- | --- |
| `super_admin` | State Water Governance Lead / IT Director | All operational views + **Users, 2FA, Settings & Alert Rules** (`/admin/settings`) and **Audit Logs** (`/admin/audit`). Cannot unilaterally approve/withdraw allocations (separation of duties unless assigned explicit operational role). |
| `water_admin` | District / Basin Superintending Engineer | Scoped operational workspace: **Overview**, **Water Availability** (including manual telemetry entry), **Allocations & Approvals** (approve, co-sign, reject, withdraw, Official Plan PDF), **Requests Queue** (48h SLA & bulk review), **Soil Reports Queue**, **Data Import Wizard**, and **Scheduled Reports**. |
| `analyst` | Hydrology & Systems Modeling Engineer | Statewide or scoped read analytics: **Demand & Stress**, **Physical Water Network**, **Optimizer & Quantum Lab** (MILP + experimental QAOA simulator), **Data Health**, and **Reports Export**. Cannot approve plans, mutate users/settings, or ingest production CSVs. |
| `auditor` | Comptroller / Vigilance & Statutory Reviewer | Read-only governance compliance access across **Audit Ledger** (`/admin/audit`, SHA-256 hash chain verification, CSV/JSON export), **Reports & Exports** (`/admin/reports`), and approved/pending plan schedules. |

## 2. Shell Navigation & Productivity Tools

- **Left Rail Navigation (`/admin/*`)**: Role-filtered sections (`Overview`, `GIS Map`, `Physical Water Network`, `Water Availability`, `Crop Demand & Stress`, `Optimizer`, `Allocations & Approvals`, `Requests Queue`, `Soil Reports`, `Groundwater & Sensors`, `Transfer Scenarios`, `Reports`, `Data Health & Imports`, `Audit Logs`, `Users & Settings`). Unauthorized URLs display a server-aligned RBAC denial screen.
- **District / Project Scope Selector**: Statewide users can switch between *All Andhra Pradesh* and specific LGD districts; scoped `water_admin` users are automatically locked to their assigned district scopes server-side and in the UI.
- **Command Palette (`Cmd/Ctrl + K`)**: Jump directly to any authorized screen, search district LGD codes, or open village spatial contexts on the map.
- **Office Light / Ocean Dark Theme**: Toggle between the studio Ocean Dark console and crisp Office Light mode in the header (persists locally in `/admin` without altering the public landing showcase).
- **Live Server-Sent Events (SSE)**: Subscribes to `/api/v1/admin/events/stream` for real-time unread notifications, pending approvals badges, and running optimizer progress.
- **Role Walkthrough Tour**: Automatically offers an interactive multi-step tour on first login (with **Skip Tour**) and can be replayed anytime via the top-right User Menu -> **Replay Role Tour**.

## 3. Daily Operational Workflows

### Water Availability & Manual Telemetry (`/admin/water`)
- Inspect live storage above dead pool, current fill percentage, inflow/outflow cusecs, estimated net days remaining, same-date year-over-year comparisons, and `dry`/`normal`/`wet` inflow outlooks.
- When SCADA/CWC feeds lag, `water_admin` and `super_admin` can record an audited **Manual Staff Gauge Observation** (`POST /api/v1/water/reservoirs/{id}/manual-observation`). Entries are permanently tagged `quality="manually_entered"`, validated against physical storage limits, and logged to `audit_logs`.
- Monitor **Canal Flows vs Design Capacity** for `exceeds_design_capacity`, `below_min_environmental_flow`, and `missing_gauge_feed` flags.

### Allocations, Two-Person Approval & Plan Withdrawal (`/admin/allocations`)
- Compare candidate runs side-by-side against the currently approved baseline (village-level delta & fairness Gini delta).
- **Two-Person Co-Approval**: Whenever total planned volume exceeds `two_person_approval_threshold_mcm` (configurable by `super_admin` in `/admin/settings`), the first `water_admin` sign-off transitions the plan to `awaiting_second_approval` (`is_visible_to_farmers=false`). A **second distinct in-scope `water_admin`** must co-sign to publish the schedule (`approved`, `is_visible_to_farmers=true`).
- **Plan Withdrawal**: Approved or `awaiting_second_approval` plans can be withdrawn with mandatory engineering rationale (`POST /api/v1/optimizer/runs/{id}/withdraw`), immediately hiding them from `/farmer` while preserving an immutable `AllocationApproval` (`decision="withdrawn"`) ledger row.
- **Official Plan PDF**: Generate a printable, human-auditable PDF containing run metadata, snapshot hash, provenance notice, immutable co-approval signatures, binding constraints, and village schedules.

### Requests Triage Queue (`/admin/requests`) & Soil Reports (`/admin/soil-reports`)
- Farmer requests age against `request_sla_hours` (default 48h). Breached tickets display an **SLA BREACH** badge alongside side-by-side **Estimated Seasonal Demand** vs **Current Approved Supply**.
- Authorized `water_admin` officials can filter, perform individual decisions, or execute **Safe Scoped Bulk Review** (`under_review`, `approved`, `rejected`) with mandatory justification.
- Submitted soil laboratory scans appear in the **Soil Reports Verification Queue** with assistive placeholder fields (`ocr_status="placeholder_no_ocr"`, connecting to automated OCR in Prompt 8).

### Reports Builder (`/admin/reports`) & Audit Ledger (`/admin/audit`)
- Export 7 official governance templates (`season_summary`, `village_allocation`, `head_tail_fairness`, `request_statistics`, `reservoir_status`, `optimizer_benchmark`, `data_quality`) in **PDF** (`fpdf2`), **XLSX** (`openpyxl`), or **CSV**.
- Create recurring **Scheduled Email Dispatches** and test immediate dispatch via the pluggable `ConsoleEmailProvider` (`EMAIL_PROVIDER=console` by default for local dev).
- Auditors and super-admins can verify SHA-256 hash chaining (`GET /api/v1/audit/verify-chain`), inspect before/after JSON payloads, and export `audit_logs` as CSV or JSON.

### Data Health & Guided Import Wizard (`/admin/imports`)
- Ingest verified CSV datasets (`groundwater_csv`, `reservoir_observations_csv`, `crops_csv`, `network_csv`) through a 3-step guided wizard (**Upload -> Column Mapping -> Validation & Dry-Run Diff -> Commit**). Committed jobs retain inserted record IDs and support **Safe Rollback** (`POST /api/v1/imports/wizard/{id}/rollback`).

### Users, 2FA & Governance Settings (`/admin/settings`, `super_admin` only)
- Provision official accounts with role and district scopes (revealing one-time TOTP URI), reset compromised 2FA secrets (`POST /api/v1/users/{id}/reset-2fa`), enable/disable accounts (with immediate session revocation), inspect active sessions, force sign-out, tune governance thresholds (`SystemSetting`), and manage alert rules (`AlertRule`).

### Future Module Readiness Shells
- `/admin/transfers` (**Connected in Prompt 9**): Displays currently enforced `transfer_links` and `legal_constraints` feeding the MILP engine ahead of multi-basin transfer simulations.
- `/admin/groundwater` (**Connected in Prompt 10**): Tracks piezometer `GroundwaterObservation` readiness and CSV ingestion telemetry ahead of live IoT/telemetric groundwater coupling.

## 4. Scripted Walkthrough Seeder

In development environments (`APP_ENV=development` or `test`), seed a full cross-screen walkthrough state in Krishna district (`510`):

```sh
cd server
.venv/bin/python -m app.cli load-boundaries --no-polygons
.venv/bin/python -m app.cli seed-demo
.venv/bin/python -m app.cli seed-demo-walkthrough --region 510 --season kharif --year 2025 --seed 42
```

All seeded rows carry `is_demo=true`. Notice a second demo Krishna co-approver (`water_admin_2@qwater-ap.demo`) is also provisioned for exercising two-person sign-offs locally.
