"""Authentication, TOTP MFA, OTP, CSRF, session rotation, reuse detection, and lockout tests."""

from __future__ import annotations

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient

from app.services.sms import ConsoleSMSProvider
from tests.conftest import create_test_farmer, create_test_official, login_official


@pytest.mark.asyncio
async def test_admin_login_totp_and_lockout(test_app, test_settings, client: AsyncClient) -> None:
    _app, _sm, db = test_app
    user, totp_secret = await create_test_official(
        db, test_settings, email="secadmin@qwater.ap.gov.in", role_id="super_admin"
    )

    # Wrong TOTP fails
    bad_totp = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": user.email, "password": "StrongPass!2026#", "totp_code": "000000"},
    )
    assert bad_totp.status_code == 401

    # Exceed lockout threshold (=3 in test_settings) -> 423 Locked
    for _ in range(2):
        await client.post(
            "/api/v1/auth/admin/login",
            json={"email": user.email, "password": "WrongPassword!99", "totp_code": "000000"},
        )
    locked = await client.post(
        "/api/v1/auth/admin/login",
        json={
            "email": user.email,
            "password": "StrongPass!2026#",
            "totp_code": pyotp.TOTP(totp_secret).now(),
        },
    )
    assert locked.status_code == 423


@pytest.mark.asyncio
async def test_csrf_protection_and_refresh_reuse_revokes_family(test_app, test_settings) -> None:
    app, _sm, db = test_app
    _, secret = await create_test_official(
        db, test_settings, email="rot@qwater.ap.gov.in", role_id="water_admin"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        headers = await login_official(ac, email="rot@qwater.ap.gov.in", totp_secret=secret)

        # Cookie-based POST without CSRF fails 403
        no_csrf = await ac.post("/api/v1/auth/logout")
        assert no_csrf.status_code == 403

        old_refresh = ac.cookies.get(test_settings.refresh_cookie_name)
        assert old_refresh is not None

        # Valid refresh rotates token
        refreshed = await ac.post("/api/v1/auth/refresh", headers=headers)
        assert refreshed.status_code == 200
        new_csrf = refreshed.json()["csrf_token"]
        new_headers = {"X-CSRF-Token": new_csrf}

        # Replay OLD refresh token from a separate client -> triggers reuse detection & revokes family!
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as attacker:
            attacker.cookies.set(test_settings.refresh_cookie_name, old_refresh)
            attacker.cookies.set(test_settings.csrf_cookie_name, new_csrf)
            reused = await attacker.post("/api/v1/auth/refresh", headers=new_headers)
            assert reused.status_code == 401

        # Previously issued active session is now invalid
        me = await ac.get("/api/v1/auth/me")
        assert me.status_code == 401


@pytest.mark.asyncio
async def test_logout_everywhere_and_password_policy(test_app, test_settings) -> None:
    app, _sm, db = test_app
    _, secret = await create_test_official(
        db, test_settings, email="pw@qwater.ap.gov.in", role_id="analyst"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c1:
        h1 = await login_official(c1, email="pw@qwater.ap.gov.in", totp_secret=secret)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c2:
            h2 = await login_official(c2, email="pw@qwater.ap.gov.in", totp_secret=secret)

            # Session listing shows 2 active sessions
            sess_res = await c1.get("/api/v1/auth/sessions")
            assert sess_res.status_code == 200
            assert len(sess_res.json()["sessions"]) == 2

            # Weak new password rejected
            weak = await c1.post(
                "/api/v1/auth/password/change",
                json={"current_password": "StrongPass!2026#", "new_password": "weak"},
                headers=h1,
            )
            assert weak.status_code == 422

            # Strong password succeeds and revokes c2 session
            ok_pw = await c1.post(
                "/api/v1/auth/password/change",
                json={"current_password": "StrongPass!2026#", "new_password": "EvenStronger!2027#"},
                headers=h1,
            )
            assert ok_pw.status_code == 200
            assert (await c2.get("/api/v1/auth/me")).status_code == 401

            # Logout everywhere revokes c1 too
            le = await c1.post("/api/v1/auth/logout-everywhere", headers=h1)
            assert le.status_code == 200
            assert (await c1.get("/api/v1/auth/me")).status_code == 401
            assert h2  # used above


@pytest.mark.asyncio
async def test_farmer_registration_otp_and_single_use(test_app, test_settings, client: AsyncClient) -> None:
    req = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9876500112", "purpose": "register"})
    assert req.status_code == 200
    otp = ConsoleSMSProvider.recent_messages[-1].otp_code
    assert otp is not None

    # Register links to Krishna village 589725
    ver = await client.post(
        "/api/v1/auth/farmer/otp/verify",
        json={
            "mobile": "9876500112",
            "otp_code": otp,
            "purpose": "register",
            "full_name": "Rama Rao",
            "village_lgd_code": 589725,
            "land_parcel_ref": "SY-22",
            "land_area_acres": 2.4,
        },
    )
    assert ver.status_code == 200
    body = ver.json()
    assert body["user"]["role"] == "farmer"
    assert body["user"]["verification_status"] == "pending"
    assert body["user"]["village_lgd_code"] == 589725
    assert body["user"]["mobile_masked"] == "+91******0112"

    # Replaying same OTP fails
    replay = await client.post(
        "/api/v1/auth/farmer/otp/verify",
        json={"mobile": "9876500112", "otp_code": otp, "purpose": "login"},
    )
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_otp_request_rate_limit_and_seed_env_guard(test_app, test_settings, client: AsyncClient, monkeypatch) -> None:
    from app.cli import _cmd_seed_demo
    from app.core.config import Settings

    # Burst OTP requests (>5 per mobile in 300s) triggers HTTP 429
    for _ in range(5):
        res = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9555555555", "purpose": "register"})
        assert res.status_code == 200
    limited = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9555555555", "purpose": "register"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # seed-demo strictly blocked outside development
    prod_settings = Settings(
        app_env="production",
        secret_key="p" * 40,
        encryption_key="e" * 40,
        mobile_hmac_key="m" * 40,
        redis_url="redis://localhost:6379/0",
    )
    monkeypatch.setattr("app.cli.get_settings", lambda: prod_settings)
    with pytest.raises(SystemExit):
        await _cmd_seed_demo()


@pytest.mark.asyncio
async def test_public_villages_lookup_supports_name_script_and_lgd_digits(
    test_app, client: AsyncClient
) -> None:
    all_res = await client.get("/api/v1/regions/public/villages")
    assert all_res.status_code == 200
    assert all_res.json()["total"] >= 2

    by_en = await client.get("/api/v1/regions/public/villages?q=Mangina")
    assert by_en.status_code == 200
    assert any(item["lgd_code"] == 589725 for item in by_en.json()["items"])

    by_lgd = await client.get("/api/v1/regions/public/villages?q=589725")
    assert by_lgd.status_code == 200
    assert any(item["lgd_code"] == 589725 for item in by_lgd.json()["items"])

    by_te = await client.get("/api/v1/regions/public/villages", params={"q": "మంగిన"})
    assert by_te.status_code == 200
    assert any(item["lgd_code"] == 589725 for item in by_te.json()["items"])


@pytest.mark.asyncio
async def test_farmer_otp_dev_code_exposed_only_in_development_console(
    test_app, test_settings, client: AsyncClient
) -> None:
    from app.core.config import get_settings

    app, _, _ = test_app

    # 1. Non-development (test) hides dev_otp_code
    test_res = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9876500221", "purpose": "register"})
    assert test_res.status_code == 200
    assert test_res.json().get("dev_otp_code") is None

    # 2. development + console returns dev_otp_code matching console log
    dev_settings = test_settings.model_copy(update={"app_env": "development", "sms_provider": "console"})
    app.dependency_overrides[get_settings] = lambda: dev_settings
    try:
        dev_res = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9876500222", "purpose": "register"})
        assert dev_res.status_code == 200
        dev_body = dev_res.json()
        assert dev_body["dev_otp_code"] is not None
        assert len(dev_body["dev_otp_code"]) == 6
        assert dev_body["dev_otp_code"] == ConsoleSMSProvider.recent_messages[-1].otp_code

        # 3. production + console strictly hides dev_otp_code
        prod_settings = test_settings.model_copy(update={"app_env": "production", "sms_provider": "console"})
        app.dependency_overrides[get_settings] = lambda: prod_settings
        prod_res = await client.post("/api/v1/auth/farmer/otp/request", json={"mobile": "9876500223", "purpose": "register"})
        assert prod_res.status_code == 200
        assert prod_res.json().get("dev_otp_code") is None
    finally:
        app.dependency_overrides[get_settings] = lambda: test_settings


@pytest.mark.asyncio
async def test_admin_demo_login_strictly_gated_to_development_and_demo_users(
    test_app, test_settings, client: AsyncClient
) -> None:
    from app.core.config import get_settings

    app, _, db = test_app
    # Create one real (non-demo) admin and one seeded demo official
    real_admin, _ = await create_test_official(
        db, test_settings, email="realadmin@qwater.ap.gov.in", role_id="super_admin"
    )
    demo_admin, _ = await create_test_official(
        db, test_settings, email="demoadmin@qwater-ap.demo", role_id="water_admin"
    )
    demo_admin.is_demo = True
    await db.commit()

    # 1. Outside development (test / production): disabled & 403
    list_test = await client.get("/api/v1/auth/admin/demo-accounts")
    assert list_test.status_code == 200
    assert list_test.json()["enabled"] is False
    assert list_test.json()["accounts"] == []

    deny_test = await client.post("/api/v1/auth/admin/demo-login", json={"email": demo_admin.email})
    assert deny_test.status_code == 403

    # 2. Inside development: only is_demo=True officials listed & allowed
    dev_settings = test_settings.model_copy(update={"app_env": "development"})
    app.dependency_overrides[get_settings] = lambda: dev_settings
    try:
        list_dev = await client.get("/api/v1/auth/admin/demo-accounts")
        assert list_dev.status_code == 200
        lbody = list_dev.json()
        assert lbody["enabled"] is True
        emails = [a["email"] for a in lbody["accounts"]]
        assert demo_admin.email in emails
        assert real_admin.email not in emails

        # Non-demo official is strictly forbidden even in development
        deny_real = await client.post("/api/v1/auth/admin/demo-login", json={"email": real_admin.email})
        assert deny_real.status_code == 403

        # Demo official login succeeds and issues session cookies + CSRF
        ok_demo = await client.post("/api/v1/auth/admin/demo-login", json={"email": demo_admin.email})
        assert ok_demo.status_code == 200
        sbody = ok_demo.json()
        assert sbody["user"]["email"] == demo_admin.email
        assert sbody["user"]["role"] == "water_admin"
        assert sbody["user"]["is_demo"] is True
        assert sbody["csrf_token"]
    finally:
        app.dependency_overrides[get_settings] = lambda: test_settings

