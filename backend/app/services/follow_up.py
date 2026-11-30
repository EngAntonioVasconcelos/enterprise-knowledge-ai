"""What to ask next, under a checked answer (AL52).

A separate, small model call made after the answer is shown, so the
measured answer prompts (answer_v5, data_answer_v6) stay as they are and a
failure here never touches an answer. The model sees only the question and
the answer the person already has, never other documents: it cannot
suggest anything the person may not read. The suggestions are plain text
the person may click to ask; asking still goes through search, permissions
and the checks like any question.

Measured with scripts/evaluate_follow_ups.py: how many suggestions come
back, in the right language, and how many of them get a checked answer.
"""

import re
import threading
import time
import uuid
from collections import deque

from app.core.errors import TooManyRequestsError, UnavailableError
from app.services.answer_service import LANGUAGES, question_language
from app.services.llm import LLMUnavailableError, get_chat_model
from app.services.prompts import load_prompt

PROMPT_NAME = "follow_up"
PROMPT_VERSION = "v1"
MAX_TOKENS = 160
MAX_SUGGESTIONS = 3
MIN_CHARS = 8
MAX_CHARS = 120
# Suggestions cost a model call: a person may ask for them at most this
# often (memory of the API process, like question_limits).
PER_HOUR = 60

LANGUAGE_NAMES = {
    "pt": "European Portuguese (Portugal), informal: verb forms such as \"tenho\" or \"posso\"",
    "en": "English",
    "fr": "French",
}

_lock = threading.Lock()
_asked: dict[uuid.UUID, deque[float]] = {}

LEADING = re.compile(r"^\s*(?:[-*\u2022]+|\d+[.)]|[\"'\u00ab\u201c])\s*")
TRAILING_QUOTES = re.compile(r"[\"'\u00bb\u201d]+$")
NOT_ALLOWED = re.compile(r"https?:|www\.|@|\[[^\]]*\]|[<>{}]")


def _count(user_id: uuid.UUID, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    with _lock:
        times = _asked.setdefault(user_id, deque())
        while times and times[0] <= now - 3600:
            times.popleft()
        if len(times) >= PER_HOUR:
            raise TooManyRequestsError(
                "Too many suggestions; try again later", retry_after=int(times[0] + 3600 - now) + 1
            )
        times.append(now)


def reset() -> None:
    """Forgets every count (tests)."""
    with _lock:
        _asked.clear()


def _plain(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def parse(completion: str, question: str, language: str) -> list[str]:
    """At most three clean questions: one per line, ending with "?", in the
    language asked, never the question itself again."""
    asked = _plain(question)
    seen: set[str] = set()
    found: list[str] = []
    for line in completion.splitlines():
        line = TRAILING_QUOTES.sub("", LEADING.sub("", line).strip()).strip()
        line = " ".join(line.split())
        if not (MIN_CHARS <= len(line) <= MAX_CHARS) or not line.endswith("?"):
            continue
        if NOT_ALLOWED.search(line):
            continue
        key = _plain(line)
        if not key or key == asked or key in seen:
            continue
        if question_language(line, fallback=language) != language:
            continue
        seen.add(key)
        found.append(line)
        if len(found) == MAX_SUGGESTIONS:
            break
    return found


def suggest(*, user_id: uuid.UUID, question: str, answer: str, language: str) -> list[str]:
    """Up to three questions to ask next; an empty list when the model
    wrote nothing usable."""
    language = language if language in LANGUAGES else question_language(question)
    _count(user_id)
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    system = prompt.system.replace("{{language}}", LANGUAGE_NAMES[language])
    user = prompt.render(question=" ".join(question.split()), answer=" ".join(answer.split()))
    try:
        completion = get_chat_model().complete(system, user, max_tokens=MAX_TOKENS)
    except LLMUnavailableError as error:
        raise UnavailableError(str(error)) from None
    return parse(completion.text, question, language)
