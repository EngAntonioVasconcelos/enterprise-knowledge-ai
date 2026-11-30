"""Is the language model answering? One tiny call, for the daily check (C2).

Asks the configured model for a two-letter answer and prints OK with the
time, or FAILED with the reason (status 401: key refused; 429: rate or
spending limit). Exit code 0 or 1, so model-check.sh calls the monitor's
heartbeat only when it works. Sends no company data; costs one call.

    python -m scripts.check_model
"""

import sys
import time

from app.services.llm import LLMUnavailableError, get_chat_model


def main() -> int:
    started = time.perf_counter()
    try:
        model = get_chat_model()
        completion = model.complete("Answer with OK and nothing else.", "Check.", max_tokens=5)
    except LLMUnavailableError as error:
        print(f"FAILED: {error}")
        return 1
    if not completion.text.strip():
        print(f"FAILED: {model.model} sent an empty answer")
        return 1
    print(f"OK model={model.model} ms={round(1000 * (time.perf_counter() - started))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
