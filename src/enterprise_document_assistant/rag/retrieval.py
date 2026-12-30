from enterprise_document_assistant.models.document import TrustedDocumentMetadata
from enterprise_document_assistant.models.retrieval import RetrievedChunk
from enterprise_document_assistant.rag.vector_store import VectorStore
from enterprise_document_assistant.services.embeddings import EmbeddingProvider


class SemanticRetriever:
    def __init__(
        self,
        *,
        embeddings: EmbeddingProvider,
        vector_store: VectorStore,
        default_limit: int = 5,
        max_limit: int = 100,
    ) -> None:
        if default_limit < 1:
            raise ValueError("default_limit must be positive.")
        if max_limit < default_limit:
            raise ValueError("max_limit must be at least default_limit.")
        self._embeddings = embeddings
        self._vector_store = vector_store
        self._default_limit = default_limit
        self._max_limit = max_limit

    def retrieve(
        self,
        query: str,
        *,
        limit: int | None = None,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> list[RetrievedChunk]:
        if not query.strip():
            raise ValueError("query must not be empty.")
        result_limit = self._default_limit if limit is None else limit
        if not 1 <= result_limit <= self._max_limit:
            raise ValueError(f"limit must be between 1 and {self._max_limit}.")

        query_vector = self._embeddings.embed_query(query)
        return self._vector_store.search(
            query_vector,
            limit=result_limit,
            trusted_filter=trusted_filter,
        )
