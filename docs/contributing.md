# Contributing to Q-WATER AP

## Prerequisites
- **Node.js 22+ & npm** (for `/frontend` and `/scripts/*.mjs`)
- **Python 3.12+ venv** inside `/server/.venv` (`pip install -r server/requirements.txt`)
- Optional: Docker Desktop + Compose for PostgreSQL 16 (PostGIS + TimescaleDB), Redis 7, and Mosquitto

## Developer Workflow
1. **Run Backend Locally (`:8000`)**:
   ```bash
   make migrate
   make load-boundaries
   make seed-demo   # APP_ENV=development only
   make api
   ```
2. **Run Frontend Locally (`:3005`)**:
   ```bash
   cd frontend && npm install && npm run dev
   ```
3. **Regenerate Typed API Client after FastAPI Schema Changes**:
   ```bash
   make gen-client
   ```
4. **Mandatory Pre-Commit Quality Gate (`make verify`)**:
   Run `make verify` from the repository root before opening any PR. It checks:
   - 4-language i18n completeness (`node scripts/check_i18n.mjs`)
   - Python strict typing (`mypy app ml`)
   - Backend test suite (`pytest -q`)
   - Alembic migration upgrade/downgrade cycle
   - Offline SQLite backup & scratch-restore drill
   - Docker Compose / Dockerfile / Kubernetes / Helm manifest schema validation
   - TypeScript (`tsc --noEmit`) and ESLint (`npm run lint`)
5. **Coding Standards**:
   - Never hardcode secrets or live external API keys; always add variables cleanly to `Settings` and `.env.example`.
   - Maintain explicit `is_demo` and data-provenance badges across every operational view and export.
   - Keep every SQL query parameterized via SQLAlchemy ORM/Core expressions.
