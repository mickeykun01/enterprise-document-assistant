from collections.abc import Generator, Sequence
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    TrustedDocumentMetadata,
    UntrustedDocumentMetadata,
)
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.services.chunking import DocumentChunker


class FakeEmbeddings:
    model_name = "test-2d-vectors"
    dimensions = 2

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        return [1.0, 0.0] if "finance" in text.lower() else [0.0, 1.0]


def _document(
    text: str,
    *,
    tenant_id: str,
    subject_id: str | None = None,
    untrusted_tenant_id: str | None = None,
) -> ExtractedDocument:
    untrusted_values = (
        {"tenant_id": untrusted_tenant_id} if untrusted_tenant_id is not None else {}
    )
    return ExtractedDocument(
        document_id=uuid4(),
        filename=f"{tenant_id}.txt",
        media_type="text/plain",
        sha256="b" * 64,
        text=text,
        metadata=DocumentMetadata(
            untrusted=UntrustedDocumentMetadata(values=untrusted_values),
            trusted=TrustedDocumentMetadata(
                tenant_id=tenant_id,
                subject_id=subject_id,
            ),
        ),
    )


@pytest.fixture
def rag_services() -> Generator[tuple[DocumentIndexer, SemanticRetriever], None, None]:
    client = QdrantClient(":memory:")
    vector_store = QdrantVectorStore(
        client,
        collection_name="test_document_chunks",
        vector_dimensions=2,
        embedding_model_name=FakeEmbeddings.model_name,
        create_payload_indexes=False,
    )
    embeddings = FakeEmbeddings()
    indexer = DocumentIndexer(
        chunker=DocumentChunker(chunk_size_chars=500, overlap_chars=50),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    retriever = SemanticRetriever(
        embeddings=embeddings,
        vector_store=vector_store,
        default_limit=5,
    )
    yield indexer, retriever
    client.close()


def test_indexing_and_retrieval_return_semantically_relevant_chunks(
    rag_services: tuple[DocumentIndexer, SemanticRetriever],
) -> None:
    indexer, retriever = rag_services
    finance_document = _document(
        "Finance policy for expense reimbursement.",
        tenant_id="tenant-a",
    )
    engineering_document = _document(
        "Engineering deployment instructions.",
        tenant_id="tenant-b",
    )

    indexed_chunks = indexer.index(finance_document) + indexer.index(
        engineering_document
    )
    results = retriever.retrieve("finance reimbursement", limit=1)

    assert len(indexed_chunks) == 2
    assert len(results) == 1
    assert results[0].document_id == finance_document.document_id
    assert results[0].filename == "tenant-a.txt"
    assert results[0].text == "Finance policy for expense reimbursement."


def test_retrieval_filters_only_by_trusted_metadata(
    rag_services: tuple[DocumentIndexer, SemanticRetriever],
) -> None:
    indexer, retriever = rag_services
    trusted_match = _document(
        "Finance approved policy.",
        tenant_id="tenant-a",
        untrusted_tenant_id="tenant-b",
    )
    untrusted_only_match = _document(
        "Finance archive.",
        tenant_id="tenant-b",
        untrusted_tenant_id="tenant-a",
    )
    indexer.index(trusted_match)
    indexer.index(untrusted_only_match)

    results = retriever.retrieve(
        "finance",
        trusted_filter=TrustedDocumentMetadata(tenant_id="tenant-a"),
    )

    assert [result.document_id for result in results] == [trusted_match.document_id]


def test_retrieval_enforces_tenant_and_document_owner(
    rag_services: tuple[DocumentIndexer, SemanticRetriever],
) -> None:
    indexer, retriever = rag_services
    owner_document = _document(
        "Finance approved policy.",
        tenant_id="tenant-a",
        subject_id="user-a",
    )
    other_owner_document = _document(
        "Finance archive.",
        tenant_id="tenant-a",
        subject_id="user-b",
    )
    other_tenant_document = _document(
        "Finance report.",
        tenant_id="tenant-b",
        subject_id="user-a",
    )
    for document in (owner_document, other_owner_document, other_tenant_document):
        indexer.index(document)

    results = retriever.retrieve(
        "finance",
        trusted_filter=TrustedDocumentMetadata(
            tenant_id="tenant-a",
            subject_id="user-a",
        ),
    )

    assert [result.document_id for result in results] == [owner_document.document_id]


def test_retriever_rejects_empty_query_and_invalid_limit(
    rag_services: tuple[DocumentIndexer, SemanticRetriever],
) -> None:
    _, retriever = rag_services

    with pytest.raises(ValueError, match="query must not be empty"):
        retriever.retrieve("  ")
    with pytest.raises(ValueError, match="limit must be between"):
        retriever.retrieve("finance", limit=101)
