"""Authentication routes: Admin (Argon2id + TOTP), Farmer (Mobile + OTP), Rotating Refresh, Sessions, CSRF."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    as_utc,
    build_user_summary,
    clear_auth_cookies,
    enforce_csrf_for_cookie_request,
    ensure_csrf_cookie,
    extract_client_ip,
    get_current_principal,
    get_redis_dep,
    set_auth_cookies,
)
from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    decrypt_pii,
    encrypt_pii,
    generate_csrf_token,
    generate_otp_code,
    generate_refresh_token,
    hash_password,
    hash_token,
    mask_mobile,
    mobile_blind_index,
    normalize_indian_mobile,
    password_needs_rehash,
    validate_password_policy,
    verify_password,
    verify_totp_code,
)
from app.db.base import get_db_session
from app.models.auth import OTPAttempt, Session as UserSession, User
from app.models.regions import Village
from app.policy.rbac import Principal, RoleId
from app.schemas.auth import (
    AdminDemoAccountItem,
    AdminDemoAccountsResponse,
    AdminDemoLoginRequest,
    AdminLoginRequest,
    AuthSessionResponse,
    AuthUserSummary,
    ChangePasswordRequest,
    FarmerOTPRequest,
    FarmerOTPRequestResponse,
    FarmerOTPVerifyRequest,
    MessageResponse,
    SessionItem,
    SessionListResponse,
)
from app.services.audit import record_audit_event
from app.services.rate_limit import assert_not_locked, compute_lockout_duration, enforce_rate_limit
from app.services.sms import get_sms_provider

router = APIRouter(prefix="/auth", tags=["auth"])


async def _issue_session_and_cookies(
    db: AsyncSession,
    response: Response,
    request: Request,
    user: User,
    settings: Settings,
    *,
    family_id: str | None = None,
) -> AuthSessionResponse:
    now = datetime.now(timezone.utc)
    raw_refresh, refresh_hash = generate_refresh_token()
    session_id = str(uuid.uuid4())
    tok_family = family_id or str(uuid.uuid4())
    refresh_expires = now + timedelta(days=settings.refresh_token_ttl_days)

    sess = UserSession(
        id=session_id,
        user_id=user.id,
        refresh_token_hash=refresh_hash,
        token_family_id=tok_family,
        user_agent=(request.headers.get("user-agent") or "")[:300] or None,
        ip_address=extract_client_ip(request),
        created_at=now,
        last_seen_at=now,
        expires_at=refresh_expires,
    )
    db.add(sess)
    await db.flush()

    access_token, access_expires = create_access_token(
        user_id=user.id,
        role=user.role_id,
        session_id=session_id,
        settings=settings,
    )
    csrf_token = generate_csrf_token()
    set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    summary = await build_user_summary(db, user)
    return AuthSessionResponse(
        user=summary,
        csrf_token=csrf_token,
        session_id=session_id,
        access_expires_at=access_expires,
    )


@router.get("/csrf", response_model=dict[str, str])
async def issue_csrf_token(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Ensure caller receives a double-submit CSRF cookie."""
    token = ensure_csrf_cookie(request, response, settings)
    return {"csrf_token": token}


