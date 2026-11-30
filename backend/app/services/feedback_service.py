"""Feedback on answers (AL50): useful or not, why, and a comment.

The person who got an answer rates it once and may change their mind for
7 days. Owners and admins see the totals, the reasons and the comments,
never who gave them; the question and the answer only when the person chose
to share them (migration c3e7a9b1d5f2).
"""

import uuid
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.answer_event import AnswerEvent
from app.models.answer_feedback import AnswerFeedback


REASONS = ("wrong", "incomplete", "sources", "language", "other")
DAYS = 30
MAX_COMMENTS = 20
MAX_COMMENT = 500
MAX_QUESTION = 500
MAX_ANSWER = 4000


def _clean(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split()) if limit <= MAX_QUESTION else value.strip()
    return value[:limit] or None


def give(
    db: Session,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    answer_event_id: uuid.UUID,
    rating: str,
    reason: str | None = None,
    comment: str | None = None,
    share: bool = False,
    question: str | None = None,
    answer: str | None = None,
) -> AnswerFeedback:
    """Saves the person's feedback on one answer, or changes it."""
    if rating not in ("up", "down"):
        raise ValueError("rating: up or down")
    reason = reason if rating == "down" and reason in REASONS else None
    shared_question = _clean(question, MAX_QUESTION) if share else None
    shared_answer = _clean(answer, MAX_ANSWER) if share else None
    if not (shared_question and shared_answer):
        shared_question = shared_answer = None
    values = {
        "rating": rating,
        "reason": reason,
        "comment": _clean(comment, MAX_COMMENT),
        "shared_question": shared_question,
        "shared_answer": shared_answer,
    }
    try:
        with db.begin_nested():
            # Row-level security shows only the person's own feedback.
            feedback = db.scalar(
                select(AnswerFeedback).where(
                    AnswerFeedback.answer_event_id == answer_event_id,
                    AnswerFeedback.user_id == user_id,
                )
            )
            if feedback is None:
                if db.get_bind().dialect.name != "postgresql":
                    # Unit tests on SQLite: the trigger's check, here.
                    event = db.get(AnswerEvent, answer_event_id)
                    if event is None or event.organization_id != organization_id:
                        raise NotFoundError("no recent answer to give feedback on")
                feedback = AnswerFeedback(
                    organization_id=organization_id,
                    user_id=user_id,
                    answer_event_id=answer_event_id,
                    **values,
                )
                db.add(feedback)
            else:
                for key, value in values.items():
                    setattr(feedback, key, value)
            db.flush()
    except (IntegrityError, ProgrammingError):
        # Another person's answer, an old one, or one of another organization.
        raise NotFoundError("no recent answer to give feedback on") from None
    return feedback


def _first_day(db: Session, days: int) -> date:
    today = db.scalar(select(func.current_date()))
    if isinstance(today, str):  # SQLite returns text
        today = date.fromisoformat(today)
    return today - timedelta(days=days - 1)


def _rows(db: Session, organization_id: uuid.UUID, since: date) -> list[dict]:
    if db.get_bind().dialect.name == "postgresql":
        return [
            dict(row)
            for row in db.execute(
                text(
                    "SELECT rating, reason, comment, shared_question, shared_answer, given_on "
                    "FROM app_private.answer_feedback_report(CAST(:o AS uuid), CAST(:d AS date))"
                ),
                {"o": str(organization_id), "d": since.isoformat()},
            ).mappings()
        ]
    # Unit tests on SQLite: the same columns, without row-level security.
    return [
        {
            "rating": f.rating,
            "reason": f.reason,
            "comment": f.comment,
            "shared_question": f.shared_question,
            "shared_answer": f.shared_answer,
            "given_on": f.given_on,
        }
        for f in db.scalars(
            select(AnswerFeedback)
            .where(
                AnswerFeedback.organization_id == organization_id,
                AnswerFeedback.given_on >= since,
            )
            .order_by(AnswerFeedback.given_on.desc())
        )
    ]


def summary(db: Session, *, organization_id: uuid.UUID, days: int = DAYS) -> dict:
    """Totals and reasons, for the dashboard."""
    rows = _rows(db, organization_id, _first_day(db, days))
    reasons = Counter(row["reason"] for row in rows if row["reason"])
    return {
        "up": sum(row["rating"] == "up" for row in rows),
        "down": sum(row["rating"] == "down" for row in rows),
        "reasons": {reason: reasons.get(reason, 0) for reason in REASONS},
    }


def report(db: Session, *, organization_id: uuid.UUID, days: int = DAYS) -> dict:
    """Totals, reasons and the latest comments, never who gave them."""
    rows = _rows(db, organization_id, _first_day(db, days))
    reasons = Counter(row["reason"] for row in rows if row["reason"])
    comments = [
        {
            "rating": row["rating"],
            "reason": row["reason"],
            "comment": row["comment"],
            "question": row["shared_question"],
            "answer": row["shared_answer"],
            "given_on": row["given_on"],
        }
        for row in rows
        if row["comment"] or row["shared_question"]
    ][:MAX_COMMENTS]
    return {
        "days": days,
        "up": sum(row["rating"] == "up" for row in rows),
        "down": sum(row["rating"] == "down" for row in rows),
        "reasons": {reason: reasons.get(reason, 0) for reason in REASONS},
        "comments": comments,
    }
