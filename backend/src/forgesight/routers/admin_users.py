"""Platform Super Admin user provisioning & Keycloak Admin REST synchronization router."""

from __future__ import annotations

import json
import secrets

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings
from forgesight.models import Role, Tenant, UserAccount, UserRoleAssignment
from forgesight.rbac import ROLE_PERMISSIONS, ensure_tenant_and_rbac, normalize_role_name
from forgesight.routers.deps import SessionDep, SuperAdminDep
from forgesight.schemas import AdminProvisionUserRequest, UserRead
from forgesight.security import hash_password
from forgesight.services.audit_chain import record_chained_audit
from forgesight.services.keycloak_admin import provision_keycloak_user

router = APIRouter()


_ROLE_DISPLAY_PRIORITY: dict[str, int] = {
    "platform_super_admin": 0,
    "plant_admin": 1,
    "quality_engineer": 2,
    "machine_operator": 3,
    "maintenance_engineer": 4,
    "ml_engineer": 5,
    "compliance_auditor": 6,
}


def _ordered_user_roles(user: UserAccount) -> list[str]:
    unique_roles = {assignment.role.name for assignment in user.role_assignments}
    return sorted(unique_roles, key=lambda name: (_ROLE_DISPLAY_PRIORITY.get(name, 99), name))


def parse_zone_ids(zone_ids_json: str | None) -> list[str]:
    """Decode a persisted JSON zone array into a clean list of zone strings."""
    try:
        parsed_zones = json.loads(zone_ids_json or "[]")
        # pyrefly: ignore[unnecessary-type-conversion]
        return [str(zone) for zone in parsed_zones if isinstance(zone, str)]
    except (ValueError, TypeError):
        return []


def serialize_user_read(
    user: UserAccount, *, keycloak_sync_detail: str | None = None
) -> UserRead:
    """Serialize a `UserAccount` ORM instance and its loaded roles into `UserRead`."""
    roles = _ordered_user_roles(user)
    zones = parse_zone_ids(user.zone_ids_json)
    return UserRead(
        id=user.id,
        tenant_id=user.tenant_id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        status=user.status,
        roles=roles,
        created_at=user.created_at,
        employee_id=user.employee_id,
        phone_number=user.phone_number,
        department=user.department,
        designation=user.designation,
        plant_id=user.plant_id,
        zone_ids=zones,
        shift=user.shift,
        profile_completed=user.profile_completed,
        keycloak_user_id=user.keycloak_user_id,
        keycloak_sync_status=user.keycloak_sync_status,
        keycloak_sync_detail=keycloak_sync_detail,
    )


def fetch_user_with_roles(
    session: Session, user_id: str, *, tenant_id: str | None = None
) -> UserAccount | None:
    """Load a user account with its role assignments eagerly populated."""
    stmt = (
        select(UserAccount)
        .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
        .where(UserAccount.id == user_id)
    )
    if tenant_id is not None:
        stmt = stmt.where(UserAccount.tenant_id == tenant_id)
    return session.scalars(stmt).unique().first()


@router.get("/admin/users", response_model=list[UserRead])
def admin_list_all_users(session: SessionDep, _principal: SuperAdminDep) -> list[UserRead]:
    """Return every provisioned user account across all tenants for Super Admins."""
    users = (
        session.scalars(
            select(UserAccount)
            .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
            .order_by(UserAccount.created_at.desc(), UserAccount.username.asc())
        )
        .unique()
        .all()
    )
    return [serialize_user_read(user) for user in users]


