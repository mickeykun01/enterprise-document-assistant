from collections.abc import Iterable

import pytest

from enterprise_document_assistant.services.embeddings import (
    EmbeddingError,
    FastEmbedProvider,
)


class FakeFastEmbedModel:
    def __init__(self) -> None:
        self.passage_inputs: list[str] | None = None
        self.query_input: str | None = None

    def passage_embed(self, documents: list[str]) -> Iterable[list[float]]:
        self.passage_inputs = documents
        return iter([[1.0, 0.0] for _ in documents])

    def query_embed(self, query: str) -> Iterable[list[float]]:
        self.query_input = query
        return iter([[0.0, 1.0]])


def test_fastembed_provider_uses_passage_and_query_embedding_methods() -> None:
    model = FakeFastEmbedModel()
    provider = FastEmbedProvider(
        model_name="test-model",
        dimensions=2,
        model=model,
    )

    document_vectors = provider.embed_documents(["first", "second"])
    query_vector = provider.embed_query("question")

    assert model.passage_inputs == ["first", "second"]
    assert model.query_input == "question"
    assert document_vectors == [[1.0, 0.0], [1.0, 0.0]]
    assert query_vector == [0.0, 1.0]


def test_fastembed_provider_rejects_mismatched_dimensions() -> None:
    class WrongDimensionModel(FakeFastEmbedModel):
        def passage_embed(self, documents: list[str]) -> Iterable[list[float]]:
            return iter([[1.0] for _ in documents])

    provider = FastEmbedProvider(
        model_name="test-model",
        dimensions=2,
        model=WrongDimensionModel(),
    )

    with pytest.raises(EmbeddingError, match="dimension mismatch"):
        provider.embed_documents(["first"])


def test_fastembed_provider_rejects_non_finite_values() -> None:
    class NonFiniteModel(FakeFastEmbedModel):
        def query_embed(self, query: str) -> Iterable[list[float]]:
            self.query_input = query
            return iter([[float("nan"), 0.0]])

    provider = FastEmbedProvider(
        model_name="test-model",
        dimensions=2,
        model=NonFiniteModel(),
    )

    with pytest.raises(EmbeddingError, match="finite values"):
        provider.embed_query("question")
