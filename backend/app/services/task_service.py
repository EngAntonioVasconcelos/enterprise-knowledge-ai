"""Scheduled tasks, their runs and alerts (ADR-009, Phase 2b).

A task is the owner's own question, asked again daily or weekly. The owner
creates it with a form under a checked answer, pauses, starts again or
deletes it; the model never creates or changes one. A run only reads: it
answers as the owner, under row-level security, keeps the answer for the
owner and leaves an alert without content.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.models.agent_task import AgentTask, Notification, TaskRun

logger = logging.getLogger("eka.tasks")

LANGUAGES = ("pt", "en", "fr")
FREQUENCIES = ("daily", "weekly")
MAX_QUESTION_CHARS = 500
MAX_RUNS_SHOWN = 10
MAX_ALERTS_SHOWN = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def next_run(
    frequency: str, weekday: int | None, hour: int, time_zone: str, after: datetime
) -> datetime:
    """When a schedule runs next, strictly after `after`, as the database's
    app_private.next_task_run does (0 is Monday)."""
    zone = ZoneInfo(time_zone)
    local = after.astimezone(zone)
    candidate = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if frequency == "weekly":
        candidate += timedelta(days=(weekday - candidate.weekday()) % 7)
        if candidate <= local:
            candidate += timedelta(days=7)
    elif candidate <= local:
        candidate += timedelta(days=1)
    # The wall-clock hour in that zone, whatever its offset on that day.
    candidate = candidate.replace(tzinfo=None).replace(tzinfo=zone)
    return candidate.astimezone(timezone.utc)


def _check_schedule(frequency: str, weekday: int | None, hour: int, time_zone: str) -> None:
    if frequency not in FREQUENCIES:
        raise InvalidInputError("frequency must be daily or weekly")
    if frequency == "daily" and weekday is not None:
        raise InvalidInputError("a daily task has no weekday")
    if frequency == "weekly" and (weekday is None or not 0 <= weekday <= 6):
        raise InvalidInputError("a weekly task needs a weekday from 0 (Monday) to 6")
    if not 0 <= hour <= 23:
        raise InvalidInputError("hour must be from 0 to 23")
    try:
        if time_zone not in available_timezones():
            raise ZoneInfoNotFoundError(time_zone)
        ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidInputError("unknown time zone") from None


def create_task(
    db: Session,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    question: str,
    language: str,
    frequency: str,
    weekday: int | None,
    hour: int,
    time_zone: str,
) -> AgentTask:
    question = " ".join(question.split())
    if not 1 <= len(question) <= MAX_QUESTION_CHARS:
        raise InvalidInputError("question must have from 1 to 500 characters")
    _check_schedule(frequency, weekday, hour, time_zone)
    if not settings.AGENT_ACTIONS_ENABLED:
        raise ConflictError("Scheduled tasks are turned off")
    enabled = db.scalar(
        select(func.count())
        .select_from(AgentTask)
        .where(
            AgentTask.organization_id == organization_id,
            AgentTask.user_id == user_id,
            AgentTask.enabled.is_(True),
        )
    )
    if enabled >= settings.AGENT_TASKS_PER_PERSON:
        raise ConflictError(f"At most {settings.AGENT_TASKS_PER_PERSON} tasks per person")
    task = AgentTask(
        organization_id=organization_id,
        user_id=user_id,
        question=question,
        language=language if language in LANGUAGES else "pt",
        frequency=frequency,
        weekday=weekday,
        hour=hour,
        time_zone=time_zone,
        enabled=True,
        # The database sets it again on insert (trigger), from its own clock.
        next_run_at=next_run(frequency, weekday, hour, time_zone, _now()),
    )
    db.add(task)
    db.flush()
    db.refresh(task)
    return task


def _task(db: Session, organization_id: uuid.UUID, task_id: uuid.UUID) -> AgentTask:
    # Row-level security hides other people's tasks: not found.
    task = db.scalar(
        select(AgentTask).where(
            AgentTask.id == task_id, AgentTask.organization_id == organization_id
        )
    )
    if task is None:
        raise NotFoundError("Task not found")
    return task


def list_tasks(db: Session, *, organization_id: uuid.UUID, user_id: uuid.UUID) -> list[AgentTask]:
    return list(
        db.scalars(
            select(AgentTask)
            .where(AgentTask.organization_id == organization_id, AgentTask.user_id == user_id)
            .order_by(AgentTask.created_at)
        )
    )


def set_enabled(
    db: Session, *, organization_id: uuid.UUID, task_id: uuid.UUID, user_id: uuid.UUID, enabled: bool
) -> AgentTask:
    task = _task(db, organization_id, task_id)
    if task.enabled == enabled:
        return task
    if enabled:
        if not settings.AGENT_ACTIONS_ENABLED:
            raise ConflictError("Scheduled tasks are turned off")
        active = db.scalar(
            select(func.count())
            .select_from(AgentTask)
            .where(
                AgentTask.organization_id == organization_id,
                AgentTask.user_id == user_id,
                AgentTask.enabled.is_(True),
            )
        )
        if active >= settings.AGENT_TASKS_PER_PERSON:
            raise ConflictError(f"At most {settings.AGENT_TASKS_PER_PERSON} tasks per person")
        task.next_run_at = next_run(task.frequency, task.weekday, task.hour, task.time_zone, _now())
        task.stopped_reason = None
    task.enabled = enabled
    db.flush()
    db.refresh(task)
    return task


def delete_task(db: Session, *, organization_id: uuid.UUID, task_id: uuid.UUID) -> None:
    task = _task(db, organization_id, task_id)
    db.delete(task)
    db.flush()


def latest_runs(
    db: Session, *, organization_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[uuid.UUID, TaskRun]:
    """The newest run of each task."""
    if not task_ids:
        return {}
    newest = (
        select(TaskRun.task_id, func.max(TaskRun.created_at).label("at"))
        .where(TaskRun.organization_id == organization_id, TaskRun.task_id.in_(task_ids))
        .group_by(TaskRun.task_id)
        .subquery()
    )
    rows = db.scalars(
        select(TaskRun).join(
            newest, (TaskRun.task_id == newest.c.task_id) & (TaskRun.created_at == newest.c.at)
        )
    )
    return {run.task_id: run for run in rows}


def list_runs(db: Session, *, organization_id: uuid.UUID, task_id: uuid.UUID) -> list[TaskRun]:
    _task(db, organization_id, task_id)
    return list(
        db.scalars(
            select(TaskRun)
            .where(TaskRun.task_id == task_id)
            .order_by(TaskRun.created_at.desc())
            .limit(MAX_RUNS_SHOWN)
        )
    )


def list_alerts(
    db: Session, *, organization_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[list[Notification], int]:
    """The latest alerts and how many are unread."""
    owner = (Notification.organization_id == organization_id) & (Notification.user_id == user_id)
    alerts = list(
        db.scalars(
            select(Notification)
            .where(owner)
            .order_by(Notification.created_at.desc())
            .limit(MAX_ALERTS_SHOWN)
        )
    )
    unread = db.scalar(
        select(func.count()).select_from(Notification).where(owner, Notification.read_at.is_(None))
    )
    return alerts, int(unread or 0)


def mark_alerts_read(db: Session, *, organization_id: uuid.UUID, user_id: uuid.UUID) -> None:
    db.execute(
        update(Notification)
        .where(
            Notification.organization_id == organization_id,
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=_now())
        .execution_options(synchronize_session=False)
    )
    db.flush()


def record_run(
    db: Session,
    *,
    task_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    language: str,
    status: str,
    answer: str = "",
    verified: bool = False,
    sources: list[dict] | None = None,
    data: dict | None = None,
    error: str | None = None,
) -> TaskRun:
    """Keeps what a run answered and leaves the owner an alert (as the owner)."""
    run = TaskRun(
        task_id=task_id,
        organization_id=organization_id,
        user_id=user_id,
        status=status,
        answer=answer[:20000],
        verified=verified,
        language=language if language in LANGUAGES else "pt",
        sources=sources or [],
        data=data,
        error=(error or None) and error[:300],
    )
    db.add(run)
    db.flush()
    db.add(
        Notification(
            organization_id=organization_id,
            user_id=user_id,
            kind="task_failed" if status == "failed" else "task_done",
            task_id=task_id,
            run_id=run.id,
        )
    )
    db.flush()
    return run


def claim_due_task(db: Session):
    """The next due task and its owner, or None (scheduler, PostgreSQL)."""
    return db.execute(text("SELECT * FROM app_private.claim_due_task()")).mappings().first()


def purge(db: Session) -> int:
    """Old runs and alerts (worker, PostgreSQL)."""
    return int(db.execute(text("SELECT app_private.purge_task_runs()")).scalar_one())
