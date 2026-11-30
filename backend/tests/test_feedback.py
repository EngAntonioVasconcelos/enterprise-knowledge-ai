"""Feedback on answers (AL50): the person who got an answer says whether it
was useful; the dashboard shows totals, reasons and comments, never who."""

import uuid

import pytest
from sqlalchemy import select

from app.models import AnswerFeedback
from tests.test_history import _ask


@pytest.fixture
def organization(client):
    return client.post(
        "/api/v1/organizations/",
        json={"name": "Feedback Org", "slug": f"feedback-{uuid.uuid4().hex[:8]}"},
    ).json()


def _feedback(client, organization, answer_id, **body):
    return client.post(
        f"/api/v1/organizations/{organization['id']}/answers/{answer_id}/feedback",
        json=body,
    )


def test_an_answer_carries_the_id_to_rate_it(client, monkeypatch, organization):
    answer = _ask(client, monkeypatch, organization).json()
    assert uuid.UUID(answer["answer_id"])


def test_useful_then_changed_to_not_useful_with_a_reason(
    client, db_session, monkeypatch, organization
):
    answer_id = _ask(client, monkeypatch, organization).json()["answer_id"]
    first = _feedback(client, organization, answer_id, rating="up", reason="wrong")
    assert first.status_code == 200, first.text
    # A reason belongs only to "not useful".
    assert first.json() == {"rating": "up", "reason": None, "shared": False}

    second = _feedback(
        client,
        organization,
        answer_id,
        rating="down",
        reason="incomplete",
        comment="  Falta o   valor por regiao. ",
    )
    assert second.json() == {"rating": "down", "reason": "incomplete", "shared": False}
    rows = db_session.scalars(select(AnswerFeedback)).all()
    assert len(rows) == 1
    assert rows[0].comment == "Falta o valor por regiao."
    assert rows[0].shared_question is None


def test_the_question_reaches_the_admins_only_when_shared(client, monkeypatch, organization):
    answer_id = _ask(client, monkeypatch, organization).json()["answer_id"]
    assert _feedback(
        client,
        organization,
        answer_id,
        rating="down",
        reason="sources",
        question="Quantos dias de ferias tenho?",
        answer="Tens 25 dias.",
    ).json()["shared"] is False
    shared = _feedback(
        client,
        organization,
        answer_id,
        rating="down",
        reason="sources",
        share=True,
        question="Quantos dias de ferias tenho?",
        answer="Tens 25 dias.",
    )
    assert shared.json()["shared"] is True

    report = client.get(f"/api/v1/organizations/{organization['id']}/dashboard/feedback").json()
    assert report["down"] == 1 and report["up"] == 0
    assert report["reasons"]["sources"] == 1
    assert report["comments"] == [
        {
            "rating": "down",
            "reason": "sources",
            "comment": None,
            "question": "Quantos dias de ferias tenho?",
            "answer": "Tens 25 dias.",
            "given_on": report["comments"][0]["given_on"],
        }
    ]
    # Never who gave it.
    assert "user" not in str(report).lower()


def test_the_dashboard_counts_feedback(client, monkeypatch, organization):
    for rating in ("up", "up", "down"):
        answer_id = _ask(client, monkeypatch, organization).json()["answer_id"]
        _feedback(client, organization, answer_id, rating=rating)
    dashboard = client.get(f"/api/v1/organizations/{organization['id']}/dashboard/").json()
    assert dashboard["feedback"]["up"] == 2
    assert dashboard["feedback"]["down"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"rating": "maybe"},
        {"rating": "down", "reason": "rude"},
        {"rating": "up", "comment": "x" * 501},
        {"rating": "up", "who": "me"},
    ],
)
def test_bad_feedback_is_refused(client, monkeypatch, organization, body):
    answer_id = _ask(client, monkeypatch, organization).json()["answer_id"]
    assert _feedback(client, organization, answer_id, **body).status_code == 422


def test_feedback_needs_an_answer_of_this_organization(client, organization):
    assert _feedback(client, organization, uuid.uuid4(), rating="up").status_code == 404
