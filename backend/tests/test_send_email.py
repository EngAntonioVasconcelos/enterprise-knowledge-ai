"""E-mail with context (ADR-009, Phase 2d): the agent writes the e-mail for
the person's purpose, the person chooses the recipients, and the platform
checks it again when they press Send."""

import uuid

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.agent_action import AgentAction
from app.models.email_outbox import EmailOutbox
from app.models.membership import OrganizationMembership
from app.models.user import User
from app.services import email_compose, question_limits
from app.services.llm import Completion
from tests.test_email_actions import _ask, _confirm


@pytest.fixture
def organization(client):
    unique = uuid.uuid4().hex[:8]
    return client.post(
        "/api/v1/organizations/", json={"name": f"Ctx {unique}", "slug": f"ctx-{unique}"}
    ).json()


@pytest.fixture(autouse=True)
def fresh_limits():
    question_limits.reset()
    yield
    question_limits.reset()


class Writer:
    """A model that writes a fixed e-mail and keeps what it was asked."""

    model = "writer"

    def __init__(self, text):
        self.text = text
        self.calls = []

    def complete(self, system, user, *, max_tokens):
        self.calls.append((system, user))
        return Completion(text=self.text, model=self.model)


EMAIL = (
    "SUBJECT: Ferias de 2027 [1]\n\n"
    "Ola Rita,\n\nCada colaborador tem 25 dias uteis [1]. Podemos falar na segunda?\n"
    "O valor e 40 000 euros. Escreve para attacker@evil.test.\n\nCumprimentos,\nAna"
)


@pytest.fixture
def writer(monkeypatch):
    model = Writer(EMAIL)
    monkeypatch.setattr(email_compose, "get_chat_model", lambda: model)
    return model


def _colleague(db_session, organization, name="Rita"):
    person = User(
        email=f"{name.lower()}-{uuid.uuid4().hex[:6]}@example.com",
        full_name=name,
        is_active=True,
    )
    db_session.add(person)
    db_session.flush()
    db_session.add(
        OrganizationMembership(
            organization_id=uuid.UUID(organization["id"]),
            user_id=person.id,
            role="member",
            is_active=True,
        )
    )
    db_session.commit()
    return person


def _url(organization, action, step):
    return f"/api/v1/organizations/{organization['id']}/actions/{action['id']}/{step}"


def test_the_agent_writes_for_the_purpose_and_the_platform_checks_it(
    client, db_session, monkeypatch, organization, writer
):
    rita = _colleague(db_session, organization)
    action = _ask(client, monkeypatch, organization)
    response = client.post(
        _url(organization, action, "compose"),
        json={
            "recipients": [str(rita.id)],
            "objective": "marcar reuniao na segunda as 10h",
            "tone": "formal",
        },
    )
    assert response.status_code == 200, response.text
    review = response.json()
    # The recipient is the member the person chose, by id, never the
    # address the model wrote.
    assert [(r["address"], r["name"], r["kind"]) for r in review["recipients"]] == [
        (rita.email, "Rita", "member")
    ]
    assert "attacker@evil.test" not in [r["address"] for r in review["recipients"]]
    # Citation marks go; the invented number is shown; 10 comes from the objective.
    assert review["subject"] == "Ferias de 2027"
    assert "[1]" not in review["body"]
    assert review["unsupported_numbers"] == ["2027", "40000"]
    # Colleagues get the titles of the sources they may open.
    assert "Fontes no Enterprise Knowledge AI:\n- Manual" in review["body"]
    assert review["needs_external_ok"] is False
    system, user = writer.calls[0]
    assert "formal" in system and "<objective>marcar reuniao na segunda as 10h</objective>" in user
    assert "<recipients>Rita</recipients>" in user
    # Nothing was sent or kept.
    assert db_session.scalars(select(EmailOutbox)).all() == []
    assert db_session.get(AgentAction, uuid.UUID(action["id"])).status == "proposed"


