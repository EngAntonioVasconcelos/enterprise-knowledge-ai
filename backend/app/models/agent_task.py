import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _owner(table: str, column: str, target: str, ondelete: str = "CASCADE"):
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class AgentTask(Base):
    """A question its owner asked to have asked again (ADR-009, Phase 2b).

    Only the owner sees and changes it; the schedule is set by the database
    (migration e1f5b3a7c9d2), and the scheduler runs it as the owner.
    """

    __tablename__ = "agent_tasks"

    __table_args__ = (
        CheckConstraint("language IN ('pt', 'en', 'fr')", name="ck_agent_tasks_language"),
        CheckConstraint(
            "(frequency = 'daily' AND weekday IS NULL) "
            "OR (frequency = 'weekly' AND weekday BETWEEN 0 AND 6)",
            name="ck_agent_tasks_schedule",
        ),
        CheckConstraint("hour BETWEEN 0 AND 23", name="ck_agent_tasks_hour"),
        CheckConstraint(
            "stopped_reason IS NULL OR stopped_reason IN ('membership')",
            name="ck_agent_tasks_stopped_reason",
        ),
        Index("ix_agent_tasks_owner", "organization_id", "user_id"),
        Index("ix_agent_tasks_due", "enabled", "next_run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        _owner("agent_tasks", "organization_id", "organizations.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        _owner("agent_tasks", "user_id", "users.id"), nullable=False
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    # daily, or weekly on a weekday (0 is Monday), at an hour of time_zone.
    frequency: Mapped[str] = mapped_column(String(8), nullable=False)
    weekday: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    hour: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    time_zone: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    # Why the platform stopped it: the owner left the organization.
    stopped_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)


class TaskRun(Base):
    """What one run of a task answered, private to the task's owner."""

    __tablename__ = "task_runs"

    __table_args__ = (
        CheckConstraint("status IN ('answered', 'no_answer', 'failed')", name="ck_task_runs_status"),
        CheckConstraint("language IN ('pt', 'en', 'fr')", name="ck_task_runs_language"),
        Index("ix_task_runs_task_created", "task_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        _owner("task_runs", "task_id", "agent_tasks.id"), nullable=False
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        _owner("task_runs", "organization_id", "organizations.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        _owner("task_runs", "user_id", "users.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    answer: Mapped[str] = mapped_column(Text, default="", server_default=text("''"), nullable=False)
    verified: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    sources: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), default=list, nullable=False
    )
    data: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)


class Notification(Base):
    """An alert for one person: what happened and where, never the content."""

    __tablename__ = "notifications"

    __table_args__ = (
        CheckConstraint("kind IN ('task_done', 'task_failed')", name="ck_notifications_kind"),
        Index("ix_notifications_owner_created", "organization_id", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        _owner("notifications", "organization_id", "organizations.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        _owner("notifications", "user_id", "users.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        _owner("notifications", "task_id", "agent_tasks.id"), nullable=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        _owner("notifications", "run_id", "task_runs.id"), nullable=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
