"""How many questions one person may ask (Phase 10b).

Every answer costs a call to the model, and with a hosted model it costs
money: one person (or a script using their session) must not be able to
use up the demo for everyone. Limits per person: QUESTIONS_PER_HOUR and
QUESTIONS_PER_DAY (0 turns a limit off).

The count is kept in the memory of the API process: the demo runs one
API process on one server, and a restart only gives everyone a fresh
count. Several API processes would need the count in the database.
"""

import threading
import time
import uuid
from collections import deque

from app.core.config import settings
from app.core.errors import TooManyRequestsError

HOUR = 3600
DAY = 24 * HOUR

_lock = threading.Lock()
_asked: dict[uuid.UUID, deque[float]] = {}


def check_and_count(user_id: uuid.UUID, *, now: float | None = None) -> None:
    """Counts one question for this person, or refuses it with the number
    of seconds until the next one is allowed."""
    now = time.monotonic() if now is None else now
    with _lock:
        times = _asked.setdefault(user_id, deque())
        while times and times[0] <= now - DAY:
            times.popleft()
        last_hour = [t for t in times if t > now - HOUR]
        for limit, window, recent in (
            (settings.QUESTIONS_PER_HOUR, HOUR, last_hour),
            (settings.QUESTIONS_PER_DAY, DAY, list(times)),
        ):
            if limit and len(recent) >= limit:
                wait = int(recent[len(recent) - limit] + window - now) + 1
                raise TooManyRequestsError("Too many questions; try again later", retry_after=wait)
        times.append(now)


def reset() -> None:
    """Forgets every count (tests)."""
    with _lock:
        _asked.clear()
