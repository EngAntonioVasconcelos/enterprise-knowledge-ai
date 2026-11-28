import uuid

import pytest

from app.api.routes import answers
from app.core.errors import TooManyRequestsError
from app.services import question_limits
from tests.test_history import _result


def _limits(monkeypatch, per_hour, per_day):
    monkeypatch.setattr(question_limits.settings, "QUESTIONS_PER_HOUR", per_hour)
    monkeypatch.setattr(question_limits.settings, "QUESTIONS_PER_DAY", per_day)


def test_the_hour_limit_refuses_and_says_when_to_come_back(monkeypatch):
    _limits(monkeypatch, 3, 0)
    person = uuid.uuid4()
    for second in (0, 10, 20):
        question_limits.check_and_count(person, now=1000.0 + second)
    with pytest.raises(TooManyRequestsError) as refused:
        question_limits.check_and_count(person, now=1030.0)
    # The first of the three leaves the hour at 1000 + 3600.
    assert refused.value.retry_after == 3571
    # Another person is not affected, and an hour later it is allowed again.
    question_limits.check_and_count(uuid.uuid4(), now=1030.0)
    question_limits.check_and_count(person, now=1000.0 + 3601)


def test_the_day_limit_counts_across_hours(monkeypatch):
    _limits(monkeypatch, 0, 2)
    person = uuid.uuid4()
    question_limits.check_and_count(person, now=0.0)
    question_limits.check_and_count(person, now=5 * 3600.0)
    with pytest.raises(TooManyRequestsError):
        question_limits.check_and_count(person, now=10 * 3600.0)
    question_limits.check_and_count(person, now=24 * 3600.0 + 1)


def test_zero_turns_the_limits_off(monkeypatch):
    _limits(monkeypatch, 0, 0)
    person = uuid.uuid4()
    for second in range(50):
        question_limits.check_and_count(person, now=float(second))


@pytest.fixture
def organization(client):
    return client.post(
        "/api/v1/organizations/",
        json={"name": "Limits Org", "slug": f"limits-{uuid.uuid4().hex[:8]}"},
    ).json()


def test_the_route_answers_429_before_calling_the_model(client, organization, monkeypatch):
    _limits(monkeypatch, 1, 0)
    calls = []

    def answer(db, **kwargs):
        calls.append(kwargs["question"])
        return _result()

    monkeypatch.setattr(answers, "answer_question", answer)
    url = f"/api/v1/organizations/{organization['id']}/answers/"
    assert client.post(url, json={"question": "Quantos dias de ferias tenho?"}).status_code == 200
    refused = client.post(url, json={"question": "E os estagiarios?"})
    assert refused.status_code == 429
    assert int(refused.headers["Retry-After"]) > 0
    assert calls == ["Quantos dias de ferias tenho?"]
