"""Runs due tasks as their owners (ADR-009, Phase 2b).

The scheduler has the runtime login, like the API. It acts as a person only
for a task app_private.claim_due_task hands out: one enabled task of an
active member at a time, whose next run the database has already moved.
The run answers exactly as the API would for that person, keeps the answer
for them and leaves an alert. It never proposes or performs an action.
"""

import logging
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.context import set_identity_context, set_organization_context
from app.models.membership import OrganizationMembership
from app.services import task_service
from app.services.answer_service import AgentLimits, answer_question
from app.services.data_tool import data_tool_for

logger = logging.getLogger("eka.scheduler")


def _as_owner(db: Session, claimed) -> OrganizationMembership | None:
    set_identity_context(
        db, issuer=claimed["issuer"], subject=claimed["subject"], user_id=claimed["user_id"]
    )
    member = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == claimed["organization_id"],
            OrganizationMembership.user_id == claimed["user_id"],
            OrganizationMembership.is_active.is_(True),
        )
    )
    if member is not None:
        set_organization_context(db, organization_id=member.organization_id)
    return member


def _evidence(result) -> tuple[list[dict], dict | None]:
    """What the run keeps besides the answer: the cited passages, or the
    rows and the query of a database answer."""
    cited = set(result.cited)
    sources = [
        {
            "number": source.number,
            "document_id": str(source.hit.document_id),
            "title": source.hit.title,
            "heading": source.hit.heading,
            "snippet": source.hit.snippet,
        }
        for source in result.sources
        if source.number in cited
    ]
    data = getattr(result, "data", None)
    if data is None or result.abstained:
        return sources, None
    return sources, {
        "connection_name": data.connection_name,
        "sql": data.sql,
        "columns": list(data.result.columns),
        "rows": [list(row) for row in data.result.rows],
        "truncated": data.result.truncated,
    }


def run_one(sessions: Callable[[], Session], *, answer: Callable = answer_question) -> bool:
    """Runs the next due task, if any. True when one was taken. `sessions`
    opens a database session with the runtime login."""
    with sessions() as db:
        claimed = task_service.claim_due_task(db)
        db.commit()
    if claimed is None:
        return False
    common = {
        "task_id": claimed["task_id"],
        "organization_id": claimed["organization_id"],
        "user_id": claimed["user_id"],
        "language": claimed["language"],
    }
    try:
        with sessions() as db:
            member = _as_owner(db, claimed)
            if member is None:
                # Left the organization a moment ago: the next claim stops it.
                return True
            result = answer(
                db,
                organization_id=member.organization_id,
                question=claimed["question"],
                interface_language=claimed["language"],
                limits=AgentLimits(
                    max_steps=member.organization.agent_max_steps,
                    max_tool_calls=member.organization.agent_max_tool_calls,
                ),
                data_tool=data_tool_for(organization_id=member.organization_id, role=member.role),
            )
            sources, data = _evidence(result)
            task_service.record_run(
                db,
                **common,
                status="no_answer" if result.abstained else "answered",
                answer=result.answer,
                verified=bool(result.verified),
                sources=sources,
                data=data,
            )
            db.commit()
    except Exception as error:  # one failed run never stops the others
        logger.warning("task run failed: %s", type(error).__name__)
        with sessions() as db:
            if _as_owner(db, claimed) is not None:
                task_service.record_run(
                    db, **common, status="failed", error="The run could not finish."
                )
                db.commit()
    return True


def run_due(engine: Engine, *, limit: int = 10, answer: Callable = answer_question) -> int:
    """Runs up to `limit` due tasks; how many ran."""
    ran = 0
    while ran < limit and run_one(lambda: Session(engine), answer=answer):
        ran += 1
    return ran
