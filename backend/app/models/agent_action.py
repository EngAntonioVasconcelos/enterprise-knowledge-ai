import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AgentAction(Base):
    """An action the agent proposed, for one person to confirm (ADR-009).

    Only that person sees and decides it, and the database allows only the
    status changes of migration c4e8a2f6b9d3, so an action runs once.
    """

    __tablename__ = "agent_actions"

    # The JSON shape, size and status change checks are PostgreSQL-only
    # and live in the migration.
    __table_args__ = (
        CheckConstraint("kind IN ('save_report', 'email_me', 'send_email')", name="ck_agent_actions_kind"),
        CheckConstraint(
            "status IN ('proposed', 'confirmed', 'done', 'failed', "
            "'cancelled', 'expired')",
            name="ck_agent_actions_status",
        ),
        CheckConstraint("expires_at > created_at", name="ck_agent_actions_expiry"),
        Index(
            "ix_agent_actions_owner_created",
            "organization_id",
            "user_id",
            "created_at",
        ),
        Index("ix_agent_actions_expires", "status", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "organizations.id",
            ondelete="CASCADE",
            name="fk_agent_actions_organization_id_organizations",
        ),
        nullable=False,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
            name="fk_agent_actions_user_id_users",
        ),
        nullable=False,
    )

    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="proposed", server_default=text("'proposed'"), nullable=False
    )

    # What the action needs (the title, the checked answer and its
    # sources); emptied once the action ends.
    arguments: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        default=dict,
        nullable=False,
    )

    # What the person is asked to confirm, in their language.
    preview: Mapped[str] = mapped_column(String(300), nullable=False)

    result_upload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "file_uploads.id",
            ondelete="SET NULL",
            name="fk_agent_actions_result_upload_id_file_uploads",
        ),
        nullable=True,
    )
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
