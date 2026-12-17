"""Central RBAC & Regional Scope Policy Layer.

Every authorization check (role permissions, regional district/project scopes,
and farmer village/verification gates) is defined and enforced here rather than
scattered ad-hoc conditionals across route handlers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from fastapi import HTTPException, status


class RoleId(StrEnum):
    SUPER_ADMIN = "super_admin"
    WATER_ADMIN = "water_admin"
    ANALYST = "analyst"
    AUDITOR = "auditor"
    FARMER = "farmer"


class Permission(StrEnum):
    PROFILE_SELF = "profile:self"
    USERS_READ = "users:read"
    USERS_WRITE = "users:write"
    SCOPES_MANAGE = "scopes:manage"
    REGIONS_READ = "regions:read"
    REGIONS_WRITE = "regions:write"
    NETWORK_READ = "network:read"
    NETWORK_WRITE = "network:write"
    VILLAGE_SOURCE_SUMMARY = "network:village_source_summary"
    DEMAND_READ = "demand:read"
    DEMAND_WRITE = "demand:write"
    DEMAND_RECOMPUTE = "demand:recompute"
    MODELS_READ = "models:read"
    MODELS_ACTIVATE = "models:activate"
    REQUESTS_READ = "requests:read"
    REQUESTS_CREATE = "requests:create"
    REQUESTS_REVIEW = "requests:review"
    REQUESTS_UPLOAD = "requests:upload"
    ALLOCATIONS_READ = "allocations:read"
    ALLOCATIONS_RUN = "allocations:run"
    ALLOCATIONS_APPROVE = "allocations:approve"
    NOTIFICATIONS_READ = "notifications:read"
    NOTIFICATIONS_WRITE = "notifications:write"
    AUDIT_READ = "audit:read"
    REPORTS_READ = "reports:read"
    SETTINGS_MANAGE = "settings:manage"


ROLE_PERMISSIONS: dict[RoleId, frozenset[Permission]] = {
    RoleId.SUPER_ADMIN: frozenset(
        {
            Permission.PROFILE_SELF,
            Permission.USERS_READ,
            Permission.USERS_WRITE,
            Permission.SCOPES_MANAGE,
            Permission.REGIONS_READ,
            Permission.REGIONS_WRITE,
            Permission.NETWORK_READ,
            Permission.NETWORK_WRITE,
            Permission.VILLAGE_SOURCE_SUMMARY,
            Permission.DEMAND_READ,
            Permission.DEMAND_WRITE,
            Permission.DEMAND_RECOMPUTE,
            Permission.MODELS_READ,
            Permission.REQUESTS_READ,
            Permission.ALLOCATIONS_READ,
            Permission.ALLOCATIONS_RUN,
            Permission.NOTIFICATIONS_READ,
            Permission.NOTIFICATIONS_WRITE,
            Permission.AUDIT_READ,
            Permission.REPORTS_READ,
            Permission.SETTINGS_MANAGE,
        }
    ),
    RoleId.WATER_ADMIN: frozenset(
        {
            Permission.PROFILE_SELF,
            Permission.USERS_READ,
            Permission.USERS_WRITE,  # Can verify farmer details within assigned district scope
            Permission.REGIONS_READ,
            Permission.NETWORK_READ,
            Permission.NETWORK_WRITE,
            Permission.VILLAGE_SOURCE_SUMMARY,
            Permission.DEMAND_READ,
            Permission.DEMAND_WRITE,
            Permission.DEMAND_RECOMPUTE,
            Permission.MODELS_READ,
            Permission.MODELS_ACTIVATE,
            Permission.REQUESTS_READ,
            Permission.REQUESTS_REVIEW,
            Permission.ALLOCATIONS_READ,
            Permission.ALLOCATIONS_RUN,
            Permission.ALLOCATIONS_APPROVE,
            Permission.NOTIFICATIONS_READ,
            Permission.NOTIFICATIONS_WRITE,
            Permission.REPORTS_READ,
        }
    ),
    RoleId.ANALYST: frozenset(
        {
            Permission.PROFILE_SELF,
            Permission.REGIONS_READ,
            Permission.NETWORK_READ,
            Permission.VILLAGE_SOURCE_SUMMARY,
            Permission.DEMAND_READ,
            Permission.DEMAND_RECOMPUTE,
            Permission.MODELS_READ,
            Permission.MODELS_ACTIVATE,
            Permission.ALLOCATIONS_READ,
            Permission.ALLOCATIONS_RUN,
            Permission.NOTIFICATIONS_READ,
            Permission.REPORTS_READ,
        }
    ),
    RoleId.AUDITOR: frozenset(
        {
            Permission.PROFILE_SELF,
            Permission.REGIONS_READ,
            Permission.NETWORK_READ,
            Permission.VILLAGE_SOURCE_SUMMARY,
            Permission.DEMAND_READ,
            Permission.MODELS_READ,
            Permission.ALLOCATIONS_READ,
            Permission.AUDIT_READ,
            Permission.NOTIFICATIONS_READ,
            Permission.REPORTS_READ,
        }
    ),
    RoleId.FARMER: frozenset(
        {
            Permission.PROFILE_SELF,
            Permission.REGIONS_READ,
            Permission.VILLAGE_SOURCE_SUMMARY,
            Permission.DEMAND_READ,
            Permission.REQUESTS_READ,
            Permission.REQUESTS_CREATE,
            Permission.REQUESTS_UPLOAD,
            Permission.ALLOCATIONS_READ,
            Permission.NOTIFICATIONS_READ,
        }
    ),
}


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity + role + regional scopes."""

    user_id: str
    role: RoleId
    session_id: str
    full_name: str
    email: str | None = None
    village_lgd_code: int | None = None
    village_district_lgd_code: int | None = None
    verification_status: str = "pending"
    district_scopes: frozenset[int] = field(default_factory=frozenset)
    project_scopes: frozenset[str] = field(default_factory=frozenset)
    ip_address: str | None = None
    user_agent: str | None = None

    @property
    def is_scoped(self) -> bool:
        """True if admin/analyst/auditor has explicit district or project restrictions."""
        return bool(self.district_scopes or self.project_scopes)

    @property
    def is_verified_farmer(self) -> bool:
        return self.role == RoleId.FARMER and self.verification_status == "verified"

    def has_permission(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, frozenset())


