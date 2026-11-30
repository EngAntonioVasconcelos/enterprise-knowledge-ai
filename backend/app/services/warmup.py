"""Load the search models when the API starts, not on the first question.

Measured in production (30 Nov 2026): the first question after a restart
spent 36.3 s in search, loading the embedding model and the reranker from
disk; the next one, 2.4 s. The API now loads both in a background thread
as it starts, with one embedding and one reranking of a fixed text (no
company data), so the first person to ask no longer waits for it. The API
answers health checks meanwhile; a question asked during the load waits
for the same models, as before.

Only where EKA_WARM_UP=1 (the api service of both Compose files) and only
the real models (provider fastembed): tests, scripts and the worker do not
start it.
"""

import logging
import os
import threading
import time

from app.core.config import settings
from app.services.embeddings import EmbeddingUnavailableError, get_embedder
from app.services.reranking import RerankUnavailableError, get_reranker

logger = logging.getLogger("eka.warmup")

SAMPLE_QUERY = "quantos dias de ferias tenho por ano"
SAMPLE_PASSAGE = "Cada colaborador tem direito a dias de ferias por ano."


def warm_up() -> dict[str, float | str]:
    """Loads and runs each real model once; returns milliseconds per model,
    or why it could not. Never raises: a missing model is reported as the
    search reports it."""
    spent: dict[str, float | str] = {}
    if settings.EMBEDDING_PROVIDER == "fastembed":
        started = time.perf_counter()
        try:
            get_embedder().embed_query(SAMPLE_QUERY)
            spent["embeddings"] = round(1000 * (time.perf_counter() - started), 1)
        except EmbeddingUnavailableError as error:
            spent["embeddings"] = f"unavailable: {error}"
    if settings.RERANK_PROVIDER == "fastembed":
        started = time.perf_counter()
        try:
            get_reranker().score(SAMPLE_QUERY, [SAMPLE_PASSAGE])
            spent["reranker"] = round(1000 * (time.perf_counter() - started), 1)
        except RerankUnavailableError as error:
            spent["reranker"] = f"unavailable: {error}"
    if spent:
        logger.info("warm-up ms=%s", spent)
    return spent


def start_warm_up() -> threading.Thread | None:
    """Starts warm_up in a background thread, if asked and there is a real model."""
    if os.environ.get("EKA_WARM_UP") != "1":
        return None
    if "fastembed" not in (settings.EMBEDDING_PROVIDER, settings.RERANK_PROVIDER):
        return None
    thread = threading.Thread(target=warm_up, name="eka-warm-up", daemon=True)
    thread.start()
    return thread
