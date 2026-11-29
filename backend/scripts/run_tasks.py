"""Runs scheduled tasks as their owners (ADR-009, Phase 2b).

Connects with DATABASE_URL, the runtime login of the API: it acts as a
person only for the tasks app_private.claim_due_task hands out. Run with
--watch as a service; without it, runs what is due once and stops.

    python -m scripts.run_tasks --watch
"""

import argparse
import logging
import time

from sqlalchemy import create_engine

from app.core.config import settings
from app.services.scheduler import run_due


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=float, default=60.0)
    arguments = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
    if arguments.watch:
        # A quiet log then means "nothing was due", never "not running".
        logging.info(
            "scheduler: started, checking every %.0f s (tasks %s)",
            arguments.interval,
            "on" if settings.AGENT_ACTIONS_ENABLED else "off",
        )
    while True:
        if settings.AGENT_ACTIONS_ENABLED:
            ran = run_due(engine)
            if ran:
                logging.info("scheduler: %s tasks ran", ran)
        if not arguments.watch:
            return 0
        time.sleep(arguments.interval)


if __name__ == "__main__":
    raise SystemExit(main())
