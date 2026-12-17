"""Database triggers enforcing append-only audit_logs and immutable allocation_approvals."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine


POSTGRES_IMMUTABILITY_DDL = [
    """
    CREATE OR REPLACE FUNCTION qwater_prevent_mutation()
    RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'Q-WATER AP security policy: % on % is forbidden (append-only immutable ledger).', TG_OP, TG_TABLE_NAME;
    END;
    $$ LANGUAGE plpgsql;
    """,
    """
    DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
    CREATE TRIGGER trg_audit_logs_immutable
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION qwater_prevent_mutation();
    """,
    """
    DROP TRIGGER IF EXISTS trg_allocation_approvals_immutable ON allocation_approvals;
    CREATE TRIGGER trg_allocation_approvals_immutable
    BEFORE UPDATE OR DELETE ON allocation_approvals
    FOR EACH ROW EXECUTE FUNCTION qwater_prevent_mutation();
    """,
]

SQLITE_IMMUTABILITY_DDL = [
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
    BEFORE UPDATE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'Q-WATER AP security policy: UPDATE on audit_logs is forbidden.');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'Q-WATER AP security policy: DELETE on audit_logs is forbidden.');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_allocation_approvals_no_update
    BEFORE UPDATE ON allocation_approvals
    BEGIN
        SELECT RAISE(ABORT, 'Q-WATER AP security policy: UPDATE on allocation_approvals is forbidden.');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_allocation_approvals_no_delete
    BEFORE DELETE ON allocation_approvals
    BEGIN
        SELECT RAISE(ABORT, 'Q-WATER AP security policy: DELETE on allocation_approvals is forbidden.');
    END;
    """,
]


async def install_immutability_triggers(conn: AsyncConnection, *, is_postgres: bool) -> None:
    """Install UPDATE/DELETE-blocking triggers on append-only tables."""
    statements = POSTGRES_IMMUTABILITY_DDL if is_postgres else SQLITE_IMMUTABILITY_DDL
    for stmt in statements:
        await conn.execute(text(stmt))


async def ensure_sqlite_schema_and_triggers(engine: AsyncEngine) -> None:
    """Create tables and immutability triggers when running on SQLite dev/test."""
    from app.db.base import Base
    import app.models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await install_immutability_triggers(conn, is_postgres=False)
