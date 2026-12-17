# Security and deployment configuration

## Implemented controls

- Passwords are stored using salted scrypt hashes. Sessions are signed, eight-hour bearer tokens, held in browser `sessionStorage` and attached in the `Authorization` header.
- API routes enforce administrator or farmer role checks server-side. Farmer request, village, report, and document access is scoped to the authenticated account.
- Request bodies use Pydantic validation; file type, extension, MIME declaration, magic bytes, and configured size limits are checked. Upload names are not used as storage paths.
- IP-based rate limiting, explicit CORS origins, audit events, and basic security response headers are enabled.
- PostgreSQL is private to the Compose network. Uploaded documents use a persistent volume.
- Production startup rejects demo emails/passwords and the fallback signing key.

## Required before a government or commercial deployment

1. Run behind a government-approved TLS reverse proxy and configure HTTPS, trusted proxy headers, and strict transport security.
2. Replace demonstration data sources with approved, quality-checked ingestion adapters. Production serving is intentionally blocked until a verified adapter is implemented.
3. Replace the demo account bootstrap with an approved identity provider, MFA for administrators, reset/recovery, account lifecycle, and district/mandal scoping.
4. Move bearer sessions to an HttpOnly secure cookie or identity-provider flow with CSRF protection; the current bearer/sessionStorage arrangement avoids cookie CSRF but remains exposed to browser XSS.
5. Use managed secrets, rotate signing keys, and set unique strong database and seed credentials. Do not use `.env.example` credentials.
6. Use private object storage, malware scanning, encryption at rest, and approved retention/deletion controls for farmer documents.
7. Move rate limiting and job queues to shared Redis-backed services. Current rate limiting is in process and optimization calls run synchronously.
8. Add centralized logs/metrics/tracing, alerting, dependency/image scanning, database PITR backups, and a tested restore runbook.
9. Review privacy notices, consent, data residency, audit retention, data licensing, and government security requirements with the responsible authority.
10. Independently validate all source reserves, network links, allocations, model assumptions, and optimizer outputs. The demo database and maps are not operational systems.

Never use the application to issue a release or gate command. Every allocation is a decision-support candidate requiring human approval.
