from collections.abc import Sequence
from types import SimpleNamespace

import httpx
import pytest
from qdrant_client import QdrantClient

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.answer import (
    EvidenceExcerpt,
    GroundedClaim,
    LLMAnswerDraft,
)
from enterprise_document_assistant.models.auth import AuthenticatedPrincipal
from enterprise_document_assistant.rag.answering import GroundedAnswerService
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.rag.runtime import RAGServices
from enterprise_document_assistant.services.chunking import DocumentChunker


class StubTokenVerifier:
    def verify(self, token: str) -> AuthenticatedPrincipal:
        if token != "e2e-test-token":
            raise AssertionError("Unexpected test token.")
        return AuthenticatedPrincipal(tenant_id="tenant-e2e", subject_id="user-e2e")


class DeterministicEmbeddings:
    model_name = "e2e-test-embeddings"
    dimensions = 2

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        if "meal" in text.lower() or "allowance" in text.lower():
            return [1.0, 0.0]
        return [0.0, 1.0]


class DeterministicLLM:
    async def generate(
        self,
        *,
        question: str,
        evidence: Sequence[EvidenceExcerpt],
    ) -> LLMAnswerDraft:
        if "meal allowance" not in question.lower():
            return LLMAnswerDraft(insufficient_evidence=True, claims=[])
        for excerpt in evidence:
            if "daily meal allowance is $50" in excerpt.text.lower():
                return LLMAnswerDraft(
                    insufficient_evidence=False,
                    claims=[
                        GroundedClaim(
                            text="The daily meal allowance is $50.",
                            source_ids=[excerpt.source_id],
                        )
                    ],
                )
        return LLMAnswerDraft(insufficient_evidence=True, claims=[])

    async def close(self) -> None:
        return None


@pytest.mark.anyio
async def test_authenticated_upload_index_and_question_flow() -> None:
    qdrant_client = QdrantClient(":memory:")
    embeddings = DeterministicEmbeddings()
    vector_store = QdrantVectorStore(
        qdrant_client,
        collection_name="e2e_document_chunks",
        vector_dimensions=embeddings.dimensions,
        embedding_model_name=embeddings.model_name,
        create_payload_indexes=False,
    )
    indexer = DocumentIndexer(
        chunker=DocumentChunker(chunk_size_chars=400, overlap_chars=40),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    retriever = SemanticRetriever(
        embeddings=embeddings,
        vector_store=vector_store,
        default_limit=5,
    )
    rag_services = RAGServices(
        indexer=indexer,
        retriever=retriever,
        qdrant_client=qdrant_client,
    )
    answerer = GroundedAnswerService(retriever=retriever, llm=DeterministicLLM())
    assistant_services = SimpleNamespace(rag=rag_services, answerer=answerer)

    class TestRuntime:
        async def get_rag_services(self) -> RAGServices:
            return rag_services

        async def get_assistant_services(self) -> SimpleNamespace:
            return assistant_services

    app = create_app(Settings(_env_file=None, max_upload_size_bytes=4096))
    app.state.token_verifier = StubTokenVerifier()
    app.state.api_service_runtime = TestRuntime()
    transport = httpx.ASGITransport(app=app)
    auth_headers = {"Authorization": "Bearer e2e-test-token"}

    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            upload_response = await client.post(
                "/documents",
                headers=auth_headers,
                files={
                    "file": (
                        "expense-policy.txt",
                        b"Expense policy: the daily meal allowance is $50.",
                        "text/plain",
                    )
                },
                data={"client_metadata": '{"tenant_id":"untrusted-tenant"}'},
            )
            assert upload_response.status_code == 201
            uploaded = upload_response.json()
            assert uploaded["chunk_count"] == 1

            question_response = await client.post(
                "/questions",
                headers=auth_headers,
                json={"question": "How much is the daily meal allowance?"},
            )
    finally:
        qdrant_client.close()

    assert question_response.status_code == 200
    answer = question_response.json()
    assert answer["answer"] == "The daily meal allowance is $50. [S1]"
    assert answer["insufficient_evidence"] is False
    assert answer["citations"] == [
        {
            "source_id": "S1",
            "filename": "expense-policy.txt",
            "document_id": uploaded["document_id"],
            "chunk_number": 1,
        }
    ]
