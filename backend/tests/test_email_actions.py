"""E-mailing a checked answer to oneself (ADR-009, Phase 2c): a draft the
person may edit, sent once after they press Send, always to their own
address."""

import uuid

import pytest
from sqlalchemy import select

from app.api.routes import answers
from app.core.config import settings
from app.models.agent_action import AgentAction
from app.models.email_outbox import EmailOutbox
from app.models.user import User
from tests.test_history import _result


@pytest.fixture
def organization(client):
    unique = uuid.uuid4().hex[:8]
    return client.post(
        "/api/v1/organizations/", json={"name": f"Mail {unique}", "slug": f"mail-{unique}"}
    ).json()


def _ask(client, monkeypatch, organization):
    monkeypatch.setattr(answers, "answer_question", lambda db, **kwargs: _result())
    response = client.post(
        f"/api/v1/organizations/{organization['id']}/answers/",
        json={"question": "quantos dias de ferias tenho?"},
    )
    assert response.status_code == 200, response.text
    return response.json()["email_action"]


def _confirm(client, organization, action_id, **edits):
    return client.post(
        f"/api/v1/organizations/{organization['id']}/actions/{action_id}/confirm",
        json=edits or None,
    )


def test_the_draft_goes_to_the_persons_own_address(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)
    owner = db_session.get(AgentAction, uuid.UUID(action["id"])).user_id
    email = db_session.get(User, owner).email
    assert action["kind"] == "send_email"
    assert action["draft"]["recipients"] == [email]
    assert action["draft"]["can_compose"] is True
    assert action["draft"]["recipient"] == email
    assert email in action["preview"]
    assert "Tens 25 dias uteis [1]." in action["draft"]["body"]
    assert "[1] Manual: Cada colaborador tem 25 dias uteis." in action["draft"]["body"]
    # Nothing is in the outbox before Send.
    assert db_session.scalars(select(EmailOutbox)).all() == []


def test_send_puts_the_edited_draft_in_the_outbox_once(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)
    sent = _confirm(client, organization, action["id"], subject="  Ferias   2027 ", body="So o essencial.")
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "done"
    again = _confirm(client, organization, action["id"], body="outra coisa")
    assert again.json()["status"] == "done"

    emails = db_session.scalars(select(EmailOutbox)).all()
    assert len(emails) == 1
    email = emails[0]
    assert (email.kind, email.recipient, email.subject, email.body) == (
        "agent_email",
        action["draft"]["recipient"],
        "Ferias 2027",
        "So o essencial.",
    )
    assert db_session.get(AgentAction, uuid.UUID(action["id"])).arguments == {}


def test_the_recipient_can_never_be_chosen(client, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)
    refused = _confirm(client, organization, action["id"], recipient="someone@else.test")
    assert refused.status_code == 422


def test_an_empty_subject_is_refused(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)
    assert _confirm(client, organization, action["id"], subject="   ").status_code == 400
    assert db_session.scalars(select(EmailOutbox)).all() == []


def test_with_sending_off_the_draft_opens_only_in_the_persons_e_mail(
    client, db_session, monkeypatch, organization
):
    monkeypatch.setattr(settings, "AGENT_EMAIL_ENABLED", False)
    action = _ask(client, monkeypatch, organization)
    assert action["draft"]["can_send"] is False
    refused = _confirm(client, organization, action["id"], body="Ola")
    assert refused.status_code == 400
    opened = _confirm(client, organization, action["id"], body="Ola", via="mailto")
    assert opened.json()["status"] == "done"
    assert db_session.scalars(select(EmailOutbox)).all() == []


def test_actions_off_offer_no_e_mail(client, monkeypatch, organization):
    monkeypatch.setattr(settings, "AGENT_ACTIONS_ENABLED", False)
    assert _ask(client, monkeypatch, organization) is None
