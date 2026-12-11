"""Canonical RBAC roles, permissions, and tenant bootstrap helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from forgesight.models import Permission, Role, RolePermission, Tenant

PERMISSIONS: dict[str, str] = {
    "tenants:manage": "Create and administer tenant workspaces",
    "users:manage": "Create users and assign scoped roles",
    "assets:read": "View plant, line, workstation, and machine assets",
    "assets:write": "Register and update plant assets",
    "products:read": "View product, component, and batch definitions",
    "products:write": "Manage product, component, and batch definitions",
    "inspections:read": "View inspection records, images, and predictions",
    "inspections:write": "Submit inspection observations and evidence",
    "reviews:write": "Record human inspection dispositions and feedback",
    "measurements:read": "View process telemetry measurements",
    "measurements:write": "Ingest process telemetry measurements",
    "associations:write": "Link or retract process measurements on inspections",
    "datasets:read": "View dataset provenance and validation manifests",
    "datasets:write": "Register and validate datasets",
    "models:read": "View AI models, versions, and evaluation reports",
    "models:write": "Register and evaluate candidate model versions",
    "models:approve": "Approve or retire model versions",
    "workflows:read": "View investigations, workflows, and notifications",
    "workflows:write": "Create, assign, and transition investigations",
    "approvals:decide": "Approve or reject controlled high-impact actions",
    "audit:read": "Read immutable audit logs and exports",
    "reports:read": "View and export quality reports",
    "intelligence:read": "View fingerprints, forecasts, investigator packets, and memory",
    "intelligence:write": (
        "Generate fingerprints, forecasts, investigator packets, and curate memory"
    ),
    "simulations:run": "Run advisory what-if historical scenario comparisons",
}

ROLE_PERMISSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "platform_super_admin": (
        "Platform provisioning and tenant governance",
        ("tenants:manage", "users:manage", "assets:read", "audit:read", "reports:read"),
    ),
    "factory_admin": (
        "Plant configuration, asset hierarchy, and local user administration",
        (
            "users:manage",
            "assets:read",
            "assets:write",
            "products:read",
            "products:write",
            "inspections:read",
            "measurements:read",
            "datasets:read",
            "models:read",
            "workflows:read",
            "workflows:write",
            "audit:read",
            "reports:read",
        ),
    ),
    "plant_manager": (
        "Plant operations visibility, reports, and escalations",
        (
            "assets:read",
            "products:read",
            "inspections:read",
            "measurements:read",
            "models:read",
            "workflows:read",
            "workflows:write",
            "approvals:decide",
            "reports:read",
            "intelligence:read",
        ),
    ),
    "quality_engineer": (
        "Inspection policy, review dispositions, investigations, and approvals",
        (
            "assets:read",
            "products:read",
            "products:write",
            "inspections:read",
            "inspections:write",
            "reviews:write",
            "measurements:read",
            "associations:write",
            "datasets:read",
            "models:read",
            "models:approve",
            "workflows:read",
            "workflows:write",
            "approvals:decide",
            "audit:read",
            "reports:read",
            "intelligence:read",
            "intelligence:write",
            "simulations:run",
        ),
    ),
    "operator": (
        "Station evidence submission, alert review, and local context assertion",
        (
            "assets:read",
            "products:read",
            "inspections:read",
            "inspections:write",
            "reviews:write",
            "measurements:read",
            "associations:write",
            "workflows:read",
        ),
    ),
    "maintenance_engineer": (
        "Machine telemetry, maintenance records, and drift investigation",
        (
            "assets:read",
            "products:read",
            "inspections:read",
            "measurements:read",
            "measurements:write",
            "workflows:read",
            "workflows:write",
            "intelligence:read",
            "simulations:run",
        ),
    ),
    "ai_ml_engineer": (
        "Dataset provenance, model training, evaluation, and drift monitoring",
        (
            "assets:read",
            "products:read",
            "inspections:read",
            "measurements:read",
            "datasets:read",
            "datasets:write",
            "models:read",
            "models:write",
            "intelligence:read",
            "intelligence:write",
            "simulations:run",
        ),
    ),
    "auditor": (
        "Read-only access to audit trails, lineage, approvals, and quality reports",
        (
            "assets:read",
            "products:read",
            "inspections:read",
            "measurements:read",
            "datasets:read",
            "models:read",
            "workflows:read",
            "audit:read",
            "reports:read",
            "intelligence:read",
        ),
    ),
}

BOOTSTRAP_ROLES: tuple[str, ...] = (
    "factory_admin",
    "quality_engineer",
    "operator",
    "maintenance_engineer",
    "ai_ml_engineer",
    "auditor",
)


def permissions_for_roles(roles: tuple[str, ...] | list[str]) -> frozenset[str]:
    granted: set[str] = set()
    for role_name in roles:
        entry = ROLE_PERMISSIONS.get(role_name)
        if entry is not None:
            granted.update(entry[1])
    return frozenset(granted)


def ensure_tenant_and_rbac(
    session: Session, tenant_id: str, tenant_name: str | None = None
) -> Tenant:
    """Idempotently ensure the tenant record and canonical RBAC catalog exist."""
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        tenant = Tenant(id=tenant_id, name=tenant_name or f"Workspace {tenant_id}", status="active")
        session.add(tenant)

    existing_perms = {
        perm.code: perm for perm in session.scalars(select(Permission)).all()
    }
    for code, desc in PERMISSIONS.items():
        if code not in existing_perms:
            perm = Permission(code=code, description=desc)
            session.add(perm)
            existing_perms[code] = perm

    existing_roles = {role.name: role for role in session.scalars(select(Role)).all()}
    for role_name, (desc, _) in ROLE_PERMISSIONS.items():
        if role_name not in existing_roles:
            role = Role(name=role_name, description=desc)
            session.add(role)
            existing_roles[role_name] = role

    session.flush()

    existing_links = {
        (link.role_id, link.permission_id)
        for link in session.scalars(select(RolePermission)).all()
    }
    for role_name, (_, perm_codes) in ROLE_PERMISSIONS.items():
        role_id = existing_roles[role_name].id
        for code in perm_codes:
            perm_id = existing_perms[code].id
            if (role_id, perm_id) not in existing_links:
                session.add(RolePermission(role_id=role_id, permission_id=perm_id))
                existing_links.add((role_id, perm_id))

    return tenant
