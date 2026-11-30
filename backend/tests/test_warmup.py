"""The search models load as the API starts, not on the first question."""

from app.core.config import settings
from app.services import warmup
from app.services.embeddings import EmbeddingUnavailableError


class Embedder:
    def __init__(self):
        self.queries = []

    def embed_query(self, text):
        self.queries.append(text)
        return [0.0]


class Reranker:
    def __init__(self):
        self.calls = []

    def score(self, query, passages):
        self.calls.append((query, passages))
        return [0.0]


def test_runs_each_real_model_once_on_a_fixed_text(monkeypatch):
    embedder, reranker = Embedder(), Reranker()
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "fastembed")
    monkeypatch.setattr(settings, "RERANK_PROVIDER", "fastembed")
    monkeypatch.setattr(warmup, "get_embedder", lambda: embedder)
    monkeypatch.setattr(warmup, "get_reranker", lambda: reranker)
    spent = warmup.warm_up()
    assert set(spent) == {"embeddings", "reranker"}
    assert embedder.queries == [warmup.SAMPLE_QUERY]
    assert reranker.calls == [(warmup.SAMPLE_QUERY, [warmup.SAMPLE_PASSAGE])]


def test_a_missing_model_is_reported_not_raised(monkeypatch):
    def missing():
        raise EmbeddingUnavailableError("not downloaded")

    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "fastembed")
    monkeypatch.setattr(settings, "RERANK_PROVIDER", "overlap")
    monkeypatch.setattr(warmup, "get_embedder", missing)
    assert warmup.warm_up() == {"embeddings": "unavailable: not downloaded"}


def test_nothing_starts_unless_asked_or_without_a_real_model(monkeypatch):
    monkeypatch.delenv("EKA_WARM_UP", raising=False)
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "fastembed")
    assert warmup.start_warm_up() is None
    monkeypatch.setenv("EKA_WARM_UP", "1")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "hashing")
    monkeypatch.setattr(settings, "RERANK_PROVIDER", "overlap")
    assert warmup.start_warm_up() is None
