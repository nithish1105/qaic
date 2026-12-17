"""Identity, RBAC roles, regional scopes, rotating sessions, and OTP attempt tracking."""

from __future__ import annotations

from datetime import datetime

from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.regions import JSONType, _utcnow, _uuid_str


class Role(Base):
    """RBAC role catalog."""

    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint(
            "id IN ('super_admin', 'water_admin', 'analyst', 'auditor', 'farmer')",
            name="valid_role_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)


class User(Base):
    """Authenticated user (Admin/Official or Farmer)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="valid_verification_status",
        ),
        Index("ix_users_role_id", "role_id"),
        Index("ix_users_village_lgd", "village_lgd_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)

    # Admin / analyst / auditor credentials
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Farmer credentials (encrypted at rest + deterministic HMAC blind index for lookup)
    mobile_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    mobile_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    mobile_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Farmer land / village linking & preferences / privacy
    village_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("villages.lgd_code", ondelete="SET NULL"),
        nullable=True,
    )
    land_parcel_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    land_area_acres: Mapped[float | None] = mapped_column(Float, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    verified_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    preferred_locale: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    farm_profile_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    notification_prefs_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    accessibility_prefs_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    privacy_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Account security state
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    scopes: Mapped[list[UserRegionScope]] = relationship(
        foreign_keys="UserRegionScope.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserRegionScope(Base):
    """Restricts admins/analysts/auditors to specific districts or irrigation projects."""

    __tablename__ = "user_region_scopes"
    __table_args__ = (
        CheckConstraint("scope_type IN ('district', 'project')", name="valid_scope_type"),
        CheckConstraint(
            "(scope_type = 'district' AND district_lgd_code IS NOT NULL) OR "
            "(scope_type = 'project' AND project_code IS NOT NULL)",
            name="scope_target_present",
        ),
        Index("ix_user_scopes_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(24), nullable=False)
    district_lgd_code: Mapped[int | None] = mapped_column(
        ForeignKey("districts.lgd_code", ondelete="CASCADE"),
        nullable=True,
    )
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[User] = relationship(foreign_keys=[user_id], back_populates="scopes")


class Session(Base):
    """Refresh-token session supporting token rotation, reuse detection, and revocation."""

    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_user_active", "user_id", "revoked_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_family_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)


class OTPAttempt(Base):
    """Audit/history record for mobile OTP verification attempts."""

    __tablename__ = "otp_attempts"
    __table_args__ = (
        CheckConstraint("purpose IN ('login', 'register')", name="otp_purpose"),
        Index("ix_otp_mobile_hash", "mobile_hash", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    mobile_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    attempts_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
