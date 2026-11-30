"""The daily model check (C2) and the reason of a failed call in the log (C1)."""

import logging

import httpx

from app.services import llm
from app.services.llm import Completion, LLMUnavailableError
from scripts import check_model


class Model:
    model = "fake-small"

    def __init__(self, text="OK", error=None):
        self.text, self.error = text, error

    def complete(self, system, user, *, max_tokens):
        if self.error:
            raise LLMUnavailableError(self.error)
        return Completion(text=self.text, model=self.model)


def test_ok_when_the_model_answers(monkeypatch, capsys):
    monkeypatch.setattr(check_model, "get_chat_model", lambda: Model())
    assert check_model.main() == 0
    assert capsys.readouterr().out.startswith("OK model=fake-small ms=")


def test_failed_with_the_reason(monkeypatch, capsys):
    monkeypatch.setattr(
        check_model, "get_chat_model", lambda: Model(error="the language model answered with status 401")
    )
    assert check_model.main() == 1
    assert capsys.readouterr().out == "FAILED: the language model answered with status 401\n"
    monkeypatch.setattr(check_model, "get_chat_model", lambda: Model(text="  "))
    assert check_model.main() == 1


def test_a_refused_key_is_logged_with_its_status_and_never_the_key(caplog):
    def refuse(request):
        return httpx.Response(401, json={"message": "Unauthorized", "echo": request.headers["authorization"]})

    model = llm.OpenAICompatible(
        "https://models.example/v1", "small", "secret-key-123", 5.0, transport=httpx.MockTransport(refuse)
    )
    with caplog.at_level(logging.WARNING, logger="eka.llm"):
        try:
            model.complete("s", "u", max_tokens=5)
        except LLMUnavailableError as error:
            assert "401" in str(error)
    assert "model call failed model=small status=401" in caplog.text
    assert "secret-key-123" not in caplog.text
