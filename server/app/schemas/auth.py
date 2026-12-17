"""Authentication, user profile, session, and RBAC administration schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str = Field(min_length=6, max_length=12)


class AdminDemoLoginRequest(BaseModel):
    email: EmailStr


class AdminDemoAccountItem(BaseModel):
    email: str
    full_name: str
    role: str


class AdminDemoAccountsResponse(BaseModel):
    enabled: bool
    accounts: list[AdminDemoAccountItem] = Field(default_factory=list)


class FarmerOTPRequest(BaseModel):
    mobile: str = Field(min_length=8, max_length=20)
    purpose: Literal["login", "register"] = "login"


class FarmerOTPRequestResponse(BaseModel):
    status: str = "otp_sent"
    mobile_masked: str
    expires_in_seconds: int
    provider: str
    dev_otp_code: str | None = None


class FarmerOTPVerifyRequest(BaseModel):
    mobile: str = Field(min_length=8, max_length=20)
    otp_code: str = Field(min_length=4, max_length=10)
    purpose: Literal["login", "register"] = "login"
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    village_lgd_code: int | None = None
    land_parcel_ref: str | None = Field(default=None, max_length=120)
    land_area_acres: float | None = Field(default=None, gt=0, le=5000)


class AuthUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    full_name: str
    email: str | None = None
    mobile_masked: str | None = None
    totp_enabled: bool = False
    village_lgd_code: int | None = None
    village_name_en: str | None = None
    district_lgd_code: int | None = None
    district_name_en: str | None = None
    land_parcel_ref: str | None = None
    land_area_acres: float | None = None
    verification_status: str
    preferred_locale: str = "en"
    farm_profile: dict[str, Any] = Field(default_factory=dict)
    notification_prefs: dict[str, Any] = Field(default_factory=dict)
    accessibility_prefs: dict[str, Any] = Field(default_factory=dict)
    privacy_consent_at: datetime | None = None
    deletion_requested_at: datetime | None = None
    onboarding_completed_at: datetime | None = None
    district_scopes: list[int] = Field(default_factory=list)
    project_scopes: list[str] = Field(default_factory=list)
    is_active: bool = True
    is_demo: bool = False


class AuthSessionResponse(BaseModel):
    user: AuthUserSummary
    csrf_token: str
    session_id: str
    access_expires_at: datetime


class SessionItem(BaseModel):
    id: str
    user_agent: str | None = None
    ip_address: str | None = None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    is_current: bool


class SessionListResponse(BaseModel):
    sessions: list[SessionItem]


class MessageResponse(BaseModel):
    status: str
    detail: str


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    role_id: Literal["super_admin", "water_admin", "analyst", "auditor", "farmer"]
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)
    mobile: str | None = Field(default=None, min_length=8, max_length=20)
    village_lgd_code: int | None = None
    district_scopes: list[int] = Field(default_factory=list)
    project_scopes: list[str] = Field(default_factory=list)
    is_active: bool = True
    is_demo: bool = False


class CreateUserResponse(BaseModel):
    user: AuthUserSummary
    totp_provisioning_uri: str | None = None


class UpdateUserRoleRequest(BaseModel):
    role_id: Literal["super_admin", "water_admin", "analyst", "auditor", "farmer"]


class RegionScopeInput(BaseModel):
    scope_type: Literal["district", "project"]
    district_lgd_code: int | None = None
    project_code: str | None = Field(default=None, max_length=64)


class UpdateUserScopesRequest(BaseModel):
    scopes: list[RegionScopeInput]


class VerifyFarmerRequest(BaseModel):
    decision: Literal["verified", "rejected"]
    notes: str | None = Field(default=None, max_length=500)


class UserListResponse(BaseModel):
    users: list[AuthUserSummary]
    total: int
