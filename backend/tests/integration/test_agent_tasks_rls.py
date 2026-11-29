"""The database rules for scheduled tasks (ADR-009, Phase 2b, migration
e1f5b3a7c9d2), and the scheduler acting only as the owner of a due task."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.models import AgentTask, AuditEvent, Notification, TaskRun
from app.services import scheduler, task_service
from app.services.answer_service import Source
from app.services.membership_service import deactivate_membership
from app.services.search_service import SearchHit
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db
_as_runtime = permissions._as_runtime
_refused = permissions._refused


@pytest.fixture
def world(perm_db):
    return permissions.World(perm_db)


def _task(db, world, user_id, **overrides):
    _as_runtime(db, user_id)
    permissions.set_organization_context(db, organization_id=world.organization)
    values = {
        "question": "quantas faturas pendentes?",
        "language": "pt",
        "frequency": "daily",
        "weekday": None,
        "hour": 8,
        "time_zone": "Europe/Lisbon",
    } | overrides
    task = task_service.create_task(
        db, organization_id=world.organization, user_id=user_id, **values
    )
    return task.id


def _make_due(db, task_id):
    db.execute(text("RESET ROLE"))
    db.execute(
        text("UPDATE agent_tasks SET next_run_at = now() - interval '1 minute' WHERE id = :id"),
        {"id": task_id},
    )
    db.execute(text("SET ROLE eka_runtime"))


def _sessions(db):
    connection = db.connection()

    def open_session():
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        session.execute(text("SET ROLE eka_runtime"))
        return session

    return open_session


def _answer(text_="Existem 55 faturas pendentes [1].", fail=False):
    def answer(db, **kwargs):
        if fail:
            raise RuntimeError("model down")
        hit = SearchHit(
            chunk_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            version_id=uuid.uuid4(),
            title="Manual",
            heading=None,
            snippet="55 pendentes",
            start_char=0,
            end_char=12,
            score=1.0,
            content="55 pendentes",
        )
        answer.calls.append(db.info.get("user_id"))
        return SimpleNamespace(
            answer=text_, abstained=False, verified=True, language="pt",
            cited=[1], sources=[Source(1, hit)], data=None,
        )

    answer.calls = []
    return answer


def test_only_the_owner_sees_a_task_its_runs_and_alerts(perm_db, world):
    db = perm_db
    mine = _task(db, world, world.ana)
    _as_runtime(db, world.ana)
    task_service.record_run(
        db, task_id=mine, organization_id=world.organization, user_id=world.ana,
        language="pt", status="answered", answer="x",
    )
    db.flush()
    for other in (world.rui, world.owner, world.outsider):
        _as_runtime(db, other)
        assert db.scalars(select(AgentTask.id)).all() == []
        assert db.scalars(select(TaskRun.id)).all() == []
        assert db.scalars(select(Notification.id)).all() == []
    _as_runtime(db, world.rui)
    db.execute(update(AgentTask).values(enabled=False))
    _as_runtime(db, world.ana)
    assert db.get(AgentTask, mine).enabled


def test_the_database_sets_the_schedule_and_keeps_the_question(perm_db, world):
    db = perm_db
    mine = _task(db, world, world.ana, frequency="weekly", weekday=0)
    _as_runtime(db, world.ana)
    task = db.get(AgentTask, mine)
    db.execute(text("RESET ROLE"))
    from_db = db.execute(
        text(
            "SELECT app_private.next_task_run('weekly', 0, 8, 'Europe/Lisbon', :after)"
        ),
        {"after": datetime(2026, 11, 29, 12, tzinfo=timezone.utc)},
    ).scalar_one()
    assert from_db == task_service.next_run(
        "weekly", 0, 8, "Europe/Lisbon", datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    )
    _as_runtime(db, world.ana)
    assert task.next_run_at > datetime.now(timezone.utc)
    _refused(
        db,
        update(AgentTask).where(AgentTask.id == mine).values(question="outra"),
        "keeps its question and schedule",
    )


def test_the_database_refuses_a_sixth_task(perm_db, world):
    db = perm_db
    for _ in range(5):
        _task(db, world, world.ana)
    _as_runtime(db, world.ana)
    _refused(
        db,
        text(
            "INSERT INTO agent_tasks (id, organization_id, user_id, question, language, "
            "frequency, hour, time_zone, next_run_at) VALUES (gen_random_uuid(), :o, :u, "
            "'q', 'pt', 'daily', 8, 'Europe/Lisbon', now())"
        ).bindparams(o=world.organization, u=world.ana),
        "at most five enabled tasks",
    )


def test_the_scheduler_runs_a_due_task_once_as_its_owner(perm_db, world):
    db = perm_db
    mine = _task(db, world, world.ana)
    _task(db, world, world.rui)  # not due
    _make_due(db, mine)
    answer = _answer()

    assert scheduler.run_one(_sessions(db), answer=answer) is True
    # Nothing else was due, and the same task is not taken twice.
    assert scheduler.run_one(_sessions(db), answer=answer) is False
    assert answer.calls == [str(world.ana)]

    _as_runtime(db, world.ana)
    runs = db.scalars(select(TaskRun)).all()
    assert [(run.status, run.answer) for run in runs] == [
        ("answered", "Existem 55 faturas pendentes [1].")
    ]
    assert runs[0].sources[0]["title"] == "Manual"
    assert [alert.kind for alert in db.scalars(select(Notification))] == ["task_done"]
    task = db.get(AgentTask, mine)
    assert task.next_run_at > datetime.now(timezone.utc) and task.last_run_at is not None


def test_a_failed_run_is_kept_and_told(perm_db, world):
    db = perm_db
    mine = _task(db, world, world.ana)
    _make_due(db, mine)
    assert scheduler.run_one(_sessions(db), answer=_answer(fail=True)) is True
    _as_runtime(db, world.ana)
    assert [run.status for run in db.scalars(select(TaskRun))] == ["failed"]
    assert [alert.kind for alert in db.scalars(select(Notification))] == ["task_failed"]


def test_a_task_stops_when_its_owner_leaves(perm_db, world):
    db = perm_db
    mine = _task(db, world, world.rui)
    _make_due(db, mine)
    permissions._authenticate_as(db, world.owner)
    permissions.set_organization_context(db, organization_id=world.organization)
    deactivate_membership(
        db, organization_id=world.organization, actor_user_id=world.owner, user_id=world.rui
    )
    db.flush()
    answer = _answer()

    assert scheduler.run_one(_sessions(db), answer=answer) is False
    assert answer.calls == []
    db.execute(text("RESET ROLE"))
    task = db.get(AgentTask, mine)
    db.refresh(task)
    assert (task.enabled, task.stopped_reason) == (False, "membership")
    events = db.scalars(select(AuditEvent.action).where(AuditEvent.target_id == mine)).all()
    assert events == ["agent_task.created", "agent_task.paused"]


def test_only_the_runtime_login_may_claim_tasks(perm_db, world):
    db = perm_db
    db.execute(text("SET ROLE eka_worker"))
    _refused(db, text("SELECT * FROM app_private.claim_due_task()"), "permission denied")
