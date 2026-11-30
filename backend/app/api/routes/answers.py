import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.authorization import require_roles
from app.db.session import get_db
from app.models.membership import OrganizationMembership
from app.schemas.action import ActionProposalResponse
from app.schemas.answer import (
    AnswerDataResponse,
    AnswerFeedbackRequest,
    AnswerFeedbackResponse,
    AnswerRequest,
    AnswerResponse,
    AnswerSourceResponse,
    FollowUpRequest,
    FollowUpResponse,
)
from app.services.action_service import draft_of, propose_email, propose_report
from app.services.answer_service import AgentLimits, ToolRecorder, answer_question, gap_reason
from app.services.dashboard_service import record_event
from app.services.data_tool import data_tool_for
from app.services.feedback_service import give as give_feedback
from app.services.follow_up import suggest as suggest_follow_ups
from app.services.history_service import record_answer
from app.services.question_limits import check_and_count


router = APIRouter(
    prefix="/organizations/{organization_id}/answers",
    tags=["Answers"],
)

MEMBERS = require_roles(["owner", "admin", "member", "viewer"])

logger = logging.getLogger("eka.history")


@router.post("/", response_model=AnswerResponse)
def answer(
    organization_id: uuid.UUID,
    body: AnswerRequest,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """An answer with citations from the documents the caller may open, or
    an honest "I could not find a reliable answer" with the sources."""
    # Before any model call: a refused question costs nothing.
    check_and_count(member.user_id)
    result = answer_question(
        db,
        organization_id=organization_id,
        question=body.question,
        interface_language=body.interface_language,
        previous_questions=body.previous_questions,
        limits=AgentLimits(
            max_steps=member.organization.agent_max_steps,
            max_tool_calls=member.organization.agent_max_tool_calls,
        ),
        on_tool_call=_tool_recorder(db, member.organization_id),
        data_tool=data_tool_for(organization_id=member.organization_id, role=member.role),
    )
    cited = set(result.cited)
    response = AnswerResponse(
        question=body.question,
        answer=result.answer,
        abstained=result.abstained,
        verified=result.verified,
        language=result.language,
        sources=[
            AnswerSourceResponse(
                number=source.number,
                cited=source.number in cited,
                chunk_id=source.hit.chunk_id,
                document_id=source.hit.document_id,
                version_id=source.hit.version_id,
                title=source.hit.title,
                heading=source.hit.heading,
                snippet=source.hit.snippet,
                start_char=source.hit.start_char,
                end_char=source.hit.end_char,
            )
            for source in result.sources
        ],
        prompt_id=result.prompt_id,
        model=result.model,
        note=result.note,
        timings_ms=result.timings_ms,
        data=_data(result),
    )
    response.action = _offer_report(db, member, response)
    response.email_action = _offer_email(db, member, response)
    _keep_in_history(db, member, response)
    response.answer_id = _count_for_dashboard(db, member, response, gap_reason(result))
    return response


@router.post("/follow-ups", response_model=FollowUpResponse)
def follow_ups(
    organization_id: uuid.UUID,
    body: FollowUpRequest,
    member: OrganizationMembership = Depends(MEMBERS),
):
    """Up to three questions to ask next, from the question, the answer and
    the passages the person already has: no search, no other document (AL52)."""
    return FollowUpResponse(
        questions=suggest_follow_ups(
            user_id=member.user_id,
            question=body.question,
            answer=body.answer,
            language=body.language or "",
            sources=body.sources,
        )
    )


@router.post("/{answer_id}/feedback", response_model=AnswerFeedbackResponse)
def feedback(
    organization_id: uuid.UUID,
    answer_id: uuid.UUID,
    body: AnswerFeedbackRequest,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    """The person says whether the answer was useful, once, and may change
    it for 7 days. Admins see it without the person's name (AL50)."""
    given = give_feedback(
        db,
        organization_id=organization_id,
        user_id=member.user_id,
        answer_event_id=answer_id,
        rating=body.rating,
        reason=body.reason,
        comment=body.comment,
        share=body.share,
        question=body.question,
        answer=body.answer,
    )
    db.commit()
    return AnswerFeedbackResponse(
        rating=given.rating, reason=given.reason, shared=given.shared_question is not None
    )


def _offer_report(
    db: Session, member: OrganizationMembership, response: AnswerResponse
) -> ActionProposalResponse | None:
    """Offers to keep a checked answer as a private report (ADR-009). Only
    what passed the checks is offered: the answer, its cited sources, its
    rows. A failure here never costs the person their answer."""
    if response.abstained or not response.verified:
        return None
    data = response.data.model_dump(mode="json") if response.data else None
    if data:
        data = {key: data[key] for key in ("connection_name", "sql", "columns", "rows", "truncated")}
    try:
        action = propose_report(
            db,
            organization_id=member.organization_id,
            user_id=member.user_id,
            role=member.role,
            question=response.question,
            answer=response.answer,
            language=response.language,
            sources=[
                {
                    "number": source.number,
                    "title": source.title,
                    "heading": source.heading,
                    "snippet": source.snippet,
                }
                for source in response.sources
                if source.cited
            ],
            data=data,
        )
        if action is None:
            return None
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        logger.warning("report not offered: %s", type(error).__name__)
        return None
    return ActionProposalResponse.model_validate(action)


def _evidence(response: AnswerResponse) -> tuple[list[dict], dict | None]:
    data = response.data.model_dump(mode="json") if response.data else None
    if data:
        data = {
            key: data[key]
            for key in ("connection_id", "connection_name", "sql", "columns", "rows", "truncated")
        }
    # The document ids let an e-mail check who else may open them (2d).
    sources = [
        {
            "number": s.number,
            "document_id": str(s.document_id),
            "title": s.title,
            "heading": s.heading,
            "snippet": s.snippet,
        }
        for s in response.sources
        if s.cited
    ]
    return sources, data


def _offer_email(
    db: Session, member: OrganizationMembership, response: AnswerResponse
) -> ActionProposalResponse | None:
    """Offers to e-mail a checked answer, first to the person themselves
    (Phase 2c, 2d). A failure here never costs the person their answer."""
    if response.abstained or not response.verified:
        return None
    sources, data = _evidence(response)
    try:
        action = propose_email(
            db,
            organization_id=member.organization_id,
            user_id=member.user_id,
            question=response.question,
            answer=response.answer,
            language=response.language,
            sources=sources,
            data=data,
        )
        if action is None:
            return None
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        logger.warning("e-mail not offered: %s", type(error).__name__)
        return None
    return ActionProposalResponse(
        id=action.id,
        kind=action.kind,
        preview=action.preview,
        expires_at=action.expires_at,
        draft=draft_of(action),
    )


def _data(result) -> AnswerDataResponse | None:
    """The database answer, shown only when it was answered from: the
    rows of a refused answer are not sent."""
    data = getattr(result, "data", None)
    if data is None or result.abstained:
        return None
    return AnswerDataResponse(
        connection_id=data.connection_id,
        connection_name=data.connection_name,
        sql=data.sql,
        columns=list(data.result.columns),
        rows=[list(row) for row in data.result.rows],
        truncated=data.result.truncated,
    )


def _tool_recorder(db: Session, organization_id: uuid.UUID) -> ToolRecorder | None:
    """Writes each tool call of the agent to the audit log: the tool, the
    step, how many results, how long and, for the data tool, the
    connection. Never the question, the query or the rows, never the
    person. A failure here never costs the person their answer."""
    if db.get_bind().dialect.name != "postgresql":
        return None

    def record(
        tool: str, step: int, results: int, ms: float, connection_id: uuid.UUID | None = None
    ) -> None:
        try:
            with db.begin_nested():
                db.execute(
                    text(
                        "SELECT app_private.record_agent_tool_call("
                        ":organization_id, :tool, :step, :results, :ms, :connection_id)"
                    ),
                    {
                        "organization_id": organization_id,
                        "tool": tool,
                        "step": step,
                        "results": results,
                        "ms": round(ms),
                        "connection_id": connection_id,
                    },
                )
        except SQLAlchemyError as error:
            logger.warning("tool call not audited: %s", type(error).__name__)

    return record


def _count_for_dashboard(
    db: Session,
    member: OrganizationMembership,
    response: AnswerResponse,
    reason: str | None,
) -> uuid.UUID | None:
    """Counts the answer for the dashboard: no person, no text. Returns the
    event's id, for feedback. A failure here never costs the person their
    answer."""
    try:
        event_id = record_event(
            db,
            organization_id=member.organization_id,
            abstained=response.abstained,
            verified=response.verified,
            language=response.language,
            cited_document_ids=[
                source.document_id for source in response.sources if source.cited
            ],
            # Only for "no reliable answer": where people looked (AL-3).
            consulted_document_ids=(
                [source.document_id for source in response.sources] if reason else []
            ),
            gap_reason=reason,
        )
        db.commit()
        return event_id
    except SQLAlchemyError as error:
        db.rollback()
        logger.warning("answer not counted: %s", type(error).__name__)
        return None


def _keep_in_history(
    db: Session, member: OrganizationMembership, response: AnswerResponse
) -> None:
    """Keeps the exchange in the person's history. A failure here never
    costs the person their answer."""
    try:
        kept = record_answer(
            db,
            organization=member.organization,
            user_id=member.user_id,
            question=response.question,
            answer=response.answer,
            abstained=response.abstained,
            verified=response.verified,
            language=response.language,
            sources=[source.model_dump(mode="json") for source in response.sources],
        )
        if kept is not None:
            db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        logger.warning("history not kept: %s", type(error).__name__)