@router.post("/admin/login", response_model=AuthSessionResponse)
async def admin_login(
    payload: AdminLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    redis_client: Any = Depends(get_redis_dep),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    client_ip = extract_client_ip(request)
    email_norm = payload.email.strip().lower()

    await enforce_rate_limit(
        redis_client,
        bucket=f"admin_login_ip:{client_ip}",
        max_requests=20,
        window_seconds=60,
    )
    await enforce_rate_limit(
        redis_client,
        bucket=f"admin_login_email:{email_norm}",
        max_requests=10,
        window_seconds=60,
    )

    user = (await db.execute(select(User).where(User.email == email_norm))).scalar_one_or_none()
    if user is None or user.role_id == RoleId.FARMER.value or not user.password_hash:
        await record_audit_event(
            db,
            action="auth.admin_login",
            resource_type="user",
            resource_id=email_norm,
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            outcome="denied",
            details={"reason": "unknown_account_or_invalid_role"},
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials or TOTP code.")

    assert_not_locked(user.locked_until)

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    password_ok = verify_password(payload.password, user.password_hash)
    totp_ok = False
    if user.totp_enabled and user.totp_secret_encrypted:
        secret = decrypt_pii(user.totp_secret_encrypted, settings)
        totp_ok = verify_totp_code(secret, payload.totp_code)

    if not user.totp_enabled or not user.totp_secret_encrypted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Mandatory TOTP MFA is not configured for this administrator account.",
        )

    if not password_ok or not totp_ok:
        user.failed_login_attempts += 1
        lock_dur = compute_lockout_duration(user.failed_login_attempts, settings)
        if lock_dur is not None:
            user.locked_until = datetime.now(timezone.utc) + lock_dur
        await record_audit_event(
            db,
            action="auth.admin_login",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            actor_role=user.role_id,
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            outcome="denied",
            details={
                "reason": "bad_password" if not password_ok else "bad_totp",
                "failed_attempts": user.failed_login_attempts,
                "locked": lock_dur is not None,
            },
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials or TOTP code.")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    user.failed_login_attempts = 0
    user.locked_until = None

    auth_resp = await _issue_session_and_cookies(db, response, request, user, settings)
    await record_audit_event(
        db,
        action="auth.admin_login",
        resource_type="session",
        resource_id=auth_resp.session_id,
        actor_user_id=user.id,
        actor_role=user.role_id,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        outcome="allowed",
    )
    await db.commit()
    return auth_resp


@router.get("/admin/demo-accounts", response_model=AdminDemoAccountsResponse)
async def list_demo_admin_accounts(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AdminDemoAccountsResponse:
    """List seeded development-only demo official accounts (strictly disabled outside development)."""
    if settings.app_env != "development":
        return AdminDemoAccountsResponse(enabled=False, accounts=[])

    rows = list(
        (
            await db.execute(
                select(User).where(
                    User.is_demo.is_(True),
                    User.is_active.is_(True),
                    User.role_id != RoleId.FARMER.value,
                    User.email.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    role_order = {
        RoleId.SUPER_ADMIN.value: 0,
        RoleId.WATER_ADMIN.value: 1,
        RoleId.ANALYST.value: 2,
        RoleId.AUDITOR.value: 3,
    }
    rows.sort(key=lambda u: (role_order.get(u.role_id, 9), u.email or ""))
    return AdminDemoAccountsResponse(
        enabled=True,
        accounts=[
            AdminDemoAccountItem(
                email=u.email or "",
                full_name=u.full_name,
                role=u.role_id,
            )
            for u in rows
        ],
    )


@router.post("/admin/demo-login", response_model=AuthSessionResponse)
async def admin_demo_login(
    payload: AdminDemoLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    redis_client: Any = Depends(get_redis_dep),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    """One-click sign-in for seeded is_demo official accounts strictly in APP_ENV=development."""
    if settings.app_env != "development":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo admin login is disabled outside development.",
        )

    client_ip = extract_client_ip(request)
    email_norm = payload.email.strip().lower()
    await enforce_rate_limit(
        redis_client,
        bucket=f"admin_demo_login_ip:{client_ip}",
        max_requests=30,
        window_seconds=60,
    )

    user = (await db.execute(select(User).where(User.email == email_norm))).scalar_one_or_none()
    if user is None or user.role_id == RoleId.FARMER.value or not user.is_demo or not user.is_active:
        await record_audit_event(
            db,
            action="auth.admin_demo_login",
            resource_type="user",
            resource_id=email_norm,
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            outcome="denied",
            details={"reason": "not_active_demo_official"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is allowed only for active seeded demo official accounts.",
        )

    assert_not_locked(user.locked_until)
    auth_resp = await _issue_session_and_cookies(db, response, request, user, settings)
    await record_audit_event(
        db,
        action="auth.admin_demo_login",
        resource_type="session",
        resource_id=auth_resp.session_id,
        actor_user_id=user.id,
        actor_role=user.role_id,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        outcome="allowed",
        details={"is_demo": True, "role": user.role_id},
    )
    await db.commit()
    return auth_resp


@router.post("/farmer/otp/request", response_model=FarmerOTPRequestResponse)
async def request_farmer_otp(
    payload: FarmerOTPRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    redis_client: Any = Depends(get_redis_dep),
    settings: Settings = Depends(get_settings),
) -> FarmerOTPRequestResponse:
    client_ip = extract_client_ip(request)
    try:
        mobile_e164 = normalize_indian_mobile(payload.mobile)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    m_hash = mobile_blind_index(mobile_e164, settings)
    masked = mask_mobile(mobile_e164)

    await enforce_rate_limit(
        redis_client,
        bucket=f"otp_req_ip:{client_ip}",
        max_requests=15,
        window_seconds=300,
    )
    await enforce_rate_limit(
        redis_client,
        bucket=f"otp_req_mobile:{m_hash}",
        max_requests=5,
        window_seconds=300,
    )

    existing_farmer = (await db.execute(select(User).where(User.mobile_hash == m_hash))).scalar_one_or_none()
    if payload.purpose == "login":
        if existing_farmer is None or existing_farmer.role_id != RoleId.FARMER.value:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Mobile number is not registered. Please switch to farmer registration first.",
            )
        assert_not_locked(existing_farmer.locked_until)
    elif existing_farmer is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mobile number is already registered. Please sign in with OTP.",
        )

    otp_code = generate_otp_code(6)
    otp_digest = hash_token(otp_code)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.otp_ttl_seconds)

    redis_key = f"otp:{payload.purpose}:{m_hash}"
    await redis_client.set(redis_key, otp_digest, ex=settings.otp_ttl_seconds)
    await redis_client.delete(f"otp_tries:{payload.purpose}:{m_hash}")

    attempt = OTPAttempt(
        mobile_hash=m_hash,
        otp_hash=otp_digest,
        purpose=payload.purpose,
        attempts_count=0,
        expires_at=expires_at,
        ip_address=client_ip,
    )
    db.add(attempt)

    sms_provider = get_sms_provider(settings)
    await sms_provider.send_otp(
        mobile_e164=mobile_e164,
        mobile_masked=masked,
        otp_code=otp_code,
        ttl_seconds=settings.otp_ttl_seconds,
    )

    await record_audit_event(
        db,
        action="auth.farmer_otp_requested",
        resource_type="otp_attempt",
        resource_id=masked,
        actor_user_id=existing_farmer.id if existing_farmer else None,
        actor_role=RoleId.FARMER.value,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        outcome="allowed",
        details={"purpose": payload.purpose},
    )
    await db.commit()
    expose_dev_otp = (
        settings.app_env == "development"
        and settings.sms_provider.strip().lower() == "console"
    )
    return FarmerOTPRequestResponse(
        status="otp_sent",
        mobile_masked=masked,
        expires_in_seconds=settings.otp_ttl_seconds,
        provider=settings.sms_provider,
        dev_otp_code=otp_code if expose_dev_otp else None,
    )


@router.post("/farmer/otp/verify", response_model=AuthSessionResponse)
async def verify_farmer_otp(
    payload: FarmerOTPVerifyRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    redis_client: Any = Depends(get_redis_dep),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    client_ip = extract_client_ip(request)
    try:
        mobile_e164 = normalize_indian_mobile(payload.mobile)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    m_hash = mobile_blind_index(mobile_e164, settings)
    masked = mask_mobile(mobile_e164)

    await enforce_rate_limit(
        redis_client,
        bucket=f"otp_verify_ip:{client_ip}",
        max_requests=25,
        window_seconds=300,
    )
    await enforce_rate_limit(
        redis_client,
        bucket=f"otp_verify_mobile:{m_hash}",
        max_requests=10,
        window_seconds=300,
    )

    existing_farmer = (await db.execute(select(User).where(User.mobile_hash == m_hash))).scalar_one_or_none()
    if existing_farmer is not None:
        assert_not_locked(existing_farmer.locked_until)

    redis_key = f"otp:{payload.purpose}:{m_hash}"
    tries_key = f"otp_tries:{payload.purpose}:{m_hash}"
    stored_digest = await redis_client.get(redis_key)

    if not stored_digest:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OTP expired or not requested.")

    tries = int(await redis_client.incr(tries_key))
    if tries == 1:
        await redis_client.expire(tries_key, settings.otp_ttl_seconds)

    provided_digest = hash_token(payload.otp_code.strip())
    if tries > settings.otp_max_verify_attempts or provided_digest != stored_digest:
        if tries >= settings.otp_max_verify_attempts:
            await redis_client.delete(redis_key)
        if existing_farmer is not None:
            existing_farmer.failed_login_attempts += 1
            lock_dur = compute_lockout_duration(existing_farmer.failed_login_attempts, settings)
            if lock_dur is not None:
                existing_farmer.locked_until = datetime.now(timezone.utc) + lock_dur
        await record_audit_event(
            db,
            action="auth.farmer_otp_verify",
            resource_type="user",
            resource_id=masked,
            actor_user_id=existing_farmer.id if existing_farmer else None,
            actor_role=RoleId.FARMER.value,
            ip_address=client_ip,
            outcome="denied",
            details={"reason": "invalid_or_exhausted_otp", "attempts": tries},
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired OTP code.")

    # Valid OTP: consume immediately (single-use)
    await redis_client.delete(redis_key)
    await redis_client.delete(tries_key)

    now = datetime.now(timezone.utc)
    latest_attempt = (
        await db.execute(
            select(OTPAttempt)
            .where(OTPAttempt.mobile_hash == m_hash, OTPAttempt.purpose == payload.purpose)
            .order_by(OTPAttempt.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest_attempt is not None:
        latest_attempt.consumed_at = now
        latest_attempt.attempts_count = tries

    if payload.purpose == "register":
        if existing_farmer is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Mobile already registered.")
        if not payload.full_name or payload.village_lgd_code is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Registration requires full_name and official village_lgd_code.",
            )
        village = await db.get(Village, payload.village_lgd_code)
        if village is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown village LGD code {payload.village_lgd_code}.",
            )
        farmer_user = User(
            role_id=RoleId.FARMER.value,
            full_name=payload.full_name.strip(),
            mobile_encrypted=encrypt_pii(mobile_e164, settings),
            mobile_hash=m_hash,
            mobile_masked=masked,
            village_lgd_code=village.lgd_code,
            land_parcel_ref=payload.land_parcel_ref,
            land_area_acres=payload.land_area_acres,
            verification_status="pending",
            is_active=True,
        )
        db.add(farmer_user)
        await db.flush()
    else:
        if existing_farmer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farmer account not found.")
        if not existing_farmer.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
        existing_farmer.failed_login_attempts = 0
        existing_farmer.locked_until = None
        farmer_user = existing_farmer

    auth_resp = await _issue_session_and_cookies(db, response, request, farmer_user, settings)
    await record_audit_event(
        db,
        action="auth.farmer_login",
        resource_type="session",
        resource_id=auth_resp.session_id,
        actor_user_id=farmer_user.id,
        actor_role=farmer_user.role_id,
        district_lgd_code=auth_resp.user.district_lgd_code,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        outcome="allowed",
        details={"purpose": payload.purpose, "village_lgd_code": farmer_user.village_lgd_code},
    )
    await db.commit()
    return auth_resp


@router.post("/refresh", response_model=AuthSessionResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    """Rotate refresh cookie and issue a fresh short-lived access token; revokes family on reuse."""
    enforce_csrf_for_cookie_request(request, settings)

    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh cookie.")

    r_hash = hash_token(raw_refresh)
    sess = (await db.execute(select(UserSession).where(UserSession.refresh_token_hash == r_hash))).scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    now = datetime.now(timezone.utc)
    if sess.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family!
        await db.execute(
            update(UserSession)
            .where(UserSession.token_family_id == sess.token_family_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="refresh_reuse_detected")
        )
        await record_audit_event(
            db,
            action="auth.refresh_reuse_detected",
            resource_type="session_family",
            resource_id=sess.token_family_id,
            actor_user_id=sess.user_id,
            ip_address=extract_client_ip(request),
            outcome="denied",
        )
        await db.commit()
        clear_auth_cookies(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token already used; entire session family revoked.",
        )

    if (as_utc(sess.expires_at) or now) <= now:
        sess.revoked_at = now
        sess.revoked_reason = "expired"
        await db.commit()
        clear_auth_cookies(response, settings)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = await db.get(User, sess.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive.")

    # Single-use rotation: revoke consumed refresh token and issue successor in same family
    sess.revoked_at = now
    sess.revoked_reason = "rotated"
    auth_resp = await _issue_session_and_cookies(db, response, request, user, settings, family_id=sess.token_family_id)
    await db.commit()
    return auth_resp


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    sess = await db.get(UserSession, principal.session_id)
    if sess is not None and sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        sess.revoked_reason = "logout"
    await record_audit_event(
        db,
        action="auth.logout",
        resource_type="session",
        resource_id=principal.session_id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=extract_client_ip(request),
        outcome="allowed",
    )
    await db.commit()
    clear_auth_cookies(response, settings)
    return MessageResponse(status="ok", detail="Signed out.")


@router.post("/logout-everywhere", response_model=MessageResponse)
async def logout_everywhere(
    request: Request,
    response: Response,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    now = datetime.now(timezone.utc)
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == principal.user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason="logout_everywhere")
    )
    await record_audit_event(
        db,
        action="auth.logout_everywhere",
        resource_type="user",
        resource_id=principal.user_id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=extract_client_ip(request),
        outcome="allowed",
    )
    await db.commit()
    clear_auth_cookies(response, settings)
    return MessageResponse(status="ok", detail="All active sessions revoked.")


@router.get("/me", response_model=AuthUserSummary)
async def get_me(
    request: Request,
    response: Response,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthUserSummary:
    ensure_csrf_cookie(request, response, settings)
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return await build_user_summary(db, user)


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> SessionListResponse:
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == principal.user_id, UserSession.revoked_at.is_(None))
            .order_by(UserSession.last_seen_at.desc())
        )
    ).scalars().all()
    items = [
        SessionItem(
            id=r.id,
            user_agent=r.user_agent,
            ip_address=r.ip_address,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            expires_at=r.expires_at,
            is_current=(r.id == principal.session_id),
        )
        for r in rows
        if (as_utc(r.expires_at) or now) > now
    ]
    return SessionListResponse(sessions=items)


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
async def revoke_session(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    sess = await db.get(UserSession, session_id)
    if sess is None or sess.user_id != principal.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        sess.revoked_reason = "user_revoked"
        await record_audit_event(
            db,
            action="auth.session_revoked",
            resource_type="session",
            resource_id=session_id,
            actor_user_id=principal.user_id,
            actor_role=principal.role.value,
            ip_address=principal.ip_address,
            outcome="allowed",
        )
        await db.commit()
    return MessageResponse(status="ok", detail="Session revoked.")


@router.post("/password/change", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    user = await db.get(User, principal.user_id)
    if user is None or not user.password_hash:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password login is not enabled for this account.")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")

    policy_errors = validate_password_policy(payload.new_password)
    if policy_errors:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=" ".join(policy_errors))

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(payload.new_password)
    user.password_updated_at = now

    # Revoke all OTHER active sessions cleanly after password change
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == principal.user_id,
            UserSession.id != principal.session_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason="password_changed")
    )
    await record_audit_event(
        db,
        action="auth.password_changed",
        resource_type="user",
        resource_id=principal.user_id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
    )
    await db.commit()
    return MessageResponse(status="ok", detail="Password updated and other sessions revoked.")
