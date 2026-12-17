.PHONY: api web test-api typecheck-api migrate load-boundaries seed-demo gen-client lint-web build-web compose-up compose-down train train-fast

api:
	cd server && .venv/bin/uvicorn app.main:app --reload --port 8000

web:
	cd frontend && npm run dev

migrate:
	cd server && .venv/bin/alembic upgrade head

load-boundaries:
	cd server && .venv/bin/python -m app.cli load-boundaries

seed-demo:
	cd server && .venv/bin/python -m app.cli seed-demo

test-api:
	cd server && .venv/bin/pytest

typecheck-api:
	cd server && .venv/bin/mypy app

gen-client:
	cd server && .venv/bin/python -m app.cli export-openapi --out ../frontend/src/lib/api/openapi.json
	cd frontend && npx openapi-typescript src/lib/api/openapi.json -o src/lib/api/schema.d.ts

lint-web:
	cd frontend && npm run lint

build-web:
	cd frontend && npm run build

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

train:
	cd server && .venv/bin/python -m ml.run_all

train-fast:
	cd server && .venv/bin/python -m ml.run_all --fast

verify:
	server/.venv/bin/python scripts/verify_all.py
