"""Pytest fixtures for Q-WATER AP API tests (supports SQLite+FakeRedis locally or TEST_DATABASE_URL PostGIS)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fakeredis.aioredis
import pyotp
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import (
    encrypt_pii,
    generate_totp_secret,
    hash_password,
    mask_mobile,
    mobile_blind_index,
    normalize_indian_mobile,
)
from app.db.base import Base, build_engine, get_db_session, reset_db_globals
from app.db.triggers import install_immutability_triggers
from app.main import DEFAULT_ROLES, create_app
from app.models.auth import Role, User, UserRegionScope
from app.models.regions import District, Mandal, Village
from app.services.redis_client import set_redis_for_tests
from app.services.sms import ConsoleSMSProvider


@pytest.fixture()
def tmp_env_dirs() -> tuple[Path, Path]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        uploads = root / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        yield root, uploads


@pytest.fixture()
def test_settings(tmp_env_dirs: tuple[Path, Path]) -> Settings:
    root, uploads = tmp_env_dirs
    test_db_url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{(root / 'test.db').as_posix()}"
    return Settings(
        app_env="test",
        secret_key="test-jwt-secret-key-at-least-32-chars-long-001",
        encryption_key="test-fernet-encryption-key-at-least-32-chars-001",
        mobile_hmac_key="test-mobile-hmac-lookup-key-32-chars-minimum-001",
        database_url=test_db_url,
        redis_url=None,
        allow_fake_redis=True,
        cookie_secure=False,
        upload_dir=str(uploads),
        sms_provider="console",
        lockout_threshold=3,
        lockout_base_seconds=30,
        enable_quantum_hardware_provider=False,
        quantum_hardware_token=None,
        quantum_hardware_backend=None,
        quantum_hardware_instance=None,
    )


@pytest_asyncio.fixture()
async def test_app(test_settings: Settings) -> AsyncGenerator[tuple[Any, Any, AsyncSession], None]:
    reset_db_globals()
    ConsoleSMSProvider.recent_messages.clear()

    engine = build_engine(test_settings)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    set_redis_for_tests(fake_redis)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await install_immutability_triggers(conn, is_postgres=test_settings.is_postgres)

    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_maker = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)

    async with session_maker() as db:
        for role_id, name, desc in DEFAULT_ROLES:
            db.add(Role(id=role_id, name=name, description=desc))

        # Two real Andhra Pradesh districts (Krishna 510 + Guntur 506) for scoping & RBAC tests
        d_krishna = District(
            lgd_code=510,
            name_en="Krishna",
            name_te="కృష్ణా",
            centroid_lon=81.1,
            centroid_lat=16.2,
            centroid={"type": "Point", "coordinates": [81.1, 16.2]},
            bbox_json=[80.7, 15.8, 81.6, 16.6],
            geometry={
                "type": "MultiPolygon",
                "coordinates": [[[[80.7, 15.8], [81.6, 15.8], [81.6, 16.6], [80.7, 16.6], [80.7, 15.8]]]],
            },
            geometry_quality="polygon",
        )
        d_guntur = District(
            lgd_code=506,
            name_en="Guntur",
            name_te="గుంటూరు",
            centroid_lon=80.45,
            centroid_lat=16.3,
            centroid={"type": "Point", "coordinates": [80.45, 16.3]},
            bbox_json=[79.9, 15.9, 80.7, 16.7],
            geometry={
                "type": "MultiPolygon",
                "coordinates": [[[[79.9, 15.9], [80.7, 15.9], [80.7, 16.7], [79.9, 16.7], [79.9, 15.9]]]],
            },
            geometry_quality="polygon",
        )
        db.add_all([d_krishna, d_guntur])

        m_krishna = Mandal(
            lgd_code=5034,
            district_lgd_code=510,
            name_en="Machilipatnam",
            name_te="మచిలీపట్నం",
            geometry={
                "type": "MultiPolygon",
                "coordinates": [[[[80.9, 16.0], [81.3, 16.0], [81.3, 16.35], [80.9, 16.35], [80.9, 16.0]]]],
            },
            geometry_quality="polygon",
        )
        m_guntur = Mandal(
            lgd_code=5077,
            district_lgd_code=506,
            name_en="Tenali",
            name_te="తెనాలి",
            geometry={
                "type": "MultiPolygon",
                "coordinates": [[[[80.4, 16.1], [80.7, 16.1], [80.7, 16.4], [80.4, 16.4], [80.4, 16.1]]]],
            },
            geometry_quality="polygon",
        )
        db.add_all([m_krishna, m_guntur])

        v_k1 = Village(
            lgd_code=589725,
            mandal_lgd_code=5034,
            district_lgd_code=510,
            name_en="Manginapudi",
            name_te="మంగినపూడి",
            centroid_lon=81.21,
            centroid_lat=16.23,
            geometry={
                "type": "MultiPolygon",
                "coordinates": [[[[81.18, 16.20], [81.25, 16.20], [81.25, 16.26], [81.18, 16.26], [81.18, 16.20]]]],
            },
            geometry_quality="polygon",
        )
        v_g1 = Village(
            lgd_code=590200,
            mandal_lgd_code=5077,
            district_lgd_code=506,
            name_en="Angalakuduru",
            name_te="అంగలకుదురు",
            centroid_lon=80.62,
            centroid_lat=16.25,
            geometry_quality="approximate_point",
        )
        db.add_all([v_k1, v_g1])
        await db.commit()

    app = create_app(test_settings)

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_maker() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    async with session_maker() as helper_db:
        yield app, session_maker, helper_db

    await fake_redis.aclose()
    set_redis_for_tests(None)
    await engine.dispose()


@pytest_asyncio.fixture()
async def client(test_app: tuple[Any, Any, AsyncSession]) -> AsyncGenerator[AsyncClient, None]:
    app, _, _ = test_app
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def create_test_official(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    role_id: str,
    password: str = "StrongPass!2026#",
    district_scopes: list[int] | None = None,
) -> tuple[User, str]:
    totp_secret = generate_totp_secret()
    user = User(
        role_id=role_id,
        full_name=f"Test {role_id}",
        email=email,
        password_hash=hash_password(password),
        totp_secret_encrypted=encrypt_pii(totp_secret, settings),
        totp_enabled=True,
        verification_status="verified",
        verified_at=datetime.now(timezone.utc),
        password_updated_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()
    for d in district_scopes or []:
        db.add(UserRegionScope(user_id=user.id, scope_type="district", district_lgd_code=d))
    await db.commit()
    return user, totp_secret


async def create_test_farmer(
    db: AsyncSession,
    settings: Settings,
    *,
    mobile: str,
    village_lgd_code: int,
    verification_status: str = "verified",
) -> User:
    m_e164 = normalize_indian_mobile(mobile)
    farmer = User(
        role_id="farmer",
        full_name="Test Farmer",
        mobile_encrypted=encrypt_pii(m_e164, settings),
        mobile_hash=mobile_blind_index(m_e164, settings),
        mobile_masked=mask_mobile(m_e164),
        village_lgd_code=village_lgd_code,
        verification_status=verification_status,
    )
    db.add(farmer)
    await db.commit()
    return farmer


async def login_official(
    client: AsyncClient,
    *,
    email: str,
    totp_secret: str,
    password: str = "StrongPass!2026#",
) -> dict[str, str]:
    totp_code = pyotp.TOTP(totp_secret).now()
    res = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": email, "password": password, "totp_code": totp_code},
    )
    assert res.status_code == 200, res.text
    csrf = res.json()["csrf_token"]
    return {"X-CSRF-Token": csrf}


async def login_farmer(client: AsyncClient, *, mobile: str) -> dict[str, str]:
    ConsoleSMSProvider.recent_messages.clear()
    req = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": mobile, "purpose": "login"})
    assert req.status_code == 200, req.text
    otp = ConsoleSMSProvider.recent_messages[-1].otp_code
    assert otp is not None
    ver = await client.post(
        "/api/v1/auth/farmer/otp/verify",
        json={"mobile": mobile, "otp_code": otp, "purpose": "login"},
    )
    assert ver.status_code == 200, ver.text
    return {"X-CSRF-Token": ver.json()["csrf_token"]}
