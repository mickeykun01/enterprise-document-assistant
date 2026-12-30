from collections.abc import Sequence
from typing import Protocol

from enterprise_document_assistant.models.chunk import DocumentChunk
from enterprise_document_assistant.models.document import TrustedDocumentMetadata
from enterprise_document_assistant.models.retrieval import RetrievedChunk


class VectorStore(Protocol):
    def upsert(
        self,
        chunks: Sequence[DocumentChunk],
        vectors: Sequence[Sequence[float]],
    ) -> None: ...

    def search(
        self,
        vector: Sequence[float],
        *,
        limit: int,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> list[RetrievedChunk]: ...
