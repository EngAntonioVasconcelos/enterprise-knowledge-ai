"""Actions under an answer (ADR-009, Phase 2a): keep a checked answer as a
private report, only after the person confirms, and only once."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.api.routes import answers
from app.core.config import settings
from app.models.agent_action import AgentAction
from app.models.file_upload import FileUpload
from app.services import action_service
from tests.test_history import _result


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    return tmp_path


def _organization(client, uploads=True):
    unique = uuid.uuid4().hex[:8]
    organization = client.post(
        "/api/v1/organizations/",
        json={"name": f"Actions {unique}", "slug": f"actions-{unique}"},
    ).json()
    if uploads:
        client.post(
            f"/api/v1/organizations/{organization['id']}/connections/",
            json={"provider": "file_upload", "name": "Uploads"},
        )
    return organization


@pytest.fixture
def organization(client):
    return _organization(client)


def _ask(client, monkeypatch, organization, result=None):
    monkeypatch.setattr(answers, "answer_question", lambda db, **kwargs: result or _result())
    response = client.post(
        f"/api/v1/organizations/{organization['id']}/answers/",
        json={"question": "quantos dias de ferias tenho?"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _act(client, organization, action_id, verb):
    return client.post(f"/api/v1/organizations/{organization['id']}/actions/{action_id}/{verb}")


def test_a_checked_answer_offers_a_private_report(client, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)["action"]
    assert action["kind"] == "save_report"
    assert "Quantos dias de ferias tenho" in action["preview"]
    assert "1 fonte" in action["preview"] and "S\u00f3 tu o v\u00eas" in action["preview"]


def test_nothing_is_saved_until_the_person_confirms(
    client, db_session, monkeypatch, organization, storage
):
    action = _ask(client, monkeypatch, organization)["action"]
    assert db_session.scalars(select(FileUpload)).all() == []

    done = _act(client, organization, action["id"], "confirm")
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "done" and body["result_upload_id"]

    upload = db_session.get(FileUpload, uuid.UUID(body["result_upload_id"]))
    assert upload.visibility == "private"
    assert upload.filename.startswith("relatorio-quantos-dias-de-ferias-tenho-")
    report = next(storage.rglob("original")).read_text(encoding="utf-8")
    assert "Tens 25 dias uteis [1]." in report
    assert "[1] Manual" in report and "Cada colaborador tem 25 dias uteis." in report
    # Only cited sources go in the report.
    assert "Outro" not in report
    # Once done, the proposal no longer holds the answer.
    assert db_session.get(AgentAction, uuid.UUID(action["id"])).arguments == {}


def test_confirming_twice_saves_once(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)["action"]
    first = _act(client, organization, action["id"], "confirm").json()
    second = _act(client, organization, action["id"], "confirm").json()
    assert first == second
    assert len(db_session.scalars(select(FileUpload)).all()) == 1


def test_a_cancelled_proposal_never_runs(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)["action"]
    assert _act(client, organization, action["id"], "cancel").json()["status"] == "cancelled"
    assert _act(client, organization, action["id"], "confirm").json()["status"] == "cancelled"
    assert db_session.scalars(select(FileUpload)).all() == []


def test_an_expired_proposal_never_runs(client, db_session, monkeypatch, organization):
    action = _ask(client, monkeypatch, organization)["action"]
    row = db_session.get(AgentAction, uuid.UUID(action["id"]))
    row.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    assert _act(client, organization, action["id"], "confirm").json()["status"] == "expired"
    assert db_session.scalars(select(FileUpload)).all() == []


def test_no_offer_without_a_checked_answer(client, monkeypatch, organization):
    refused = _result()
    refused.abstained, refused.verified = True, False
    assert _ask(client, monkeypatch, organization, refused)["action"] is None
    unverified = _result()
    unverified.verified = False
    assert _ask(client, monkeypatch, organization, unverified)["action"] is None


def test_no_offer_without_a_place_for_files(client, monkeypatch):
    organization = _organization(client, uploads=False)
    assert _ask(client, monkeypatch, organization)["action"] is None


def test_the_off_switch_turns_offers_off(client, monkeypatch, organization):
    monkeypatch.setattr(settings, "AGENT_ACTIONS_ENABLED", False)
    assert _ask(client, monkeypatch, organization)["action"] is None


def test_actions_per_day_are_limited(client, monkeypatch, organization):
    monkeypatch.setattr(settings, "AGENT_ACTIONS_PER_DAY", 1)
    first = _ask(client, monkeypatch, organization)["action"]
    second = _ask(client, monkeypatch, organization)["action"]
    assert _act(client, organization, first["id"], "confirm").json()["status"] == "done"
    refused = _act(client, organization, second["id"], "confirm")
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "3600"


def test_an_unknown_action_is_not_found(client, organization):
    assert _act(client, organization, uuid.uuid4(), "confirm").status_code == 404


def test_viewers_are_not_offered_reports(db_session):
    assert (
        action_service.propose_report(
            db_session,
            organization_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            role="viewer",
            question="q",
            answer="a",
            language="pt",
            sources=[],
        )
        is None
    )


def test_a_data_report_shows_the_rows_and_the_query():
    report = action_service.render_report(
        {
            "title": "Faturas pendentes (29/11/2026)",
            "question": "quantas faturas pendentes?",
            "answer": "Existem 55 faturas pendentes [D1].",
            "language": "pt",
            "sources": [],
            "data": {
                "connection_name": "Vendas",
                "sql": "SELECT count(*) AS pendentes FROM sales.invoices",
                "columns": ["pendentes"],
                "rows": [[55]],
                "truncated": False,
            },
        },
        date(2026, 11, 29),
    )
    assert "## Dados: Vendas" in report
    assert "| pendentes |" in report and "| 55 |" in report
    assert "SELECT count(*) AS pendentes FROM sales.invoices" in report
    assert "29/11/2026" in report


def test_titles_and_file_names_are_short_and_plain():
    title = action_service.report_title("  faturas   pendentes por regi\u00e3o?  ", date(2026, 11, 29))
    assert title == "Faturas pendentes por regi\u00e3o (29/11/2026)"
    name = action_service.report_filename(title, date(2026, 11, 29))
    assert name == "relatorio-faturas-pendentes-por-regiao-29-11-2026-20261129.md"
    long = action_service.report_title("palavra " * 40, date(2026, 11, 29))
    assert len(long) <= action_service.MAX_TITLE_CHARS + 16
