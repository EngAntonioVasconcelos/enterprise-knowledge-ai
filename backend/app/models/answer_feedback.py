import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AnswerFeedback(Base):
    """Whether an answer was useful, from the person who got it (AL50).

    It hangs on the answer's anonymous event; owners and admins read it only
    through app_private.answer_feedback_report, never who gave it
    (migration c3e7a9b1d5f2).
    """

    __tablename__ = "answer_feedback"

    __table_args__ = (
        UniqueConstraint("answer_event_id", name="uq_answer_feedback_answer_event_id"),
        CheckConstraint("rating IN ('up', 'down')", name="ck_answer_feedback_rating"),
        CheckConstraint(
            "reason IS NULL OR (rating = 'down' AND reason IN "
            "('wrong', 'incomplete', 'sources', 'language', 'other'))",
            name="ck_answer_feedback_reason",
        ),
        CheckConstraint(
            "comment IS NULL OR length(comment) BETWEEN 1 AND 500",
            name="ck_answer_feedback_comment",
        ),
        CheckConstraint(
            "(shared_question IS NULL) = (shared_answer IS NULL) "
            "AND (shared_question IS NULL OR length(shared_question) BETWEEN 1 AND 500) "
            "AND (shared_answer IS NULL OR length(shared_answer) BETWEEN 1 AND 4000)",
            name="ck_answer_feedback_shared",
        ),
        Index("ix_answer_feedback_organization_day", "organization_id", "given_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "organizations.id",
            ondelete="CASCADE",
            name="fk_answer_feedback_organization_id_organizations",
        ),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_answer_feedback_user_id_users"),
        nullable=False,
    )
    answer_event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "answer_events.id",
            ondelete="CASCADE",
            name="fk_answer_feedback_answer_event_id_answer_events",
        ),
        nullable=False,
    )
    rating: Mapped[str] = mapped_column(String(4), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    shared_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    shared_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The database's date, like the answers'; never the time of day.
    given_on: Mapped[date] = mapped_column(
        Date, server_default=text("CURRENT_DATE"), nullable=False
    )
