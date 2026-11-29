import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies.authentication import get_current_user
from app.api.dependencies.authorization import require_roles
from app.core.errors import DomainError
from app.db.session import get_db
from app.models.membership import OrganizationMembership
from app.models.user import User
from app.schemas.action import ActionConfirm, ActionResponse
from app.services import action_service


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
        )
        db.commit()
    except DomainError:
        db.rollback()
        raise
    return action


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
