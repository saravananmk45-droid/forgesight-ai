"""Shared FastAPI dependencies and audit helpers for modular Stage 2+ routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from forgesight.db import get_session
from forgesight.security import (
    AuthPrincipal,
    require_any_permission,
    require_permissions,
    require_principal,
    require_super_admin,
)

SessionDep = Annotated[Session, Depends(get_session)]
PrincipalDep = Annotated[AuthPrincipal, Depends(require_principal)]
AssetsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("assets:read"))]
AssetsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("assets:write"))]
StreamsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("streams:read"))]
StreamsManageDep = Annotated[AuthPrincipal, Depends(require_permissions("streams:manage"))]
TerminalsManageDep = Annotated[AuthPrincipal, Depends(require_permissions("terminals:manage"))]
ProductsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("products:read"))]
ProductsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("products:write"))]
InspectionsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("inspections:read"))]
InspectionsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("inspections:write"))]
ReviewsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("reviews:write"))]
AlertsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("alerts:read"))]
AlertsAckDep = Annotated[AuthPrincipal, Depends(require_permissions("alerts:acknowledge"))]
AlertsResolveDep = Annotated[AuthPrincipal, Depends(require_permissions("alerts:resolve"))]
MeasurementsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("measurements:read"))]
MeasurementsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("measurements:write"))]
MaintenanceWriteDep = Annotated[
    AuthPrincipal,
    Depends(require_any_permission("maintenance:write", "assets:write")),
]
AssociationsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("associations:write"))]
DatasetsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("datasets:read"))]
DatasetsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("datasets:write"))]
ModelsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("models:read"))]
ModelsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("models:write"))]
ModelsApproveDep = Annotated[AuthPrincipal, Depends(require_permissions("models:approve"))]
ModelsLifecycleDep = Annotated[
    AuthPrincipal, Depends(require_any_permission("models:write", "models:approve"))
]
WorkflowsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("workflows:read"))]
WorkflowsWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("workflows:write"))]
ApprovalsReadDep = Annotated[
    AuthPrincipal,
    Depends(
        require_any_permission("approvals:decide", "models:read", "workflows:read", "audit:read")
    ),
]
ApprovalsRequestDep = Annotated[
    AuthPrincipal,
    Depends(
        require_any_permission(
            "approvals:decide", "models:write", "workflows:write", "intelligence:write"
        )
    ),
]
ApprovalsDecideDep = Annotated[AuthPrincipal, Depends(require_permissions("approvals:decide"))]
AuditReadDep = Annotated[AuthPrincipal, Depends(require_permissions("audit:read"))]
ReportsReadDep = Annotated[AuthPrincipal, Depends(require_permissions("reports:read"))]
UsersManageDep = Annotated[AuthPrincipal, Depends(require_permissions("users:manage"))]
TenantsManageDep = Annotated[AuthPrincipal, Depends(require_permissions("tenants:manage"))]
SuperAdminDep = Annotated[AuthPrincipal, Depends(require_super_admin)]
IntelligenceReadDep = Annotated[AuthPrincipal, Depends(require_permissions("intelligence:read"))]
IntelligenceWriteDep = Annotated[AuthPrincipal, Depends(require_permissions("intelligence:write"))]
SimulationsRunDep = Annotated[AuthPrincipal, Depends(require_permissions("simulations:run"))]
