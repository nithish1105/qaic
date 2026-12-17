"""FastAPI dependencies: cookie/session verification, CSRF enforcement, Principal & RBAC policy."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import datetime, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import actor_id_ctx
from app.core.security import decode_access_token, generate_csrf_token, verify_csrf_tokens
from app.db.base import get_db_session
from app.models.auth import Session as UserSession, User, UserRegionScope
from app.models.regions import District, Village
from app.policy.rbac import Permission, Principal, RoleId, assert_permission
from app.schemas.auth import AuthUserSummary
from app.services.audit import record_audit_event
from app.services.redis_client import get_redis


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Set httpOnly access/refresh cookies and double-submit CSRF cookie."""
    secure = bool(settings.cookie_secure)
    samesite = settings.cookie_samesite
    response.set_cookie(
        key=settings.access_cookie_name,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.access_token_ttl_minutes * 60,
        path="/",
        domain=settings.cookie_domain,
    )
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/api/v1/auth",
        domain=settings.cookie_domain,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite=samesite,
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/",
        domain=settings.cookie_domain,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.access_cookie_name, path="/", domain=settings.cookie_domain)
    response.delete_cookie(key=settings.refresh_cookie_name, path="/api/v1/auth", domain=settings.cookie_domain)
    response.delete_cookie(key=settings.csrf_cookie_name, path="/", domain=settings.cookie_domain)


def enforce_csrf_for_cookie_request(request: Request, settings: Settings) -> None:
    """Enforce CSRF header check on state-changing requests authenticated via cookies."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    has_cookie_auth = bool(
        request.cookies.get(settings.access_cookie_name) or request.cookies.get(settings.refresh_cookie_name)
    )
    has_bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
    if has_cookie_auth and not has_bearer:
        csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
        csrf_header = request.headers.get("x-csrf-token")
        if not verify_csrf_tokens(csrf_cookie, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed. Include matching X-CSRF-Token header.",
            )


async def get_redis_dep(settings: Settings = Depends(get_settings)) -> Any:
    return await get_redis(settings)


async def get_current_principal(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """Authenticate caller from httpOnly access cookie (or explicit Bearer token) & verify active DB session."""
    raw_token: str | None = None
    used_cookie = False

    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
    elif settings.access_cookie_name in request.cookies:
        raw_token = request.cookies.get(settings.access_cookie_name)
        used_cookie = True

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if used_cookie:
        enforce_csrf_for_cookie_request(request, settings)

    try:
        payload = decode_access_token(raw_token, settings)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        ) from exc

    user_id = str(payload["sub"])
    session_id = str(payload["sid"])

    db_session = await db.get(UserSession, session_id)
    now = datetime.now(timezone.utc)
    if (
        db_session is None
        or db_session.user_id != user_id
        or db_session.revoked_at is not None
        or (as_utc(db_session.expires_at) or now) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or been revoked.",
        )

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or missing.",
        )

    db_session.last_seen_at = now
    await db.commit()

    scope_rows = (
        await db.execute(select(UserRegionScope).where(UserRegionScope.user_id == user.id))
    ).scalars().all()
    district_scopes = frozenset(int(s.district_lgd_code) for s in scope_rows if s.district_lgd_code is not None)
    project_scopes = frozenset(str(s.project_code) for s in scope_rows if s.project_code)

    village_district_lgd: int | None = None
    if user.village_lgd_code is not None:
        village = await db.get(Village, user.village_lgd_code)
        if village is not None:
            village_district_lgd = village.district_lgd_code

    actor_id_ctx.set(user.id)

    return Principal(
        user_id=user.id,
        role=RoleId(user.role_id),
        session_id=db_session.id,
        full_name=user.full_name,
        email=user.email,
        village_lgd_code=user.village_lgd_code,
        village_district_lgd_code=village_district_lgd,
        verification_status=user.verification_status,
        district_scopes=district_scopes,
        project_scopes=project_scopes,
        ip_address=extract_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


async def get_optional_principal(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Principal | None:
    """Return Principal if valid user session/bearer exists, else None (used for dual device/admin fallback)."""
    try:
        return await get_current_principal(request=request, db=db, settings=settings)
    except HTTPException:
        return None


def require_permission(
    permission: Permission,
) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """Build a FastAPI dependency that enforces RBAC permission and records denials in audit_logs."""

    async def _dependency(
        request: Request,
        principal: Principal = Depends(get_current_principal),
        db: AsyncSession = Depends(get_db_session),
    ) -> Principal:
        try:
            assert_permission(principal, permission)
            return principal
        except HTTPException:
            await record_audit_event(
                db,
                action="rbac.permission_denied",
                resource_type="endpoint",
                resource_id=request.url.path,
                actor_user_id=principal.user_id,
                actor_role=principal.role.value,
                ip_address=principal.ip_address,
                user_agent=principal.user_agent,
                outcome="denied",
                details={"required_permission": permission.value, "method": request.method},
            )
            await db.commit()
            raise

    return _dependency


async def build_user_summary(db: AsyncSession, user: User) -> AuthUserSummary:
    """Hydrate AuthUserSummary with scope lists and village/district names."""
    scope_rows = (
        await db.execute(select(UserRegionScope).where(UserRegionScope.user_id == user.id))
    ).scalars().all()
    district_scopes = sorted(int(s.district_lgd_code) for s in scope_rows if s.district_lgd_code is not None)
    project_scopes = sorted(str(s.project_code) for s in scope_rows if s.project_code)

    village_name: str | None = None
    dist_lgd: int | None = None
    dist_name: str | None = None
    if user.village_lgd_code is not None:
        v = await db.get(Village, user.village_lgd_code)
        if v is not None:
            village_name = v.name_en
            dist_lgd = v.district_lgd_code
            d = await db.get(District, v.district_lgd_code)
            if d is not None:
                dist_name = d.name_en

    return AuthUserSummary(
        id=user.id,
        role=user.role_id,
        full_name=user.full_name,
        email=user.email,
        mobile_masked=user.mobile_masked,
        totp_enabled=user.totp_enabled,
        village_lgd_code=user.village_lgd_code,
        village_name_en=village_name,
        district_lgd_code=dist_lgd,
        district_name_en=dist_name,
        land_parcel_ref=user.land_parcel_ref,
        land_area_acres=user.land_area_acres,
        verification_status=user.verification_status,
        preferred_locale=getattr(user, "preferred_locale", "en") or "en",
        farm_profile=getattr(user, "farm_profile_json", None) or {},
        notification_prefs=getattr(user, "notification_prefs_json", None) or {},
        accessibility_prefs=getattr(user, "accessibility_prefs_json", None) or {},
        privacy_consent_at=getattr(user, "privacy_consent_at", None),
        deletion_requested_at=getattr(user, "deletion_requested_at", None),
        onboarding_completed_at=getattr(user, "onboarding_completed_at", None),
        district_scopes=district_scopes,
        project_scopes=project_scopes,
        is_active=user.is_active,
        is_demo=user.is_demo,
    )


def ensure_csrf_cookie(request: Request, response: Response, settings: Settings) -> str:
    """Return current CSRF cookie value or issue a fresh one."""
    token = request.cookies.get(settings.csrf_cookie_name) or generate_csrf_token()
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        httponly=False,
        secure=bool(settings.cookie_secure),
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/",
        domain=settings.cookie_domain,
    )
    return token
