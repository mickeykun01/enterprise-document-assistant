from collections.abc import Sequence
from uuid import UUID

from qdrant_client import QdrantClient, models

from enterprise_document_assistant.models.chunk import DocumentChunk
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.models.retrieval import RetrievedChunk
from enterprise_document_assistant.rag.vector_store import VectorStore


class QdrantVectorStore(VectorStore):
    def __init__(
        self,
        client: QdrantClient,
        *,
        collection_name: str,
        vector_dimensions: int,
        embedding_model_name: str,
        create_payload_indexes: bool = True,
    ) -> None:
        if not collection_name.strip():
            raise ValueError("collection_name must not be empty.")
        if vector_dimensions < 1:
            raise ValueError("vector_dimensions must be positive.")
        self._client = client
        self.collection_name = collection_name
        self.vector_dimensions = vector_dimensions
        self.embedding_model_name = embedding_model_name
        self.create_payload_indexes = create_payload_indexes
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        if not self._client.collection_exists(self.collection_name):
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_dimensions,
                    distance=models.Distance.COSINE,
                ),
            )
        if not self.create_payload_indexes:
            return

        for field_name in (
            "metadata.trusted.tenant_id",
            "metadata.trusted.subject_id",
            "metadata.trusted.groups",
        ):
            self._client.create_payload_index(
                collection_name=self.collection_name,
                field_name=field_name,
                field_schema=models.PayloadSchemaType.KEYWORD,
                wait=True,
            )

    def upsert(
        self,
        chunks: Sequence[DocumentChunk],
        vectors: Sequence[Sequence[float]],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Each document chunk must have exactly one embedding.")
        if not chunks:
            return

        points: list[models.PointStruct] = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            if len(vector) != self.vector_dimensions:
                raise ValueError(
                    f"Expected vectors with {self.vector_dimensions} dimensions."
                )
            points.append(
                models.PointStruct(
                    id=str(chunk.chunk_id),
                    vector=list(vector),
                    payload={
                        "document_id": str(chunk.document_id),
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                        "filename": chunk.filename,
                        "media_type": chunk.media_type,
                        "document_sha256": chunk.document_sha256,
                        "chunking_version": chunk.chunking_version,
                        "embedding_model": self.embedding_model_name,
                        "metadata": chunk.metadata.model_dump(mode="json"),
                    },
                )
            )

        self._client.upsert(
            collection_name=self.collection_name,
            points=points,
            wait=True,
        )

    def search(
        self,
        vector: Sequence[float],
        *,
        limit: int,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> list[RetrievedChunk]:
        if len(vector) != self.vector_dimensions:
            raise ValueError(
                f"Expected a query vector with {self.vector_dimensions} dimensions."
            )
        if limit < 1:
            raise ValueError("limit must be positive.")

        query_filter = self._trusted_filter(trusted_filter)
        response = self._client.query_points(
            collection_name=self.collection_name,
            query=list(vector),
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return [self._retrieved_chunk(point) for point in response.points]

    @staticmethod
    def _trusted_filter(
        trusted_filter: TrustedDocumentMetadata | None,
    ) -> models.Filter | None:
        if trusted_filter is None:
            return None

        conditions: list[models.FieldCondition] = []
        if trusted_filter.tenant_id is not None:
            conditions.append(
                models.FieldCondition(
                    key="metadata.trusted.tenant_id",
                    match=models.MatchValue(value=trusted_filter.tenant_id),
                )
            )
        if trusted_filter.subject_id is not None:
            conditions.append(
                models.FieldCondition(
                    key="metadata.trusted.subject_id",
                    match=models.MatchValue(value=trusted_filter.subject_id),
                )
            )
        if trusted_filter.groups:
            conditions.append(
                models.FieldCondition(
                    key="metadata.trusted.groups",
                    match=models.MatchAny(any=list(trusted_filter.groups)),
                )
            )
        return models.Filter(must=conditions) if conditions else None

    @staticmethod
    def _retrieved_chunk(point: models.ScoredPoint) -> RetrievedChunk:
        if point.payload is None:
            raise ValueError(f"Qdrant point {point.id} has no payload.")
        return RetrievedChunk(
            chunk_id=UUID(str(point.id)),
            document_id=UUID(str(point.payload["document_id"])),
            chunk_index=int(point.payload["chunk_index"]),
            text=str(point.payload["text"]),
            filename=str(point.payload["filename"]),
            media_type=str(point.payload["media_type"]),
            document_sha256=str(point.payload["document_sha256"]),
            score=float(point.score),
            metadata=DocumentMetadata.model_validate(point.payload["metadata"]),
        )
