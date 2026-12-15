"""Canonical 7-role Keycloak RBAC permissions and tenant bootstrap helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from forgesight.models import Permission, Role, RolePermission, Tenant

CANONICAL_ROLES: tuple[str, ...] = (
    "platform_super_admin",
    "plant_admin",
    "quality_engineer",
    "machine_operator",
    "maintenance_engineer",
    "ml_engineer",
    "compliance_auditor",
)

ROLE_ALIASES: dict[str, str] = {
    "platform-admin": "platform_super_admin",
    "factory_admin": "plant_admin",
    "plant_manager": "plant_admin",
    "operator": "machine_operator",
    "ai_ml_engineer": "ml_engineer",
    "auditor": "compliance_auditor",
}

PERMISSIONS: dict[str, str] = {
    "tenants:manage": "Create and administer tenant workspaces and retention policies",
    "system:config": "Configure global platform settings and inspect cluster diagnostics",
    "users:manage": "Create users and assign plant/zone scoped roles",
    "assets:read": "View plant, line, zone, workstation, and machine assets",
    "assets:write": "Register and update plant, line, zone, and machine assets",
    "streams:read": "View live camera stream status and previews within authorized zones",
    "streams:manage": "Onboard, probe, pause, and simulate live camera streams",
    "terminals:manage": "Register Zone PA/HMI terminals and shift alert email routing",
    "products:read": "View product, component, and batch definitions",
    "products:write": "Manage product, component, and batch definitions",
    "inspections:read": "View inspection records, media, predictions, and Gemini analyses",
    "inspections:write": "Submit inspection images/videos and evidence",
    "reviews:write": "Record final human inspection dispositions and escalations",
    "alerts:read": "View active and historical safety/quality alerts",
    "alerts:acknowledge": "Acknowledge zone alerts and confirm physical machine stop SOP",
    "alerts:resolve": "Close resolved alerts with quality disposition verification",
    "measurements:read": "View process telemetry measurements",
    "measurements:write": "Ingest process telemetry measurements",
    "maintenance:write": "Log machine maintenance and calibration events",
    "associations:write": "Link or retract process measurements on inspections",
    "datasets:read": "View dataset provenance and validation manifests",
    "datasets:write": "Register and validate rights-cleared datasets",
    "models:read": "View AI models, versions, and evaluation reports",
    "models:write": "Register, evaluate, and submit candidate model versions",
    "models:approve": "Approve or retire candidate model versions (SoD gate)",
    "workflows:read": "View investigations, workflows, and notifications",
    "workflows:write": "Create, assign, and transition investigations",
    "approvals:decide": "Approve or reject controlled high-impact actions",
    "audit:read": "Read immutable audit logs, SHA-256 chain verification, and exports",
    "reports:read": "View and export quality and alert SLA reports",
    "intelligence:read": "View fingerprints, forecasts, investigator packets, and memory",
    "intelligence:write": (
        "Generate fingerprints, forecasts, investigator packets, and curate memory"
    ),
    "simulations:run": "Run advisory what-if historical scenario comparisons",
}

ROLE_PERMISSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "platform_super_admin": (
        "Enterprise IT/OT Architect: multi-tenant provisioning, Keycloak sync, global health",
        (
            "tenants:manage",
            "system:config",
            "users:manage",
            "assets:read",
            "audit:read",
            "reports:read",
        ),
    ),
    "plant_admin": (
        "Factory/Plant Manager: topology, camera streams, Zone PA terminals, shift routing",
        (
            "users:manage",
            "assets:read",
            "assets:write",
            "streams:read",
            "streams:manage",
            "terminals:manage",
            "products:read",
            "products:write",
            "inspections:read",
            "alerts:read",
            "measurements:read",
            "datasets:read",
            "models:read",
            "workflows:read",
            "workflows:write",
            "audit:read",
            "reports:read",
        ),
    ),
    "quality_engineer": (
        "Quality Engineer: inspection policies, dispositions, investigations, SoD approvals",
        (
            "assets:read",
            "streams:read",
            "products:read",
            "products:write",
            "inspections:read",
            "inspections:write",
            "reviews:write",
            "alerts:read",
            "alerts:acknowledge",
            "alerts:resolve",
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
    "machine_operator": (
        "Shop-Floor Machine Operator: live zone HMI, stop SOP ack, uploads, sensor linking",
        (
            "assets:read",
            "streams:read",
            "products:read",
            "inspections:read",
            "inspections:write",
            "alerts:read",
            "alerts:acknowledge",
            "measurements:read",
            "associations:write",
            "workflows:read",
        ),
    ),
    "maintenance_engineer": (
        "Reliability/Maintenance Engineer: equipment alerts, telemetry drift, What-If simulations",
        (
            "assets:read",
            "streams:read",
            "products:read",
            "inspections:read",
            "alerts:read",
            "alerts:acknowledge",
            "measurements:read",
            "measurements:write",
            "maintenance:write",
            "workflows:read",
            "workflows:write",
            "intelligence:read",
            "simulations:run",
        ),
    ),
    "ml_engineer": (
        "Industrial AI/CV Engineer: rights-cleared datasets, training/eval, drift, SoD submit",
        (
            "assets:read",
            "streams:read",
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
    "compliance_auditor": (
        "Internal/ISO/IATF Auditor: read-only audit, SHA-256 chains, SLA & lineage exports",
        (
            "assets:read",
            "streams:read",
            "products:read",
            "inspections:read",
            "alerts:read",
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
    "plant_admin",
    "quality_engineer",
    "machine_operator",
    "maintenance_engineer",
    "ml_engineer",
    "compliance_auditor",
)


def normalize_role_name(role_name: str) -> str:
    """Normalize legacy or Keycloak alias role names into the 7 canonical roles."""
    cleaned = role_name.strip()
    return ROLE_ALIASES.get(cleaned, cleaned)


def permissions_for_roles(roles: tuple[str, ...] | list[str]) -> frozenset[str]:
    granted: set[str] = set()
    for role_name in roles:
        canonical = normalize_role_name(role_name)
        entry = ROLE_PERMISSIONS.get(canonical)
        if entry is not None:
            granted.update(entry[1])
    return frozenset(granted)


def ensure_tenant_and_rbac(
    session: Session, tenant_id: str, tenant_name: str | None = None
) -> Tenant:
    """Idempotently ensure the tenant record and canonical 7-role RBAC catalog exist."""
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
