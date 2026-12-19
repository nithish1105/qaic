"""Database engine, declarative base, and dialect-safe PostGIS/SQLite geometry type."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

from geoalchemy2 import Geometry
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely import wkt as shapely_wkt
from sqlalchemy import MetaData, Text, event
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from app.core.config import Settings, get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base with consistent constraint naming."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class GeoColumn(TypeDecorator[dict[str, Any] | None]):
    """Cross-dialect GeoJSON column: PostGIS Geometry(SRID 4326) on Postgres, JSON text on SQLite."""

    impl = Text
    cache_ok = True
    spatial_index = False
    use_typmod = None

    def __init__(self, geometry_type: str = "GEOMETRY", srid: int = 4326) -> None:
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        if dialect is None:  # GeoAlchemy2 Raster check passes dialect=None on Postgres
            return Text()
        if dialect.name == "postgresql":
            return dialect.type_descriptor(
                Geometry(geometry_type=self.geometry_type, srid=self.srid, spatial_index=False)
            )
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: dict[str, Any] | BaseGeometry | str | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        geom: BaseGeometry
        if isinstance(value, BaseGeometry):
            geom = value
            geojson_obj = mapping(geom)
        elif isinstance(value, str):
            try:
                geojson_obj = json.loads(value)
                geom = shape(geojson_obj)
            except json.JSONDecodeError:
                geom = shapely_wkt.loads(value)
                geojson_obj = mapping(geom)
        else:
            geojson_obj = value
            geom = shape(geojson_obj)

        if dialect is not None and dialect.name == "postgresql":
            return f"SRID={self.srid};{geom.wkt}"
        return json.dumps(geojson_obj)

    def process_result_value(self, value: Any, dialect: Dialect) -> dict[str, Any] | None:
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                cleaned = value.split(";", 1)[-1]
                return dict(mapping(shapely_wkt.loads(cleaned)))
        # GeoAlchemy2 WKBElement fallback when raw WKBElement is returned
        wkb_data = getattr(value, "data", None)
        if wkb_data is not None:
            from shapely import wkb as shapely_wkb

            return dict(mapping(shapely_wkb.loads(bytes(wkb_data))))
        return None


def build_engine(settings: Settings) -> AsyncEngine:
    """Create SQLAlchemy async engine configured for Postgres or SQLite."""
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {"echo": False, "future": True}
    if settings.is_postgres:
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_size"] = 10
        engine_kwargs["max_overflow"] = 20
    else:
        connect_args["check_same_thread"] = False
    engine = create_async_engine(settings.database_url, connect_args=connect_args, **engine_kwargs)

    if not settings.is_postgres:
        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = build_engine(settings or get_settings())
    return _engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(settings),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _session_factory


def reset_db_globals() -> None:
    """Reset cached engine/session factory (used by test fixtures)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
