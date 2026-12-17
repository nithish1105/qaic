"""User administration, RBAC role & regional scope management, and farmer land verification."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import as_utc, build_user_summary, require_permission
from app.core.config import Settings, get_settings
from app.core.security import (
    build_totp_uri,
    encrypt_pii,
    generate_totp_secret,
    hash_password,
    mask_mobile,
    mobile_blind_index,
    normalize_indian_mobile,
    validate_password_policy,
)
from app.db.base import get_db_session
from app.models.auth import Session as UserSession, User, UserRegionScope
from app.models.operations import Notification
from app.models.regions import District, Village
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_permission,
    principal_has_district_scope,
)
from app.schemas.admin import TwoFactorResetResponse, UserStatusUpdateRequest
from app.schemas.auth import (
    AuthUserSummary,
    CreateUserRequest,
    CreateUserResponse,
    MessageResponse,
    SessionItem,
    SessionListResponse,
    UpdateUserRoleRequest,
    UpdateUserScopesRequest,
    UserListResponse,
    VerifyFarmerRequest,
)
from app.services.audit import record_audit_event
from app.services.notifications import dispatch_farmer_notification

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=UserListResponse)
async def list_users(
    role: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.USERS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> UserListResponse:
    stmt = select(User).order_by(User.created_at.desc())
    if role:
        stmt = stmt.where(User.role_id == role)
    if verification_status:
        stmt = stmt.where(User.verification_status == verification_status)

    rows = (await db.execute(stmt)).scalars().all()
    summaries: list[AuthUserSummary] = []
    for u in rows:
        # Water admins only view farmers in their assigned districts (or all farmers when unscoped)
        if principal.role == RoleId.WATER_ADMIN:
            if u.role_id != RoleId.FARMER.value:
                continue
            summary = await build_user_summary(db, u)
            if principal.is_scoped and not principal_has_district_scope(principal, summary.district_lgd_code):
                continue
            summaries.append(summary)
        else:
            summaries.append(await build_user_summary(db, u))

    return UserListResponse(users=summaries, total=len(summaries))


@router.post("", response_model=CreateUserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: CreateUserRequest,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> CreateUserResponse:
    """Create a user with role & regional scopes (super_admin only)."""
    now = datetime.now(timezone.utc)
    totp_uri: str | None = None

    if payload.role_id == RoleId.FARMER.value:
        if not payload.mobile or payload.village_lgd_code is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Farmer account requires mobile and village_lgd_code.",
            )
        village = await db.get(Village, payload.village_lgd_code)
        if village is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown village_lgd_code.")
        m_e164 = normalize_indian_mobile(payload.mobile)
        m_hash = mobile_blind_index(m_e164, settings)
        user = User(
            role_id=payload.role_id,
            full_name=payload.full_name,
            mobile_encrypted=encrypt_pii(m_e164, settings),
            mobile_hash=m_hash,
            mobile_masked=mask_mobile(m_e164),
            village_lgd_code=village.lgd_code,
            verification_status="pending",
            is_demo=payload.is_demo,
        )
    else:
        if not payload.email or not payload.password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Official accounts require email and password.",
            )
        pw_errors = validate_password_policy(payload.password)
        if pw_errors:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=" ".join(pw_errors))

        email_norm = payload.email.strip().lower()
        existing = (await db.execute(select(User).where(User.email == email_norm))).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered.")

        totp_secret = generate_totp_secret()
        totp_uri = build_totp_uri(totp_secret, email_norm)
        user = User(
            role_id=payload.role_id,
            full_name=payload.full_name,
            email=email_norm,
            password_hash=hash_password(payload.password),
            totp_secret_encrypted=encrypt_pii(totp_secret, settings),
            totp_enabled=True,
            verification_status="verified",
            verified_by=principal.user_id,
            verified_at=now,
            password_updated_at=now,
            is_demo=payload.is_demo,
        )

    db.add(user)
    await db.flush()

    for dist_lgd in payload.district_scopes:
        if await db.get(District, dist_lgd) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown district LGD {dist_lgd}.")
        db.add(
            UserRegionScope(
                user_id=user.id,
                scope_type="district",
                district_lgd_code=dist_lgd,
                assigned_by=principal.user_id,
            )
        )
    for proj_code in payload.project_scopes:
        db.add(
            UserRegionScope(
                user_id=user.id,
                scope_type="project",
                project_code=proj_code,
                assigned_by=principal.user_id,
            )
        )

    await record_audit_event(
        db,
        action="users.created",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"role_id": user.role_id, "district_scopes": payload.district_scopes},
    )
    await db.commit()
    return CreateUserResponse(user=await build_user_summary(db, user), totp_provisioning_uri=totp_uri)


@router.patch("/{user_id}/role", response_model=AuthUserSummary)
async def update_user_role(
    user_id: str,
    payload: UpdateUserRoleRequest,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> AuthUserSummary:
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    old_role = target.role_id
    target.role_id = payload.role_id
    await record_audit_event(
        db,
        action="users.role_updated",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"from": old_role, "to": payload.role_id},
    )
    await db.commit()
    return await build_user_summary(db, target)


@router.put("/{user_id}/scopes", response_model=AuthUserSummary)
async def replace_user_scopes(
    user_id: str,
    payload: UpdateUserScopesRequest,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> AuthUserSummary:
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    old_scopes = (
        await db.execute(select(UserRegionScope).where(UserRegionScope.user_id == target.id))
    ).scalars().all()
    for s in old_scopes:
        await db.delete(s)
    await db.flush()

    for item in payload.scopes:
        if item.scope_type == "district":
            if item.district_lgd_code is None or await db.get(District, item.district_lgd_code) is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid district_lgd_code {item.district_lgd_code}.",
                )
            db.add(
                UserRegionScope(
                    user_id=target.id,
                    scope_type="district",
                    district_lgd_code=item.district_lgd_code,
                    assigned_by=principal.user_id,
                )
            )
        else:
            if not item.project_code:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="project_code is required.")
            db.add(
                UserRegionScope(
                    user_id=target.id,
                    scope_type="project",
                    project_code=item.project_code,
                    assigned_by=principal.user_id,
                )
            )

    await record_audit_event(
        db,
        action="users.scopes_updated",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"scopes": [s.model_dump() for s in payload.scopes]},
    )
    await db.commit()
    return await build_user_summary(db, target)


@router.post("/{user_id}/verify-farmer", response_model=AuthUserSummary)
async def verify_farmer(
    user_id: str,
    payload: VerifyFarmerRequest,
    principal: Principal = Depends(require_permission(Permission.USERS_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> AuthUserSummary:
    """Verify or reject a farmer's village/land linkage (respects admin district scope)."""
    assert_permission(principal, Permission.USERS_WRITE)
    target = await db.get(User, user_id)
    if target is None or target.role_id != RoleId.FARMER.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farmer account not found.")

    district_lgd: int | None = None
    if target.village_lgd_code is not None:
        v = await db.get(Village, target.village_lgd_code)
        if v is not None:
            district_lgd = v.district_lgd_code

    assert_district_in_scope(principal, district_lgd)

    now = datetime.now(timezone.utc)
    target.verification_status = payload.decision
    target.verified_by = principal.user_id
    target.verified_at = now

    await dispatch_farmer_notification(
        db,
        recipient=target,
        template_key="allocation_published",
        category="verification",
        reference_type="user",
        reference_id=target.id,
        is_urgent=True,
        run="",
        note=payload.notes or f"Land/village verification status updated to {payload.decision}.",
        title=f"Farmer verification {payload.decision}",
        body=payload.notes or f"Your land/village registration status was updated to {payload.decision}.",
    )

    await record_audit_event(
        db,
        action="users.farmer_verified",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"decision": payload.decision, "notes": payload.notes},
    )
    await db.commit()
    return await build_user_summary(db, target)


