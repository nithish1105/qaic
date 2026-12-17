# Q-WATER AP — Privacy, Security & Farmer Data Protection

This document explains how farmer personal information, uploads, and notification preferences are protected across backend APIs and the mobile Farmer Portal PWA.

---

## 1. Data Collected & Purpose Limitation

| Category | Storage Format | Purpose | Who Can View |
| :--- | :--- | :--- | :--- |
| Mobile number | AES/Fernet encrypted (`mobile_encrypted`) + HMAC blind index (`mobile_hash`) + masked string (`+91******4321`) | OTP login & optional alert delivery | Masked display only to account owner & scoped admins; plaintext never sent in SMS bodies or API exports |
| Village & optional farm profile | Linked official LGD code + optional crop/soil notes | Calculate local canal reach, crop demand estimates, and request eligibility | Owner + district-scoped `water_admin` / `super_admin` |
| Water requests & photos | Database rows + UUID storage keys outside web root | Review and schedule supplemental canal turns | Strict `farmer_user_id == principal.user_id` isolation for farmers; regional scope checks for admins |
| Soil Health Cards | Local/S3 private object store (`soil_reports/`) | Supporting soil parameter verification | Owner + district-scoped reviewers; file bytes served via RBAC-authenticated endpoint |
| Optional GPS coordinates | Stored **only** when farmer toggles opt-in consent | Pinpointing field culvert / crop stress spot | Owner + district-scoped reviewers |

---

## 2. Cross-Farmer Isolation & Server-Side RBAC

- Farmers can query **only** their own `/api/v1/farmer/dashboard`, own `/api/v1/requests`, own `/api/v1/soil-reports/mine`, and own `/api/v1/notifications`.
- Admin queues (`GET /api/v1/requests`, `GET /api/v1/soil-reports`, `GET /api/v1/soil-reports/{id}/file`) explicitly block farmer tokens with `HTTP 403 Forbidden`.
- All allocation controls remain strictly admin-only and human-approved (`Recommendations only`).
- SMS, WhatsApp, and Push notification templates carry **zero sensitive PII** (reference code and concise status only).

---

## 3. Consent, Preferences & Data Rights

- **Channel Opt-Out & Quiet Hours:** Under `/farmer/notifications` (`PUT /api/v1/notifications/preferences`), farmers toggle SMS, WhatsApp, or Web Push individually, mute non-urgent advisory alerts, and enable **Quiet Hours (`22:00–06:00 IST`)** so non-urgent notices wait until morning.
- **Download My Data:** `GET /api/v1/farmer/me/export` produces a complete JSON archive of the farmer's own profile (without secrets/hashes), requests, soil cards, and notifications, logged in `audit_logs`.
- **Data Deletion Request:** `POST /api/v1/farmer/me/deletion-request` records a timestamped deletion request for administrator fulfillment while preserving anonymized statutory audit chains required for public water governance.
