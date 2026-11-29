import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies.authentication import get_current_user
from app.api.dependencies.authorization import require_roles
from app.core.config import settings
from app.core.errors import DomainError
from app.db.session import get_db
from app.models.membership import OrganizationMembership
from app.models.user import User
from app.schemas.action import (
    ActionConfirm,
    ActionResponse,
    EmailCheck,
    EmailCompose,
    EmailReview,
)
from app.services import action_service, email_compose, question_limits


router = APIRouter(
    prefix="/organizations/{organization_id}/actions",
    tags=["Actions"],
)

MEMBERS = require_roles(["owner", "admin", "member", "viewer"])


@router.post("/{action_id}/confirm", response_model=ActionResponse)
def confirm(
    organization_id: uuid.UUID,
    action_id: uuid.UUID,
    body: ActionConfirm | None = None,
    member: OrganizationMembership = Depends(MEMBERS),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Runs a proposal made for the caller, once (ADR-009). Confirming it
    again returns what happened the first time. An e-mail may carry the
    person's edits of the draft; its recipient never comes from here."""
    try:
        action = action_service.confirm(
            db,
            organization_id=organization_id,
            action_id=action_id,
            user_id=current_user.id,
            user_email=current_user.email,
            role=member.role,
            subject=body.subject if body else None,
            body=body.body if body else None,
            recipients=body.recipients if body else None,
            via=body.via if body else "eka",
            external_ok=body.external_ok if body else False,
        )
        db.commit()
    except DomainError:
        db.rollback()
        raise
    return action


def _review(review: email_compose.Review) -> EmailReview:
    return EmailReview(
        recipients=[vars(r) for r in review.recipients],
        subject=review.subject,
        body=review.body,
        unsupported_numbers=review.unsupported_numbers,
        needs_external_ok=review.needs_external_ok,
        can_send=settings.AGENT_EMAIL_ENABLED,
        prompt_id=review.prompt_id,
    )


@router.post("/{action_id}/compose", response_model=EmailReview)
def compose(
    organization_id: uuid.UUID,
    action_id: uuid.UUID,
    body: EmailCompose,
    member: OrganizationMembership = Depends(MEMBERS),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The agent writes the e-mail for the person's purpose, from the
    checked answer of this proposal (Phase 2d). Nothing is sent or kept:
    the person reads the draft and the checks, and confirms what they want
    sent. Each rewrite counts as one question of the person's limits."""
    action = action_service.proposed_email(
        db, organization_id=organization_id, action_id=action_id
    )
    arguments = dict(action.arguments)
    recipients = email_compose.check_recipients(
        db,
        organization_id=organization_id,
        user_email=current_user.email,
        role=member.role,
        values=body.recipients,
        arguments=arguments,
    )
    question_limits.check_and_count(current_user.id)
    language = body.language or arguments.get("language", "pt")
    subject, text, prompt_id = email_compose.compose(
        arguments=arguments,
        recipients=recipients,
        objective=body.objective,
        tone=body.tone,
        language=language,
        sender_name=current_user.full_name or "",
    )
    return _review(
        email_compose.Review(
            recipients=recipients,
            subject=subject,
            body=text,
            unsupported_numbers=email_compose.unsupported_numbers(
                text, subject, arguments, body.objective
            ),
            needs_external_ok=any(r.kind == "external" for r in recipients),
            prompt_id=prompt_id,
        )
    )


@router.post("/{action_id}/check", response_model=EmailReview)
def check(
    organization_id: uuid.UUID,
    action_id: uuid.UUID,
    body: EmailCheck,
    member: OrganizationMembership = Depends(MEMBERS),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The same checks on a draft the person edited, without the model."""
    action = action_service.proposed_email(
        db, organization_id=organization_id, action_id=action_id
    )
    review = email_compose.review(
        db,
        organization_id=organization_id,
        user_email=current_user.email,
        role=member.role,
        arguments=dict(action.arguments),
        recipients=body.recipients,
        subject=body.subject,
        body=body.body,
        objective=body.objective,
    )
    return _review(review)


@router.post("/{action_id}/cancel", response_model=ActionResponse)
def cancel(
    organization_id: uuid.UUID,
    action_id: uuid.UUID,
    member: OrganizationMembership = Depends(MEMBERS),
    db: Session = Depends(get_db),
):
    try:
        action = action_service.cancel(db, organization_id=organization_id, action_id=action_id)
        db.commit()
    except DomainError:
        db.rollback()
        raise
    return action