@router.post("/admin/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def admin_provision_user(
    payload: AdminProvisionUserRequest,
    request: Request,
    session: SessionDep,
    principal: SuperAdminDep,
) -> UserRead:
    """Provision a role-assigned local and Keycloak user account as Super Admin."""
    settings: Settings = request.app.state.settings
    target_tenant_id = (payload.tenant_id or principal.tenant_id or settings.tenant_id).strip()
    canonical_role = normalize_role_name(payload.role)
    if canonical_role not in ROLE_PERMISSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported role '{payload.role}'",
        )

    ensure_tenant_and_rbac(session, target_tenant_id)
    if session.get(Tenant, target_tenant_id) is None:
        session.add(
            Tenant(id=target_tenant_id, name=f"Workspace {target_tenant_id}", status="active")
        )
        session.flush()

    normalized_email = payload.email.strip().lower()
    existing = session.scalars(
        select(UserAccount).where(
            UserAccount.tenant_id == target_tenant_id,
            func.lower(UserAccount.email) == normalized_email,
        )
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"User with email '{normalized_email}' already exists in tenant "
                f"'{target_tenant_id}'"
            ),
        )

    role_row = session.scalar(select(Role).where(Role.name == canonical_role))
    if role_row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Canonical role '{canonical_role}' is missing from RBAC table",
        )

    zones = [z.strip() for z in payload.zone_ids if z.strip()] or ["ZONE-STAMP-01"]
    clean_plant_id = payload.plant_id.strip() or "PLANT-01"
    clean_department = payload.department.strip() or None
    sync_result = provision_keycloak_user(
        email=normalized_email,
        username=normalized_email,
        full_name=payload.full_name.strip(),
        role=canonical_role,
        tenant_id=target_tenant_id,
        plant_id=clean_plant_id,
        zone_ids=zones,
        department=clean_department,
        shift=payload.shift,
        settings=settings,
        password=payload.password,
        sync_override=getattr(request.app.state, "keycloak_admin_sync", None),
    )

    user = UserAccount(
        tenant_id=target_tenant_id,
        username=normalized_email,
        email=normalized_email,
        display_name=payload.full_name.strip(),
        email_verified=True,
        password_hash=hash_password(payload.password),
        status="active",
        employee_id=(payload.employee_id or f"EMP-{secrets.token_hex(3).upper()}").strip(),
        phone_number=(payload.phone_number or "").strip() or None,
        department=clean_department,
        designation=payload.designation.strip() or canonical_role.replace("_", " ").title(),
        plant_id=clean_plant_id,
        zone_ids_json=json.dumps(zones),
        shift=payload.shift,
        profile_completed=False,
        keycloak_user_id=sync_result.keycloak_user_id,
        keycloak_sync_status=sync_result.status,
    )
    session.add(user)
    try:
        session.flush()
        session.add(
            UserRoleAssignment(
                tenant_id=target_tenant_id,
                user_id=user.id,
                role_id=role_row.id,
                assigned_by=principal.actor,
            )
        )
        record_chained_audit(
            session,
            tenant_id=target_tenant_id,
            actor=principal.actor,
            action="admin.user.provisioned",
            target_id=f"{normalized_email}:{canonical_role}:{sync_result.status}",
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email or username already exists",
        ) from exc

    stored = fetch_user_with_roles(session, user.id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Provisioned user could not be loaded",
        )
    return serialize_user_read(stored, keycloak_sync_detail=sync_result.detail)


@router.post("/admin/users/{user_id}/sync-keycloak", response_model=UserRead)
def admin_resync_user_keycloak(
    user_id: str,
    request: Request,
    session: SessionDep,
    principal: SuperAdminDep,
) -> UserRead:
    """Retry or refresh Keycloak Admin REST provisioning for an existing user."""
    settings: Settings = request.app.state.settings
    user = fetch_user_with_roles(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    roles = _ordered_user_roles(user)
    primary_role = normalize_role_name(roles[0]) if roles else "machine_operator"
    zones = parse_zone_ids(user.zone_ids_json)

    sync_result = provision_keycloak_user(
        email=user.email,
        username=user.username,
        full_name=user.display_name,
        role=primary_role,
        tenant_id=user.tenant_id,
        plant_id=user.plant_id,
        zone_ids=zones,
        department=user.department,
        shift=user.shift,
        settings=settings,
        sync_override=getattr(request.app.state, "keycloak_admin_sync", None),
    )
    user.keycloak_user_id = sync_result.keycloak_user_id or user.keycloak_user_id
    user.keycloak_sync_status = sync_result.status
    record_chained_audit(
        session,
        tenant_id=user.tenant_id,
        actor=principal.actor,
        action="admin.user.keycloak_resync",
        target_id=f"{user.email}:{sync_result.status}",
    )
    session.commit()
    refreshed = fetch_user_with_roles(session, user.id)
    if refreshed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return serialize_user_read(refreshed, keycloak_sync_detail=sync_result.detail)
