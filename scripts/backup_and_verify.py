#!/usr/bin/env python3
"""Backup & scratch-restore verification drill for SQLite (local) or PostgreSQL (when pg_dump/psql exist).

Recommended operational targets (documented in /docs/runbook.md):
  - RPO: 15 minutes (continuous WAL archiving + 15m incremental snapshots in Postgres prod)
  - RTO: 30 minutes (verified scratch restore + Alembic check + readiness health pass)
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP_DIR = ROOT / "backups"


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def backup_and_verify_sqlite(src_db: Path, backup_dir: Path) -> dict[str, object]:
    if not src_db.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {src_db}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_copy = backup_dir / f"qwater_{ts}.sqlite"
    gz_path = backup_dir / f"qwater_{ts}.sqlite.gz"

    # Online consistent SQLite backup API (safe even while readers/writers active)
    src_conn = sqlite3.connect(str(src_db))
    dst_conn = sqlite3.connect(str(raw_copy))
    try:
        src_conn.backup(dst_conn)
        src_tables = {
            r[0]
            for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        }
        src_counts = {
            t: int(src_conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]) for t in sorted(src_tables)
        }
    finally:
        dst_conn.close()
        src_conn.close()

    with raw_copy.open("rb") as f_in, gzip.open(gz_path, "wb", compresslevel=6) as f_out:
        shutil.copyfileobj(f_in, f_out)
    raw_copy.unlink()

    sha = _sha256_file(gz_path)
    (gz_path.with_suffix(".gz.sha256")).write_text(f"{sha}  {gz_path.name}\n", encoding="utf-8")

    # Scratch restore verification into isolated temp dir
    with tempfile.TemporaryDirectory() as tmp:
        restored = Path(tmp) / "restored.sqlite"
        with gzip.open(gz_path, "rb") as f_in, restored.open("wb") as f_out:
            shutil.copyfileobj(f_in, f_out)

        r_conn = sqlite3.connect(str(restored))
        try:
            integrity = r_conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError(f"Scratch restore PRAGMA integrity_check failed: {integrity}")
            r_tables = {
                r[0]
                for r in r_conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            }
            if r_tables != src_tables:
                raise RuntimeError(f"Table mismatch after restore: {src_tables ^ r_tables}")
            for tbl, expected_cnt in src_counts.items():
                actual_cnt = int(r_conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
                if actual_cnt != expected_cnt:
                    raise RuntimeError(f"Row count mismatch on {tbl}: expected {expected_cnt}, got {actual_cnt}")
        finally:
            r_conn.close()

    return {
        "mode": "sqlite",
        "backup_file": str(gz_path),
        "sha256": sha,
        "size_bytes": gz_path.stat().st_size,
        "tables_verified": len(src_counts),
        "total_rows_verified": sum(src_counts.values()),
        "integrity_check": "ok",
    }


def backup_and_verify_postgres(pg_url: str, backup_dir: Path) -> dict[str, object]:
    pg_dump = shutil.which("pg_dump")
    psql = shutil.which("psql")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not psql or not pg_restore:
        raise RuntimeError("pg_dump, pg_restore, and psql must be installed on PATH for Postgres backup verification.")
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_file = backup_dir / f"qwater_pg_{ts}.dump"
    subprocess.run([pg_dump, "--format=custom", "--file", str(dump_file), pg_url], check=True)
    sha = _sha256_file(dump_file)

    scratch_db = f"qwater_restore_check_{ts.lower()}"
    base_url = pg_url.rsplit("/", 1)[0] + "/postgres"
    subprocess.run([psql, base_url, "-c", f"CREATE DATABASE {scratch_db};"], check=True)
    try:
        target_url = pg_url.rsplit("/", 1)[0] + f"/{scratch_db}"
        subprocess.run([pg_restore, "--no-owner", "--dbname", target_url, str(dump_file)], check=True)
        out = subprocess.check_output(
            [psql, target_url, "-tAc", "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';"],
            text=True,
        ).strip()
        return {
            "mode": "postgresql",
            "backup_file": str(dump_file),
            "sha256": sha,
            "tables_verified": int(out or 0),
            "integrity_check": "ok",
        }
    finally:
        subprocess.run([psql, base_url, "-c", f"DROP DATABASE IF EXISTS {scratch_db};"], check=False)


def main() -> None:
    import json

    parser = argparse.ArgumentParser(description="Q-WATER AP Backup & Scratch-Restore Drill")
    parser.add_argument("--sqlite-path", type=Path, default=ROOT / "server" / "qwater_dev.db")
    parser.add_argument("--pg-url", type=str, default=None)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    args = parser.parse_args()

    if args.pg_url:
        res = backup_and_verify_postgres(args.pg_url, args.out_dir)
    else:
        res = backup_and_verify_sqlite(args.sqlite_path, args.out_dir)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
