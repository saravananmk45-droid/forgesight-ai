"""Deterministic root Platform Super Admin seeding on startup."""

from __future__ import annotations

import json
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from forgesight.config import Settings
from forgesight.models import AuditEvent, Role, UserAccount, UserRoleAssignment
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.security import hash_password, verify_password

ROOT_SUPER_ADMIN_EMAIL = "saravananmk010@gmail.com"


def _root_admin_initial_password() -> str:
    return os.getenv("FORGESIGHT_ROOT_SUPER_ADMIN_PASSWORD") or "Saravanan@123"


def seed_root_super_admin(session: Session, settings: Settings) -> UserAccount:
    """Idempotently seed `saravananmk010@gmail.com` as active `platform_super_admin`."""
    ensure_tenant_and_rbac(session, settings.tenant_id)
    session.flush()

    existing = (
        session.scalars(
            select(UserAccount).where(
                UserAccount.tenant_id == settings.tenant_id,
                func.lower(UserAccount.email) == ROOT_SUPER_ADMIN_EMAIL,
            )
        )
        .unique()
        .first()
    )
    super_role = session.scalar(select(Role).where(Role.name == "platform_super_admin"))
    if super_role is None:
        raise RuntimeError("platform_super_admin role missing after RBAC ensure")

    initial_password = _root_admin_initial_password()
    if existing is None:
        user = UserAccount(
            tenant_id=settings.tenant_id,
            username=ROOT_SUPER_ADMIN_EMAIL,
            email=ROOT_SUPER_ADMIN_EMAIL,
            display_name="Saravanan M K",
            email_verified=True,
            password_hash=hash_password(initial_password),
            status="active",
            employee_id="FS-ROOT-001",
            department="Enterprise Platform & OT Security",
            designation="Platform Super Admin",
            plant_id="PLANT-01",
            zone_ids_json=json.dumps(["ZONE-STAMP-01", "ZONE-WELD-02"]),
            shift="day_a",
            profile_completed=False,
            keycloak_sync_status="pending",
        )
        session.add(user)
        session.flush()
        session.add(
            UserRoleAssignment(
                tenant_id=settings.tenant_id,
                user_id=user.id,
                role_id=super_role.id,
                assigned_by="system.bootstrap",
            )
        )
        session.add(
            AuditEvent(
                tenant_id=settings.tenant_id,
                actor="system.bootstrap",
                action="user.seeded.super_admin",
                target_id=ROOT_SUPER_ADMIN_EMAIL,
            )
        )
        session.flush()
        return user

    if not verify_password(initial_password, existing.password_hash):
        existing.password_hash = hash_password(initial_password)
        session.flush()

    has_role = session.scalar(
        select(UserRoleAssignment).where(
            UserRoleAssignment.tenant_id == settings.tenant_id,
            UserRoleAssignment.user_id == existing.id,
            UserRoleAssignment.role_id == super_role.id,
        )
    )
    if has_role is None:
        session.add(
            UserRoleAssignment(
                tenant_id=settings.tenant_id,
                user_id=existing.id,
                role_id=super_role.id,
                assigned_by="system.bootstrap",
            )
        )
        session.flush()
    return existing
