"""The outbox accepts an agent e-mail only for a confirmed e-mail action of
the caller, to an address it keeps, once (migrations a8c3e5f7b9d1 and
b6d4f8a2c5e7). send_email to colleagues is in test_send_email_rls."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import insert, select, text

from app.models import EmailOutbox
from app.services import action_service
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db
_as_runtime = permissions._as_runtime
_refused = permissions._refused


@pytest.fixture
def world(perm_db):
    return permissions.World(perm_db)


def _propose(db, world, user_id):
    _as_runtime(db, user_id)
    action = action_service.propose_email(
        db,
        organization_id=world.organization,
        user_id=user_id,
        question="quantos dias de ferias tenho?",
        answer="Tens 25 dias uteis [1].",
        language="pt",
        sources=[{"number": 1, "title": "Manual", "heading": None, "snippet": "25 dias"}],
    )
    db.flush()
    return action


def _row(world, action_id, recipient):
    now = datetime.now(timezone.utc)
    return insert(EmailOutbox).values(
        organization_id=world.organization,
        kind="agent_email",
        reference_id=action_id,
        recipient=recipient,
        subject="s",
        body="b",
        created_at=now,
        expires_at=now + timedelta(days=1),
    )


def test_send_reaches_the_outbox_for_the_persons_own_address(perm_db, world):
    db = perm_db
    action = _propose(db, world, world.ana)
    assert action.arguments["recipients"] == [f"ana@{world.domain}"]
    _as_runtime(db, world.ana)
    done = action_service.confirm(
        db,
        organization_id=world.organization,
        action_id=action.id,
        user_id=world.ana,
        user_email=f"ana@{world.domain}",
        role="member",
        body="Ola",
    )
    assert done.status == "done"
    db.execute(text("RESET ROLE"))
    rows = db.scalars(select(EmailOutbox).where(EmailOutbox.reference_id == action.id)).all()
    assert [(row.recipient, row.body) for row in rows] == [(f"ana@{world.domain}", "Ola")]


def test_the_outbox_refuses_other_addresses_and_unconfirmed_or_foreign_actions(perm_db, world):
    db = perm_db
    # Ids only: a rolled-back savepoint expires the objects, and ana may not
    # load rui's action again.
    mine = _propose(db, world, world.ana).id
    theirs = _propose(db, world, world.rui).id

    _as_runtime(db, world.ana)
    # Not confirmed yet.
    _refused(db, _row(world, mine, f"ana@{world.domain}"), "row-level security")
    db.execute(
        text(
            "UPDATE agent_actions SET status = 'confirmed', decided_at = now(), "
            "arguments = arguments || '{\"via\": \"eka\"}'::jsonb WHERE id = :id"
        ),
        {"id": mine},
    )
    # To someone else's address, even with a confirmed action.
    _refused(db, _row(world, mine, "attacker@evil.test"), "row-level security")
    _refused(db, _row(world, mine, f"rui@{world.domain}"), "row-level security")
    # For someone else's action.
    _refused(db, _row(world, theirs, f"ana@{world.domain}"), "row-level security")
    # The one allowed row, once.
    with db.begin_nested():
        db.execute(_row(world, mine, f"ana@{world.domain}"))
    _refused(db, _row(world, mine, f"ana@{world.domain}"), "uq_email_outbox_reference")
    db.execute(text("RESET ROLE"))
    assert len(db.scalars(select(EmailOutbox).where(EmailOutbox.reference_id == mine)).all()) == 1
