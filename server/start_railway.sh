#!/bin/sh
set -eu

export PYTHONPATH="${PYTHONPATH:-/app}"
PORT_NUM="${PORT:-8000}"

echo "[start_railway] Waiting for database readiness and applying Alembic migrations..."
attempt=0
until alembic upgrade head; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 15 ]; then
    echo "[start_railway] alembic upgrade head failed after $attempt attempts; exiting."
    exit 1
  fi
  echo "[start_railway] DB not ready yet (attempt $attempt/15); retrying in 3s..."
  sleep 3
done

if [ "${APP_ENV:-development}" = "development" ] && [ "${AUTO_SEED_DEMO:-true}" = "true" ]; then
  USER_COUNT="$(python -c "
import asyncio
from sqlalchemy import text
from app.core.config import get_settings
from app.db.base import get_engine

async def main():
    eng = get_engine(get_settings())
    async with eng.connect() as conn:
        cnt = (await conn.execute(text('SELECT COUNT(*) FROM users'))).scalar()
    await eng.dispose()
    print(int(cnt or 0))

asyncio.run(main())
")"
  if [ "${USER_COUNT}" = "0" ]; then
    echo "[start_railway] Empty development DB detected -> seeding boundaries & full demo scenario..."
    python -m app.cli seed-demo
    python -m app.cli seed-demo-network --region 510 --seed 42 --villages 48
    python -m app.cli seed-demo-demand --region 510 --season kharif --year 2025 --seed 42
    python -m app.cli seed-demo-optimizer --region 510 --season kharif --year 2025 --seed 42
    python -m app.cli seed-demo-walkthrough --region 510 --season kharif --year 2025 --seed 42
    python -m app.cli seed-demo-transfer --region 510 --season kharif --year 2025 --seed 42
    python -m app.cli seed-demo-iot --region 510 --days 90 --seed 42
    echo "[start_railway] Demo seeding complete."
  else
    echo "[start_railway] Existing users ($USER_COUNT) found; skipping initial demo seed."
  fi
fi

WORKER_PID=""
if [ "${RUN_EMBEDDED_WORKER:-true}" = "true" ] && [ -n "${REDIS_URL:-}" ]; then
  echo "[start_railway] Starting embedded Arq background worker..."
  arq app.worker.WorkerSettings &
  WORKER_PID="$!"
fi

cleanup() {
  if [ -n "$WORKER_PID" ]; then
    kill "$WORKER_PID" 2>/dev/null || true
  fi
}
trap cleanup TERM INT

echo "[start_railway] Starting Uvicorn on 0.0.0.0:${PORT_NUM}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT_NUM}"