def assert_permission(principal: Principal, permission: Permission) -> None:
    """Raise 403 Forbidden unless principal's role grants `permission`."""
    if not principal.has_permission(permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{principal.role.value}' lacks required permission '{permission.value}'.",
        )


def principal_has_district_scope(principal: Principal, district_lgd_code: int | None) -> bool:
    """Return True if principal is authorized to read/act on the given district."""
    if principal.role == RoleId.FARMER:
        if principal.village_district_lgd_code is None:
            return False
        return district_lgd_code == principal.village_district_lgd_code
    if not principal.district_scopes:
        # Officials with project-only scope cannot access arbitrary districts unless statewide (no scopes)
        return not principal.project_scopes
    if district_lgd_code is None:
        return False
    return district_lgd_code in principal.district_scopes


def assert_district_in_scope(principal: Principal, district_lgd_code: int | None) -> None:
    """Raise 403 Forbidden if a district falls outside the principal's regional scope."""
    if not principal_has_district_scope(principal, district_lgd_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"District LGD {district_lgd_code} is outside your assigned regional scope.",
        )


def assert_project_in_scope(principal: Principal, project_code: str | None) -> None:
    """Raise 403 Forbidden if a project falls outside the principal's regional scope."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers cannot act on project-level resources.",
        )
    if not principal.is_scoped:
        return
    if project_code and project_code in principal.project_scopes:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Project '{project_code}' is outside your assigned regional scope.",
    )


def assert_village_access(
    principal: Principal,
    *,
    village_lgd_code: int,
    district_lgd_code: int | None,
    require_verified_for_operational_write: bool = False,
    is_operational_write: bool = False,
) -> None:
    """Enforce farmer village binding, verification gate, and official district scoping."""
    if principal.role == RoleId.FARMER:
        if principal.village_lgd_code != village_lgd_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Farmers may only view or act on their own linked village.",
            )
        if require_verified_for_operational_write and is_operational_write and not principal.is_verified_farmer:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Land/farmer verification by an administrator is required before submitting operational water requests.",
            )
        return

    assert_district_in_scope(principal, district_lgd_code)