@router.patch("/{user_id}/status", response_model=AuthUserSummary)
async def update_user_active_status(
    user_id: str,
    payload: UserStatusUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> AuthUserSummary:
    """Activate or deactivate an account; deactivating immediately revokes active sessions."""
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == principal.user_id and not payload.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Administrators cannot deactivate their own active account.")

    before = target.is_active
    target.is_active = payload.is_active
    if not payload.is_active:
        now = datetime.now(timezone.utc)
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="account_deactivated")
        )

    await record_audit_event(
        db,
        action="users.status_updated",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": {"is_active": before}, "after": {"is_active": payload.is_active}, "reason": payload.reason},
    )
    await db.commit()
    return await build_user_summary(db, target)


@router.post("/{user_id}/reset-2fa", response_model=TwoFactorResetResponse)
async def reset_user_2fa(
    user_id: str,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> TwoFactorResetResponse:
    """Rotate TOTP secret and revoke existing sessions for an administrator (super_admin only)."""
    target = await db.get(User, user_id)
    if target is None or target.role_id == RoleId.FARMER.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Official account not found.")

    new_secret = generate_totp_secret()
    uri = build_totp_uri(new_secret, target.email or target.full_name)
    now = datetime.now(timezone.utc)
    target.totp_secret_encrypted = encrypt_pii(new_secret, settings)
    target.totp_enabled = True

    active_sessions = (
        await db.execute(
            select(UserSession).where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
        )
    ).scalars().all()
    for sess in active_sessions:
        sess.revoked_at = now
        sess.revoked_reason = "admin_2fa_reset"

    await record_audit_event(
        db,
        action="users.2fa_reset",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"sessions_revoked": len(active_sessions)},
    )
    await db.commit()
    return TwoFactorResetResponse(
        user_id=target.id,
        email=target.email,
        totp_secret=new_secret,
        totp_provisioning_uri=uri,
        sessions_revoked=len(active_sessions),
    )


@router.get("/{user_id}/sessions", response_model=SessionListResponse)
async def list_target_user_sessions(
    user_id: str,
    _principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> SessionListResponse:
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
            .order_by(UserSession.last_seen_at.desc())
        )
    ).scalars().all()
    return SessionListResponse(
        sessions=[
            SessionItem(
                id=r.id,
                user_agent=r.user_agent,
                ip_address=r.ip_address,
                created_at=r.created_at,
                last_seen_at=r.last_seen_at,
                expires_at=r.expires_at,
                is_current=False,
            )
            for r in rows
            if (as_utc(r.expires_at) or now) > now
        ]
    )


@router.delete("/{user_id}/sessions", response_model=MessageResponse)
async def force_signout_target_user(
    user_id: str,
    principal: Principal = Depends(require_permission(Permission.SCOPES_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(UserSession).where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
        )
    ).scalars().all()
    for s in rows:
        s.revoked_at = now
        s.revoked_reason = "force_signout_by_super_admin"
    await record_audit_event(
        db,
        action="users.force_signout",
        resource_type="user",
        resource_id=target.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"sessions_revoked": len(rows)},
    )
    await db.commit()
    return MessageResponse(status="ok", detail=f"Revoked {len(rows)} active session(s) for {target.full_name}.")