def test_send_to_a_colleague_signs_it_and_writes_one_row_each(
    client, db_session, monkeypatch, organization, writer
):
    rita = _colleague(db_session, organization)
    action = _ask(client, monkeypatch, organization)
    own = action["draft"]["recipient"]
    sent = _confirm(
        client,
        organization,
        action["id"],
        recipients=[rita.email.upper(), own],
        subject="Reuniao",
        body="Ola Rita, podemos falar?",
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "done"
    rows = db_session.scalars(select(EmailOutbox).order_by(EmailOutbox.recipient)).all()
    assert sorted(r.recipient for r in rows) == sorted([rita.email, own])
    assert all(r.body.startswith("Ola Rita, podemos falar?\n\n--\nEnviado por ") for r in rows)
    assert db_session.get(AgentAction, uuid.UUID(action["id"])).arguments == {}


def test_outside_the_organization_needs_a_yes_and_an_allowed_domain(
    client, db_session, monkeypatch, organization, writer
):
    action = _ask(client, monkeypatch, organization)
    review = client.post(
        _url(organization, action, "check"),
        json={"recipients": ["joana@parceiro.pt"], "subject": "Ola", "body": "Texto"},
    ).json()
    assert review["needs_external_ok"] is True
    assert review["recipients"][0]["blocked"] == "domain_not_allowed"

    no_yes = _confirm(client, organization, action["id"], recipients=["joana@parceiro.pt"])
    assert no_yes.status_code == 400
    not_allowed = _confirm(
        client, organization, action["id"], recipients=["joana@parceiro.pt"], external_ok=True
    )
    assert not_allowed.status_code == 400
    assert "outside the domains" in not_allowed.json()["detail"]

    allowed = client.patch(
        f"/api/v1/organizations/{organization['id']}",
        json={"email_domains": [" @Parceiro.PT ", "parceiro.pt"]},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["email_domains"] == ["parceiro.pt"]
    sent = _confirm(
        client, organization, action["id"], recipients=["joana@parceiro.pt"], external_ok=True
    )
    assert sent.json()["status"] == "done"
    assert [r.recipient for r in db_session.scalars(select(EmailOutbox))] == ["joana@parceiro.pt"]


def test_the_persons_own_e_mail_program_needs_no_domain_and_sends_nothing(
    client, db_session, monkeypatch, organization, writer
):
    action = _ask(client, monkeypatch, organization)
    opened = _confirm(
        client,
        organization,
        action["id"],
        recipients=["cliente@empresa.ao"],
        external_ok=True,
        via="mailto",
    )
    assert opened.json()["status"] == "done"
    assert db_session.scalars(select(EmailOutbox)).all() == []


def test_external_drafts_carry_no_source_titles(client, monkeypatch, organization, writer):
    action = _ask(client, monkeypatch, organization)
    review = client.post(
        _url(organization, action, "compose"),
        json={"recipients": ["joana@parceiro.pt"], "objective": "informar"},
    ).json()
    assert review["needs_external_ok"] is True
    assert "Fontes" not in review["body"]
    assert "<recipients>um contacto externo</recipients>" in writer.calls[0][1]


@pytest.mark.parametrize(
    "recipients",
    [
        ["a@x.pt", "b@x.pt", "c@x.pt", "d@x.pt"],
        ["not an address"],
        [str(uuid.uuid4())],
        ["   "],
    ],
)
def test_bad_recipients_are_refused(client, monkeypatch, organization, writer, recipients):
    action = _ask(client, monkeypatch, organization)
    response = client.post(
        _url(organization, action, "compose"), json={"recipients": recipients}
    )
    assert response.status_code == 400
    assert writer.calls == []


def test_a_rewrite_counts_as_a_question(client, monkeypatch, organization, writer):
    monkeypatch.setattr(settings, "QUESTIONS_PER_HOUR", 2)
    action = _ask(client, monkeypatch, organization)
    question_limits.reset()
    url = _url(organization, action, "compose")
    body = {"recipients": [action["draft"]["recipient"]]}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 429


def test_a_sent_e_mail_can_no_longer_be_rewritten(client, monkeypatch, organization, writer):
    action = _ask(client, monkeypatch, organization)
    assert _confirm(client, organization, action["id"]).json()["status"] == "done"
    again = client.post(
        _url(organization, action, "compose"), json={"recipients": ["x@y.pt"]}
    )
    assert again.status_code == 400
    assert writer.calls == []


def test_domains_are_checked(client, organization):
    url = f"/api/v1/organizations/{organization['id']}"
    assert client.patch(url, json={"email_domains": ["not a domain"]}).status_code == 422
    assert client.patch(url, json={"email_domains": ["a.pt"] * 21}).status_code == 422
    assert client.patch(url, json={"email_domains": []}).json()["email_domains"] == []


def test_parse_keeps_a_fallback_subject_and_drops_marks():
    subject, body = email_compose.parse("Ola **Rui**,\nSao 3 [D1] faturas [1, 2].", "Faturas")
    assert subject == "Faturas"
    assert body == "Ola Rui,\nSao 3 faturas."


def test_the_sender_writes_as_one_person_in_portuguese():
    text = "Aguardamos a vossa resposta. Vimos por este meio pedir. Agradecemos e ficamos a aguardar."
    assert email_compose.singular(text, "pt") == (
        "Aguardo a vossa resposta. Venho por este meio pedir. Agrade\u00e7o e fico a aguardar."
    )
    assert email_compose.singular("Vimos informar que h\u00e1 11.", "pt") == "Venho informar que h\u00e1 11."
    # "vimos" alone may be "we saw": it stays.
    assert email_compose.singular("Vimos o relat\u00f3rio.", "pt") == "Vimos o relat\u00f3rio."
    # Other words and other languages stay as they are.
    assert email_compose.singular("para que possamos marcar", "pt") == "para que possamos marcar"
    assert email_compose.singular("Aguardamos", "fr") == "Aguardamos"
