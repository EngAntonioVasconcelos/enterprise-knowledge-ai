import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies.authorization import require_roles
from app.db.session import get_db
from app.models.membership import OrganizationMembership
from app.schemas.dashboard import Dashboard, FeedbackReport, Gaps
from app.services.dashboard_service import build_dashboard, build_gaps
from app.services.feedback_service import report as feedback_report


router = APIRouter(
    prefix="/organizations/{organization_id}/dashboard",
    tags=["Dashboard"],
)


@router.get("/", response_model=Dashboard)
def dashboard(
    organization_id: uuid.UUID,
    manager: OrganizationMembership = Depends(require_roles(["owner", "admin"])),
    db: Session = Depends(get_db),
):
    """The last 30 days in numbers, for owners and admins."""
    return build_dashboard(db, organization_id=organization_id)


@router.get("/gaps", response_model=Gaps)
def gaps(
    organization_id: uuid.UUID,
    manager: OrganizationMembership = Depends(require_roles(["owner", "admin"])),
    db: Session = Depends(get_db),
):
    """Why and where questions found no safe answer, for owners and admins."""
    return build_gaps(db, organization_id=organization_id)


@router.get("/feedback", response_model=FeedbackReport)
def feedback(
    organization_id: uuid.UUID,
    manager: OrganizationMembership = Depends(require_roles(["owner", "admin"])),
    db: Session = Depends(get_db),
):
    """What people said of their answers in the last 30 days: totals,
    reasons and comments, never who; questions only when shared (AL50)."""
    return feedback_report(db, organization_id=organization_id)
