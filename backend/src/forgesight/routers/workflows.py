"""Workflow definitions, executions, escalations, notifications, audit log, and reports."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError

from forgesight.models import (
    AuditEvent,
    Inspection,
    Notification,
    Review,
    UserAccount,
    Workflow,
    WorkflowExecution,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.routers.deps import (
    AuditReadDep,
    ReportsReadDep,
    SessionDep,
    WorkflowsReadDep,
    WorkflowsWriteDep,
)
from forgesight.schemas import (
    InspectionReportRead,
    NotificationRead,
    WorkflowCreate,
    WorkflowExecutionCreate,
    WorkflowExecutionRead,
    WorkflowExecutionTransition,
    WorkflowRead,
)
from forgesight.services.audit_chain import verify_audit_chain

router = APIRouter()

_WORKFLOW_TRANSITIONS: dict[str, set[str]] = {
    "open": {"assigned", "investigating", "escalated", "closed", "rejected"},
    "assigned": {
        "assigned",
        "investigating",
        "pending_approval",
        "escalated",
        "closed",
        "rejected",
    },
    "investigating": {
        "assigned",
        "pending_approval",
        "escalated",
        "closed",
        "rejected",
    },
    "pending_approval": {"investigating", "escalated", "closed", "rejected"},
    "escalated": {"assigned", "investigating", "pending_approval", "closed", "rejected"},
    "closed": set(),
    "rejected": set(),
}


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@router.get("/workflows", response_model=list[WorkflowRead])
def list_workflows(
    request: Request, session: SessionDep, principal: WorkflowsReadDep
) -> list[Workflow]:
    tenant_id = principal.tenant_id
    return list(
        session.scalars(
            select(Workflow).where(Workflow.tenant_id == tenant_id).order_by(Workflow.name.asc())
        )
    )


@router.post("/workflows", response_model=WorkflowRead, status_code=status.HTTP_201_CREATED)
def create_workflow(
    payload: WorkflowCreate,
    request: Request,
    session: SessionDep,
    principal: WorkflowsWriteDep,
) -> Workflow:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    workflow = Workflow(
        tenant_id=tenant_id,
        name=payload.name,
        entity_type=payload.entity_type,
        escalation_minutes=payload.escalation_minutes,
        is_active=True,
    )
    session.add(workflow)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="workflow.created",
                target_id=workflow.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A workflow with this name already exists in the tenant",
        ) from exc
    session.refresh(workflow)
    return workflow


@router.get("/workflow-executions", response_model=list[WorkflowExecutionRead])
def list_workflow_executions(
    request: Request,
    session: SessionDep,
    principal: WorkflowsReadDep,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[WorkflowExecution]:
    tenant_id = principal.tenant_id
    query = select(WorkflowExecution).where(WorkflowExecution.tenant_id == tenant_id)
    if not principal.has_tenant_oversight:
        query = query.where(
            or_(
                WorkflowExecution.owner_user_id == principal.user_id,
                WorkflowExecution.assignee_user_id == principal.user_id,
            )
        )
    if status_filter is not None:
        query = query.where(WorkflowExecution.status == status_filter)
    return list(session.scalars(query.order_by(WorkflowExecution.created_at.desc())))


@router.post(
    "/workflow-executions",
    response_model=WorkflowExecutionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_workflow_execution(
    payload: WorkflowExecutionCreate,
    request: Request,
    session: SessionDep,
    principal: WorkflowsWriteDep,
) -> WorkflowExecution:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)

    if payload.workflow_id is not None:
        workflow = session.scalar(
            select(Workflow).where(
                Workflow.id == payload.workflow_id, Workflow.tenant_id == tenant_id
            )
        )
        if workflow is None:
            raise HTTPException(status_code=404, detail="Workflow definition not found")

    assignee_user_id: str | None = None
    if payload.assignee_username is not None:
        assignee = session.scalar(
            select(UserAccount).where(
                UserAccount.tenant_id == tenant_id,
                UserAccount.username == payload.assignee_username,
            )
        )
        if assignee is None:
            raise HTTPException(status_code=404, detail="Assignee user not found")
        assignee_user_id = assignee.id

    initial_status = "assigned" if assignee_user_id is not None else "open"
    execution = WorkflowExecution(
        tenant_id=tenant_id,
        workflow_id=payload.workflow_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        title=payload.title,
        status=initial_status,
        priority=payload.priority,
        assignee_user_id=assignee_user_id,
        due_at=_as_utc(payload.due_at) if payload.due_at else None,
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(execution)
    session.flush()
    if assignee_user_id is not None:
        session.add(
            Notification(
                tenant_id=tenant_id,
                recipient_user_id=assignee_user_id,
                channel="in_app",
                event_type="workflow.assigned",
                target_id=execution.id,
                message=f"Assigned {payload.priority} priority workflow '{payload.title}'",
                delivery_status="delivered",
            )
        )
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="workflow_execution.created",
            target_id=execution.id,
        )
    )
    session.commit()
    session.refresh(execution)
    return execution


@router.post(
    "/workflow-executions/{execution_id}/transition",
    response_model=WorkflowExecutionRead,
)
def transition_workflow_execution(
    execution_id: str,
    payload: WorkflowExecutionTransition,
    request: Request,
    session: SessionDep,
    principal: WorkflowsWriteDep,
) -> WorkflowExecution:
    tenant_id = principal.tenant_id
    wf_filters = [
        WorkflowExecution.id == execution_id,
        WorkflowExecution.tenant_id == tenant_id,
    ]
    if not principal.has_tenant_oversight:
        wf_filters.append(
            or_(
                WorkflowExecution.owner_user_id == principal.user_id,
                WorkflowExecution.assignee_user_id == principal.user_id,
            )
        )
    execution = session.scalar(select(WorkflowExecution).where(*wf_filters))
    if execution is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")

    if payload.target_status not in _WORKFLOW_TRANSITIONS.get(execution.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition workflow execution from '{execution.status}' to "
                f"'{payload.target_status}'"
            ),
        )

    if payload.assignee_username is not None:
        assignee = session.scalar(
            select(UserAccount).where(
                UserAccount.tenant_id == tenant_id,
                UserAccount.username == payload.assignee_username,
            )
        )
        if assignee is None:
            raise HTTPException(status_code=404, detail="Assignee user not found")
        execution.assignee_user_id = assignee.id

    execution.status = payload.target_status
    if payload.target_status in {"closed", "rejected"}:
        execution.closed_at = datetime.now(UTC)

    if payload.target_status in {"assigned", "escalated", "pending_approval"}:
        session.add(
            Notification(
                tenant_id=tenant_id,
                recipient_user_id=execution.assignee_user_id,
                channel="in_app",
                event_type=f"workflow.{payload.target_status}",
                target_id=execution.id,
                message=(
                    f"Workflow '{execution.title}' transitioned to {payload.target_status}: "
                    f"{payload.reason}"
                ),
                delivery_status="delivered",
            )
        )

    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"workflow_execution.transition.{payload.target_status}",
            target_id=execution.id,
        )
    )
    session.commit()
    session.refresh(execution)
    return execution


@router.get("/notifications", response_model=list[NotificationRead])
def list_notifications(
    request: Request,
    session: SessionDep,
    principal: WorkflowsReadDep,
    delivery_status: str | None = Query(default=None),
) -> list[Notification]:
    tenant_id = principal.tenant_id
    query = select(Notification).where(Notification.tenant_id == tenant_id)
    if principal.user_id is not None:
        query = query.where(Notification.recipient_user_id == principal.user_id)
    if delivery_status is not None:
        query = query.where(Notification.delivery_status == delivery_status)
    return list(session.scalars(query.order_by(Notification.created_at.desc())))


@router.post("/notifications/{notification_id}/acknowledge", response_model=NotificationRead)
def acknowledge_notification(
    notification_id: str,
    request: Request,
    session: SessionDep,
    principal: WorkflowsReadDep,
) -> Notification:
    tenant_id = principal.tenant_id
    note_filters = [Notification.id == notification_id, Notification.tenant_id == tenant_id]
    if principal.user_id is not None:
        note_filters.append(Notification.recipient_user_id == principal.user_id)
    notification = session.scalar(select(Notification).where(*note_filters))
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notification.delivery_status != "acknowledged":
        notification.delivery_status = "acknowledged"
        notification.acknowledged_at = datetime.now(UTC)
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="notification.acknowledged",
                target_id=notification.id,
            )
        )
        session.commit()
        session.refresh(notification)
    return notification


@router.get("/audit-events")
def list_audit_events(
    request: Request,
    session: SessionDep,
    principal: AuditReadDep,
    limit: int = 100,
    offset: int = 0,
    action: str | None = Query(default=None, min_length=1, max_length=100),
    actor: str | None = Query(default=None, min_length=1, max_length=200),
    target_id: str | None = Query(default=None, min_length=1, max_length=100),
) -> list[dict[str, object]]:
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    if offset < 0:
        raise HTTPException(status_code=422, detail="offset must be non-negative")
    tenant_id = principal.tenant_id
    query = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)
    if action is not None:
        query = query.where(AuditEvent.action == action)
    if actor is not None:
        query = query.where(AuditEvent.actor == actor)
    if target_id is not None:
        query = query.where(AuditEvent.target_id == target_id)
    rows = session.scalars(query.order_by(AuditEvent.created_at.desc()).offset(offset).limit(limit))
    return [
        {
            "id": row.id,
            "actor": row.actor,
            "action": row.action,
            "target_id": row.target_id,
            "prev_hash": row.prev_hash,
            "event_hash": row.event_hash,
            "created_at": row.created_at,
        }
        for row in rows
    ]


@router.get("/audit-events/verify-chain")
def audit_verify_chain(session: SessionDep, principal: AuditReadDep) -> dict[str, object]:
    return verify_audit_chain(session, tenant_id=principal.tenant_id)


@router.get("/reports/inspections", response_model=InspectionReportRead)
def inspection_report(
    request: Request,
    session: SessionDep,
    principal: ReportsReadDep,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> InspectionReportRead:
    tenant_id = principal.tenant_id
    from_utc = _as_utc(from_date) if from_date else None
    to_utc = _as_utc(to_date) if to_date else None
    if from_utc is not None and to_utc is not None and to_utc < from_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="to_date must not precede from_date",
        )

    insp_filters = [Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        insp_filters.append(Inspection.owner_user_id == principal.user_id)
    if from_utc is not None:
        insp_filters.append(Inspection.created_at >= from_utc)
    if to_utc is not None:
        insp_filters.append(Inspection.created_at <= to_utc)

    status_rows = session.execute(
        select(Inspection.status, func.count()).where(*insp_filters).group_by(Inspection.status)
    ).all()
    # pyrefly: ignore[unnecessary-type-conversion]
    by_status = {row_status: int(count) for row_status, count in status_rows}
    total_inspections = sum(by_status.values())

    review_filters = [Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        review_filters.append(Inspection.owner_user_id == principal.user_id)
    if from_utc is not None:
        review_filters.append(Review.created_at >= from_utc)
    if to_utc is not None:
        review_filters.append(Review.created_at <= to_utc)
    review_rows = session.execute(
        select(Review.disposition, func.count())
        .join(Inspection, Inspection.id == Review.inspection_id)
        .where(*review_filters)
        .group_by(Review.disposition)
    ).all()
    # pyrefly: ignore[unnecessary-type-conversion]
    reviews_by_disposition = {disp: int(count) for disp, count in review_rows}
    total_reviews = sum(reviews_by_disposition.values())

    closing_review_exists = exists(
        select(Review.id).where(
            and_(
                Review.inspection_id == Inspection.id,
                Review.disposition.in_(("confirmed_defect", "false_positive")),
            )
        )
    )
    unresolved_inspections = (
        session.scalar(
            select(func.count())
            .select_from(Inspection)
            .where(
                *insp_filters,
                Inspection.status != "normal_pattern_review",
                ~closing_review_exists,
            )
        )
        or 0
    )

    wf_filters = [
        WorkflowExecution.tenant_id == tenant_id,
        WorkflowExecution.status.notin_(("closed", "rejected")),
    ]
    if not principal.has_tenant_oversight:
        wf_filters.append(
            or_(
                WorkflowExecution.owner_user_id == principal.user_id,
                WorkflowExecution.assignee_user_id == principal.user_id,
            )
        )
    if from_utc is not None:
        wf_filters.append(WorkflowExecution.created_at >= from_utc)
    if to_utc is not None:
        wf_filters.append(WorkflowExecution.created_at <= to_utc)
    open_investigations = (
        session.scalar(select(func.count()).select_from(WorkflowExecution).where(*wf_filters))
        or 0
    )

    return InspectionReportRead(
        tenant_id=tenant_id,
        from_date=from_utc,
        to_date=to_utc,
        total_inspections=total_inspections,
        by_status=by_status,
        total_reviews=total_reviews,
        reviews_by_disposition=reviews_by_disposition,
        # pyrefly: ignore[unnecessary-type-conversion]
        unresolved_inspections=int(unresolved_inspections),
        # pyrefly: ignore[unnecessary-type-conversion]
        open_investigations=int(open_investigations),
    )
