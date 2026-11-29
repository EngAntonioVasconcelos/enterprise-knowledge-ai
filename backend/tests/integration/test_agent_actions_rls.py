"""The database rules for agent actions (ADR-009, migration c4e8a2f6b9d3):
only the person a proposal was made for sees and decides it, only the
allowed status changes happen, and the audit never holds the content."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import insert, select, text, update

from app.core.config import settings
from app.db.context import set_organization_context
from app.models import AgentAction, AuditEvent, FileUpload
from app.services import action_service
from app.services.connection_service import create_connection
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db
_as_runtime = permissions._as_runtime
_refused = permissions._refused


@pytest.fixture
def world(perm_db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    world = permissions.World(perm_db)
    set_organization_context(perm_db, organization_id=world.organization)
    create_connection(
        perm_db,
        organization_id=world.organization,
        actor_user_id=world.owner,
        provider="file_upload",
        name="Uploads",
        settings={},
    )
    perm_db.flush()
    return world


def _propose(db, world, user_id, answer="Tens 25 dias uteis [1]."):
    _as_runtime(db, user_id)
    action = action_service.propose_report(
        db,
        organization_id=world.organization,
        user_id=user_id,
        role="member",
        question="quantos dias de ferias tenho?",
        answer=answer,
        language="pt",
        sources=[{"number": 1, "title": "Manual", "heading": None, "snippet": "25 dias"}],
    )
    db.flush()
    return action.id


def _visible(db, user_id):
    _as_runtime(db, user_id)
    return db.scalars(select(AgentAction.id)).all()


def _email(world, user_id):
    name = {world.ana: "ana", world.rui: "rui", world.owner: "owner"}[user_id]
    return f"{name}@{world.domain}"


def _confirm(db, world, user_id, action_id):
    _as_runtime(db, user_id)
    return action_service.confirm(
        db,
        organization_id=world.organization,
        action_id=action_id,
        user_id=user_id,
        user_email=_email(world, user_id),
        role="member",
    )


def test_only_the_person_it_was_made_for_sees_a_proposal(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana)
    assert _visible(db, world.ana) == [mine]
    # Not the other member, not the owner, not an outsider.
    assert _visible(db, world.rui) == []
    assert _visible(db, world.owner) == []
    assert _visible(db, world.outsider) == []


def test_nobody_decides_or_forges_for_someone_else(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana)

    _as_runtime(db, world.rui)
    db.execute(update(AgentAction).where(AgentAction.id == mine).values(status="cancelled"))
    with pytest.raises(Exception):
        _confirm(db, world, world.rui, mine)
    now = datetime.now(timezone.utc)
    _as_runtime(db, world.rui)
    _refused(
        db,
        insert(AgentAction).values(
            id=uuid.uuid4(),
            organization_id=world.organization,
            user_id=world.ana,
            kind="save_report",
            status="proposed",
            arguments={},
            preview="forjada",
            created_at=now,
            expires_at=now + timedelta(hours=1),
        ),
        "row-level security",
    )
    _as_runtime(db, world.ana)
    assert db.get(AgentAction, mine).status == "proposed"


def test_only_the_allowed_status_changes_happen(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana)
    _as_runtime(db, world.ana)
    # Straight to done, without a confirmation: refused.
    _refused(
        db,
        update(AgentAction).where(AgentAction.id == mine).values(status="done"),
        "cannot go from proposed to done",
    )
    # Who it is for never changes.
    _refused(
        db,
        update(AgentAction).where(AgentAction.id == mine).values(user_id=world.rui),
        "keeps who, what and when",
    )
    assert _confirm(db, world, world.ana, mine).status == "done"
    # A finished action never runs again.
    _refused(
        db,
        update(AgentAction).where(AgentAction.id == mine).values(status="confirmed"),
        "cannot go from done to confirmed",
    )


def test_the_database_refuses_to_confirm_an_expired_proposal(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana)
    db.execute(text("RESET ROLE"))
    db.execute(
        text(
            "ALTER TABLE agent_actions DISABLE TRIGGER trg_check_agent_action_change"
        )
    )
    db.execute(
        text(
            "UPDATE agent_actions SET created_at = now() - interval '2 hours', "
            "expires_at = now() - interval '1 hour' WHERE id = :id"
        ),
        {"id": mine},
    )
    db.execute(
        text("ALTER TABLE agent_actions ENABLE TRIGGER trg_check_agent_action_change")
    )
    _as_runtime(db, world.ana)
    _refused(
        db,
        update(AgentAction).where(AgentAction.id == mine).values(status="confirmed"),
        "agent action expired",
    )
    assert _confirm(db, world, world.ana, mine).status == "expired"


def test_the_report_is_private_to_its_author(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana)
    action = _confirm(db, world, world.ana, mine)
    assert action.status == "done"
    upload = db.get(FileUpload, action.result_upload_id)
    assert upload.visibility == "private" and upload.uploaded_by == world.ana


def test_the_audit_says_what_happened_never_the_content(perm_db, world):
    db = perm_db
    mine = _propose(db, world, world.ana, answer="segredo-da-resposta")
    _confirm(db, world, world.ana, mine)

    db.execute(text("RESET ROLE"))
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.target_id == mine).order_by(AuditEvent.id)
    ).all()
    assert [event.action for event in events] == [
        "agent_action.proposed",
        "agent_action.confirmed",
        "agent_action.done",
    ]
    assert all(event.details == {"kind": "save_report"} for event in events)
    assert all(event.actor_user_id == world.ana for event in events)
    assert "segredo" not in str([event.details for event in events])


def test_the_worker_deletes_expired_proposals_without_reading_them(perm_db, world):
    db = perm_db
    old = _propose(db, world, world.ana)
    _propose(db, world, world.ana)
    db.execute(text("RESET ROLE"))
    db.execute(
        text("ALTER TABLE agent_actions DISABLE TRIGGER trg_check_agent_action_change")
    )
    db.execute(
        text(
            "UPDATE agent_actions SET created_at = now() - interval '2 hours', "
            "expires_at = now() - interval '1 hour' WHERE id = :id"
        ),
        {"id": old},
    )
    db.execute(
        text("ALTER TABLE agent_actions ENABLE TRIGGER trg_check_agent_action_change")
    )

    db.execute(text("SET ROLE eka_worker"))
    _refused(db, select(AgentAction), "permission denied")
    assert action_service.purge(db) == 1
    assert old not in _visible(db, world.ana) and len(_visible(db, world.ana)) == 1
