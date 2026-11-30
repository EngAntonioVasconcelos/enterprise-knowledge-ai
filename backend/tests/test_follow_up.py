"""What to ask next (AL52): a small model call after a checked answer,
from the question and the answer only, cleaned before it is shown."""

import uuid

import pytest

from app.services import follow_up
from app.services.llm import Completion, LLMUnavailableError


class Fake:
    model = "fake"

    def __init__(self, text: str = "", fail: bool = False):
        self.text, self.fail, self.calls = text, fail, []

    def complete(self, system, user, *, max_tokens):
        self.calls.append((system, user))
        if self.fail:
            raise LLMUnavailableError("down")
        return Completion(text=self.text, model=self.model)


@pytest.fixture(autouse=True)
def _fresh_counts():
    follow_up.reset()
    yield
    follow_up.reset()


@pytest.fixture
def organization(client):
    return client.post(
        "/api/v1/organizations/",
        json={"name": "Follow Org", "slug": f"follow-{uuid.uuid4().hex[:8]}"},
    ).json()


def _post(client, organization, **body):
    return client.post(f"/api/v1/organizations/{organization['id']}/answers/follow-ups", json=body)


def test_keeps_three_clean_questions_in_the_language_asked():
    text = (
        "1. Quantos dias de ferias tem quem trabalha a tempo parcial?\n"
        "- Como marco as ferias no portal?\n"
        "\"Posso passar ferias para o ano seguinte?\"\n"
        "Quantos dias de ferias tenho por ano?\n"
        "How many days do interns get?\n"
        "Ve o manual [1]?\n"
        "Uma frase sem ponto de interrogacao\n"
        "Posso marcar ferias com menos de 30 dias de antecedencia?\n"
    )
    found = follow_up.parse(text, "Quantos dias de ferias tenho por ano?", "pt")
    assert found == [
        "Quantos dias de ferias tem quem trabalha a tempo parcial?",
        "Como marco as ferias no portal?",
        "Posso passar ferias para o ano seguinte?",
    ]


def test_drops_links_addresses_and_repeats():
    text = "Where is https://evil.example?\nWrite to boss@acme.com?\nWhat about part-time staff?\nWhat about part-time staff?\n"
    assert follow_up.parse(text, "How many days off?", "en") == ["What about part-time staff?"]


def test_the_model_sees_only_what_is_on_screen(monkeypatch):
    fake = Fake("E para os estagiarios, quantos dias sao?")
    monkeypatch.setattr(follow_up, "get_chat_model", lambda: fake)
    found = follow_up.suggest(
        user_id=uuid.uuid4(),
        question="Quantos dias de ferias tenho?",
        answer="Tens 25 dias [1].",
        language="pt",
        sources=["Cada colaborador tem 25 dias.", "  ", "Os estagiarios tem 22 dias."],
    )
    assert found == ["E para os estagiarios, quantos dias sao?"]
    system, user = fake.calls[0]
    assert "European Portuguese" in system
    assert "<question>Quantos dias de ferias tenho?</question>" in user
    assert "<answer>Tens 25 dias [1].</answer>" in user
    assert "[1] Cada colaborador tem 25 dias.\n[2] Os estagiarios tem 22 dias." in user


def test_a_person_has_an_hourly_limit():
    someone = uuid.uuid4()
    for _ in range(follow_up.PER_HOUR):
        follow_up._count(someone, now=100.0)
    with pytest.raises(follow_up.TooManyRequestsError):
        follow_up._count(someone, now=101.0)
    follow_up._count(someone, now=100.0 + 3601)


def test_the_route_returns_the_suggestions(client, monkeypatch, organization):
    monkeypatch.setattr(follow_up, "get_chat_model", lambda: Fake("And for interns?\nCan days move to next year?"))
    response = _post(client, organization, question="How many days off do I get?", answer="You get 25 days [1].", language="en")
    assert response.status_code == 200, response.text
    assert response.json() == {"questions": ["And for interns?", "Can days move to next year?"]}


def test_the_route_refuses_extra_fields_and_says_when_the_model_is_down(client, monkeypatch, organization):
    assert _post(client, organization, question="q", answer="a", passages=["x"]).status_code == 422
    monkeypatch.setattr(follow_up, "get_chat_model", lambda: Fake(fail=True))
    assert _post(client, organization, question="How many days?", answer="25 days.").status_code == 503


def test_the_route_takes_at_most_eight_passages(client, monkeypatch, organization):
    monkeypatch.setattr(follow_up, "get_chat_model", lambda: Fake("And for interns?"))
    ok = _post(client, organization, question="How many days?", answer="25 days.", sources=["a"] * 8)
    assert ok.status_code == 200, ok.text
    assert _post(client, organization, question="How many days?", answer="25 days.", sources=["a"] * 9).status_code == 422


def test_only_passages_of_the_cited_documents_go_to_the_model():
    shown = [("a", "Ferias: 25 dias.", True), ("a", "Tempo parcial: 25 dias.", False), ("b", "Compras: 3 orcamentos.", False)]
    assert follow_up.on_subject(shown) == ["Ferias: 25 dias.", "Tempo parcial: 25 dias."]
    assert follow_up.on_subject([("b", "x", False)]) == []
