# Installation and deployment

## Local development (SQLite demo)

Requires Python 3.12, Node.js 20.9+, and npm. From the repository root:

```sh
cp .env.example .env
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
cd backend && ../backend/.venv/bin/uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The `.env.example` credentials are for a local demonstration only. Change them before sharing the environment. Local SQLite stores its database in the backend working directory and creates the API tables on first startup. PostGIS migrations are for PostgreSQL deployments.

## PostGIS / Redis Compose stack

1. Copy `.env.example` to `.env` and set a random `SECRET_KEY`, URL-safe database password, and unique admin/farmer seed credentials.
2. Configure `CORS_ORIGINS`, public API URL, TLS reverse proxy, and (if approved) APSAC WMS endpoint/layer.
3. Run `docker compose up --build -d`. The API container runs Alembic, seeds the labelled demo geographic graph when the PostGIS schema is empty, and starts FastAPI.
4. Check `http://localhost:8000/health` and `http://localhost:8000/docs`.

Docker is not required for local SQLite development. Redis is provisioned for a future shared queue/cache; the current API does not enqueue background tasks.

## Backup and recovery

Back up PostgreSQL with `pg_dump -Fc` and store the dump encrypted in an approved location. Back up the uploads volume separately and preserve its encryption keys and retention metadata. Test restore into an isolated environment, run schema migrations, verify file/document references, then validate GIS geometry indexes and record counts. A production system should use managed PostgreSQL PITR rather than rely only on a manual dump.

## Environment separation

Use separate database instances, bucket/volume, signing keys, OAuth clients, domains, and government service credentials for development, testing, staging, and production. The current API is a pilot scaffold: no verified live data provider, production identity provider, or background worker is included. Do not set `APP_ENV=production` until those integrations and the production-readiness list in `SECURITY.md` are completed.
