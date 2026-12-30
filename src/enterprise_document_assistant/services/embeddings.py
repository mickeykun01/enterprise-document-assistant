from collections.abc import Iterable, Sequence
from math import isfinite
from threading import Lock
from typing import Protocol


class EmbeddingError(ValueError):
    pass


class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class _FastEmbedModel(Protocol):
    def passage_embed(self, documents: list[str]) -> Iterable[Iterable[float]]: ...

    def query_embed(self, query: str) -> Iterable[Iterable[float]]: ...


class FastEmbedProvider:
    def __init__(
        self,
        *,
        model_name: str,
        dimensions: int,
        model: _FastEmbedModel | None = None,
    ) -> None:
        if not model_name.strip():
            raise ValueError("model_name must not be empty.")
        if dimensions < 1:
            raise ValueError("dimensions must be positive.")
        self._model_name = model_name
        self._dimensions = dimensions
        self._model = model
        self._model_lock = Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._validate_vectors(
            self._get_model().passage_embed(list(texts)), expected_count=len(texts)
        )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("Query text must not be empty.")
        vectors = self._validate_vectors(
            self._get_model().query_embed(text), expected_count=1
        )
        return vectors[0]

    def _get_model(self) -> _FastEmbedModel:
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def _validate_vectors(
        self, vectors: Iterable[Iterable[float]], *, expected_count: int
    ) -> list[list[float]]:
        validated: list[list[float]] = []
        for vector in vectors:
            values = [float(value) for value in vector]
            if len(values) != self.dimensions:
                raise EmbeddingError(
                    f"Embedding dimension mismatch: expected {self.dimensions}, "
                    f"received {len(values)}."
                )
            if not all(isfinite(value) for value in values):
                raise EmbeddingError("Embedding vectors must contain finite values.")
            validated.append(values)

        if len(validated) != expected_count:
            raise EmbeddingError(
                f"Expected {expected_count} embeddings, received {len(validated)}."
            )
        return validated
