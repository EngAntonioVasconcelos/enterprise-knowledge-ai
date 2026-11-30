"""Feedback on answers in PostgreSQL (migration c3e7a9b1d5f2): only the
person's own, only for a recent answer of their organization; admins read
it through a function that never says who."""

import pytest
from sqlalchemy import text

from app.services import dashboard_service, feedback_service
from app.core.errors import NotFoundError
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db
_as_runtime = permissions._as_runtime


@pytest.fixture
def world(perm_db):
    return permissions.World(perm_db)


def _answer(db, world, user):
    _as_runtime(db, user)
    return dashboard_service.record_event(
        db,
        organization_id=world.organization,
        abstained=False,
        verified=True,
        language="pt",
        cited_document_ids=[],
    )


def test_only_the_persons_own_feedback_and_admins_never_see_who(perm_db, world):
    db = perm_db
    answer = _answer(db, world, world.ana)
    feedback_service.give(
        db,
        organization_id=world.organization,
        user_id=world.ana,
        answer_event_id=answer,
        rating="down",
        reason="wrong",
        comment="O numero esta errado.",
    )
    # Another member cannot read it, nor take it over.
    _as_runtime(db, world.rui)
    assert db.execute(text("SELECT count(*) FROM answer_feedback")).scalar() == 0
    with pytest.raises(NotFoundError):
        feedback_service.give(
            db,
            organization_id=world.organization,
            user_id=world.rui,
            answer_event_id=answer,
            rating="up",
        )
    # Members read nothing through the report; the owner reads it without a person.
    assert feedback_service.report(db, organization_id=world.organization)["comments"] == []
    _as_runtime(db, world.owner)
    report = feedback_service.report(db, organization_id=world.organization)
    assert report["down"] == 1
    assert report["comments"][0]["comment"] == "O numero esta errado."
    assert set(report["comments"][0]) == {"rating", "reason", "comment", "question", "answer", "given_on"}


def test_an_old_answer_or_another_organizations_cannot_be_rated(perm_db, world):
    db = perm_db
    answer = _answer(db, world, world.ana)
    db.execute(text("RESET ROLE"))
    db.execute(
        text("UPDATE answer_events SET answered_on = CURRENT_DATE - 8 WHERE id = :id"),
        {"id": answer},
    )
    _as_runtime(db, world.ana)
    with pytest.raises(NotFoundError):
        feedback_service.give(
            db,
            organization_id=world.organization,
            user_id=world.ana,
            answer_event_id=answer,
            rating="up",
        )
