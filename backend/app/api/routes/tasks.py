import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies.authorization import require_roles
from app.core.errors import DomainError
from app.db.session import get_db
from app.models.agent_task import AgentTask
from app.models.membership import OrganizationMembership
from app.schemas.task import (
    AlertResponse,
    AlertsResponse,
    LastRun,
    TaskCreate,
    TaskResponse,
    TaskRunResponse,
    TaskUpdate,
)
from app.services import task_service


router = APIRouter(prefix="/organizations/{organization_id}/tasks", tags=["Tasks"])
alerts_router = APIRouter(prefix="/organizations/{organization_id}/alerts", tags=["Tasks"])

# Anyone who may ask may have a question asked again: a run only reads.
MEMBERS = require_roles(["owner", "admin", "member", "viewer"])


def _response(task: AgentTask, last=None) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        question=task.question,
        language=task.language,
        frequency=task.frequency,
        weekday=task.weekday,
        hour=task.hour,
        time_zone=task.time_zone,
        enabled=task.enabled,
        stopped_reason=task.stopped_reason,
        next_run_at=task.next_run_at,
        last_run=LastRun(status=last.status, created_at=last.created_at) if last else None,
    )


def _committed(db: Session, work):
    try:
        result = work()
        db.commit()
    except DomainError:
        db.rollback()
        raise
    return result


@router.get("/", response_model=list[TaskResponse])
def list_tasks(
    organization_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """The caller's own tasks; nobody else's, whatever their role."""
    tasks = task_service.list_tasks(db, organization_id=organization_id, user_id=member.user_id)
    last = task_service.latest_runs(
        db, organization_id=organization_id, task_ids=[task.id for task in tasks]
    )
    return [_response(task, last.get(task.id)) for task in tasks]


@router.post("/", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    organization_id: uuid.UUID,
    body: TaskCreate,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """The person's own question, asked again on the schedule they chose.
    Only their press on Schedule creates it; the model never does."""
    task = _committed(
        db,
        lambda: task_service.create_task(
            db,
            organization_id=organization_id,
            user_id=member.user_id,
            question=body.question,
            language=body.language,
            frequency=body.frequency,
            weekday=body.weekday,
            hour=body.hour,
            time_zone=body.time_zone,
        ),
    )
    return _response(task)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    organization_id: uuid.UUID,
    task_id: uuid.UUID,
    body: TaskUpdate,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """Pauses a task or starts it again."""
    task = _committed(
        db,
        lambda: task_service.set_enabled(
            db,
            organization_id=organization_id,
            task_id=task_id,
            user_id=member.user_id,
            enabled=body.enabled,
        ),
    )
    return _response(task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    organization_id: uuid.UUID,
    task_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """Deletes a task with its runs and alerts."""
    _committed(
        db, lambda: task_service.delete_task(db, organization_id=organization_id, task_id=task_id)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{task_id}/runs", response_model=list[TaskRunResponse])
def list_runs(
    organization_id: uuid.UUID,
    task_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """What the latest runs answered, newest first."""
    return task_service.list_runs(db, organization_id=organization_id, task_id=task_id)


@alerts_router.get("/", response_model=AlertsResponse)
def list_alerts(
    organization_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """The caller's alerts: what happened and where, never the answer."""
    alerts, unread = task_service.list_alerts(
        db, organization_id=organization_id, user_id=member.user_id
    )
    questions = {
        task.id: task.question
        for task in task_service.list_tasks(
            db, organization_id=organization_id, user_id=member.user_id
        )
    }
    return AlertsResponse(
        alerts=[
            AlertResponse(
                id=alert.id,
                kind=alert.kind,
                task_id=alert.task_id,
                run_id=alert.run_id,
                question=questions.get(alert.task_id),
                read=alert.read_at is not None,
                created_at=alert.created_at,
            )
            for alert in alerts
        ],
        unread=unread,
    )


@alerts_router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(
    organization_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    _committed(
        db,
        lambda: task_service.mark_alerts_read(
            db, organization_id=organization_id, user_id=member.user_id
        ),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
