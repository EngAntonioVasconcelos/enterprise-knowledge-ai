"""Scheduled tasks and alerts through the API (ADR-009, Phase 2b)."""

import uuid
from datetime import datetime, timezone

import pytest

from app.core.config import settings
from app.services import task_service


@pytest.fixture
def organization(client):
    unique = uuid.uuid4().hex[:8]
    return client.post(
        "/api/v1/organizations/",
        json={"name": f"Tasks {unique}", "slug": f"tasks-{unique}"},
    ).json()


def _url(organization, path=""):
    return f"/api/v1/organizations/{organization['id']}/tasks/{path}"


def _create(client, organization, **overrides):
    body = {
        "question": "  quantas faturas   pendentes? ",
        "language": "pt",
        "frequency": "weekly",
        "weekday": 0,
        "hour": 8,
        "time_zone": "Europe/Lisbon",
    } | overrides
    return client.post(_url(organization), json=body)


def test_a_task_is_the_persons_question_on_their_schedule(client, organization):
    created = _create(client, organization)
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["question"] == "quantas faturas pendentes?"
    assert (task["frequency"], task["weekday"], task["hour"]) == ("weekly", 0, 8)
    assert task["enabled"] and task["last_run"] is None
    next_run = datetime.fromisoformat(task["next_run_at"])
    next_run = next_run if next_run.tzinfo else next_run.replace(tzinfo=timezone.utc)
    assert next_run > datetime.now(timezone.utc)
    assert [item["id"] for item in client.get(_url(organization)).json()] == [task["id"]]


@pytest.mark.parametrize(
    "overrides",
    [
        {"frequency": "weekly", "weekday": None},
        {"frequency": "daily", "weekday": 2},
        {"hour": 24},
        {"time_zone": "Mars/Olympus"},
        {"question": ""},
        {"frequency": "hourly"},
    ],
)
def test_a_wrong_schedule_is_refused(client, organization, overrides):
    assert _create(client, organization, **overrides).status_code in (400, 422)


def test_at_most_five_tasks_per_person(client, organization):
    for _ in range(5):
        assert _create(client, organization).status_code == 201
    assert _create(client, organization).status_code == 409
    first = client.get(_url(organization)).json()[0]["id"]
    assert client.patch(_url(organization, first), json={"enabled": False}).status_code == 200
    assert _create(client, organization).status_code == 201
    # Starting the paused one again would make six.
    assert client.patch(_url(organization, first), json={"enabled": True}).status_code == 409


def test_the_off_switch_refuses_new_tasks(client, organization, monkeypatch):
    monkeypatch.setattr(settings, "AGENT_ACTIONS_ENABLED", False)
    assert _create(client, organization).status_code == 409


def test_pause_start_again_and_delete(client, organization):
    task = _create(client, organization).json()
    paused = client.patch(_url(organization, task["id"]), json={"enabled": False}).json()
    assert not paused["enabled"]
    assert client.patch(_url(organization, task["id"]), json={"enabled": True}).json()["enabled"]
    assert client.delete(_url(organization, task["id"])).status_code == 204
    assert client.get(_url(organization)).json() == []
    assert client.delete(_url(organization, task["id"])).status_code == 404


def test_runs_and_alerts_are_kept_for_the_owner(client, db_session, organization):
    task = _create(client, organization).json()
    owner = db_session.get(task_service.AgentTask, uuid.UUID(task["id"])).user_id
    task_service.record_run(
        db_session,
        task_id=uuid.UUID(task["id"]),
        organization_id=uuid.UUID(organization["id"]),
        user_id=owner,
        language="pt",
        status="answered",
        answer="Existem 55 faturas pendentes [D1].",
        verified=True,
        data={"connection_name": "Vendas", "sql": "SELECT 55", "columns": ["n"], "rows": [[55]]},
    )
    db_session.commit()

    runs = client.get(_url(organization, f"{task['id']}/runs")).json()
    assert [run["answer"] for run in runs] == ["Existem 55 faturas pendentes [D1]."]
    assert client.get(_url(organization)).json()[0]["last_run"]["status"] == "answered"

    alerts_url = f"/api/v1/organizations/{organization['id']}/alerts/"
    alerts = client.get(alerts_url).json()
    assert alerts["unread"] == 1
    alert = alerts["alerts"][0]
    assert (alert["kind"], alert["question"], alert["read"]) == (
        "task_done",
        "quantas faturas pendentes?",
        False,
    )
    # An alert says what happened and where, never the answer.
    assert "Existem" not in str(alert) and "answer" not in alert
    assert client.post(alerts_url + "read").status_code == 204
    assert client.get(alerts_url).json()["unread"] == 0


def _utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "frequency, weekday, after, expected",
    [
        # Daily at 8:00 in Lisbon (UTC in winter, UTC+1 in summer).
        ("daily", None, _utc(2026, 11, 29, 7, 0), _utc(2026, 11, 29, 8, 0)),
        ("daily", None, _utc(2026, 11, 29, 8, 0), _utc(2026, 11, 30, 8, 0)),
        ("daily", None, _utc(2026, 7, 1, 6, 0), _utc(2026, 7, 1, 7, 0)),
        # Weekly on Monday (0): 29 Nov 2026 is a Sunday.
        ("weekly", 0, _utc(2026, 11, 29, 12, 0), _utc(2026, 11, 30, 8, 0)),
        ("weekly", 6, _utc(2026, 11, 29, 9, 0), _utc(2026, 12, 6, 8, 0)),
        # Across the clock change of 25 Oct 2026: 8:00 local is 8:00 UTC again.
        ("daily", None, _utc(2026, 10, 24, 12, 0), _utc(2026, 10, 25, 8, 0)),
    ],
)
def test_the_next_run_is_at_the_local_hour(frequency, weekday, after, expected):
    assert task_service.next_run(frequency, weekday, 8, "Europe/Lisbon", after) == expected
