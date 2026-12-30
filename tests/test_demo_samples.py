from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.rag.runtime import RAGServices
from enterprise_document_assistant.services.chunking import DocumentChunker
from enterprise_document_assistant.services.demo_samples import (
    DEMO_SAMPLE_GROUP,
    DEMO_SAMPLE_TENANT_ID,
    DEMO_SAMPLES,
    demo_sample_document_id,
    seed_demo_samples,
)
from enterprise_document_assistant.services.document_ingestion import ingest_document


class DeterministicEmbeddings:
    model_name = "demo-sample-test"
    dimensions = 2

    def __init__(self) -> None:
        self.document_embedding_calls = 0

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.document_embedding_calls += 1
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, float(len(text) % 2)]


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        qdrant_collection="demo_samples_test",
        embedding_dimensions=2,
        rag_chunk_size_chars=400,
        rag_chunk_overlap_chars=40,
        demo_session_db_path=tmp_path / "sessions.sqlite3",
    )


def _rag_services(settings: Settings) -> tuple[RAGServices, DeterministicEmbeddings]:
    client = QdrantClient(":memory:")
    embeddings = DeterministicEmbeddings()
    vector_store = QdrantVectorStore(
        client,
        collection_name=settings.qdrant_collection,
        vector_dimensions=embeddings.dimensions,
        embedding_model_name=embeddings.model_name,
        create_payload_indexes=False,
    )
    indexer = DocumentIndexer(
        chunker=DocumentChunker(
            chunk_size_chars=settings.rag_chunk_size_chars,
            overlap_chars=settings.rag_chunk_overlap_chars,
        ),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    retriever = SemanticRetriever(
        embeddings=embeddings,
        vector_store=vector_store,
        default_limit=10,
    )
    return RAGServices(indexer, retriever, client), embeddings


def test_initial_indexing_uses_stable_ids_and_public_sample_scope(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    rag_services, _ = _rag_services(settings)

    sample_metadata = seed_demo_samples(settings, rag_services)

    assert {sample.document_id for sample in sample_metadata} == {
        demo_sample_document_id(sample.slug) for sample in DEMO_SAMPLES
    }
    points, _ = rag_services.qdrant_client.scroll(
        collection_name=settings.qdrant_collection,
        limit=100,
        with_payload=True,
        with_vectors=False,
    )
    assert points
    for point in points:
        assert point.payload is not None
        assert point.payload["document_id"] in {
            str(demo_sample_document_id(sample.slug)) for sample in DEMO_SAMPLES
        }
        trusted = point.payload["metadata"]["trusted"]
        assert trusted["tenant_id"] == DEMO_SAMPLE_TENANT_ID
        assert trusted["subject_id"] is None
        assert trusted["groups"] == [DEMO_SAMPLE_GROUP]

    rag_services.close()


def test_repeated_startup_skips_existing_sample_embeddings(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    rag_services, embeddings = _rag_services(settings)

    first_samples = seed_demo_samples(settings, rag_services)
    first_call_count = embeddings.document_embedding_calls
    second_samples = seed_demo_samples(settings, rag_services)

    assert len(first_samples) == len(DEMO_SAMPLES)
    assert first_call_count > 0
    assert second_samples == first_samples
    assert embeddings.document_embedding_calls == first_call_count

    rag_services.close()


def test_sample_ids_are_stable_and_session_filter_excludes_other_visitors(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    rag_services, _ = _rag_services(settings)
    seed_demo_samples(settings, rag_services)
    sample_ids_before = {
        sample.slug: demo_sample_document_id(sample.slug) for sample in DEMO_SAMPLES
    }

    private_document = ingest_document(
        "visitor-b.txt",
        b"Visitor B private note: the unique phrase is copper lighthouse.",
    ).model_copy(
        update={
            "metadata": DocumentMetadata(
                trusted=TrustedDocumentMetadata(
                    tenant_id=DEMO_SAMPLE_TENANT_ID,
                    groups=("demo:session:visitor-b",),
                )
            )
        }
    )
    rag_services.indexer.index(private_document)

    sample_scope_results = rag_services.retriever.retrieve(
        "onboarding guide",
        trusted_filter=TrustedDocumentMetadata(
            tenant_id=DEMO_SAMPLE_TENANT_ID,
            groups=(DEMO_SAMPLE_GROUP, "demo:session:visitor-a"),
        ),
    )
    sample_ids_after = {
        sample.slug: demo_sample_document_id(sample.slug) for sample in DEMO_SAMPLES
    }

    assert sample_ids_after == sample_ids_before
    assert sample_scope_results
    assert all(
        result.document_id in set(sample_ids_before.values())
        for result in sample_scope_results
    )
    assert all(result.filename != "visitor-b.txt" for result in sample_scope_results)

    rag_services.close()


@pytest.mark.anyio
async def test_application_lifespan_seeds_samples(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    rag_services, _ = _rag_services(settings)

    class TestRuntime:
        async def get_rag_services(self) -> RAGServices:
            return rag_services

        async def close(self) -> None:
            rag_services.close()

    app = create_app(settings)
    app.state.api_service_runtime = TestRuntime()

    async with app.router.lifespan_context(app):
        points, _ = rag_services.qdrant_client.scroll(
            collection_name=settings.qdrant_collection,
            limit=100,
            with_payload=True,
            with_vectors=False,
        )
        assert points
        registered_samples = app.state.demo_session_store.list_documents(
            uuid4()
        )
        assert len(registered_samples) == len(DEMO_SAMPLES)
        assert all(sample.source == "sample" for sample in registered_samples)
