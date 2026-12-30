from collections.abc import Sequence
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from pydantic import BaseModel
from qdrant_client import QdrantClient

from enterprise_document_assistant.models.answer import (
    EvidenceExcerpt,
    GroundedClaim,
    LLMAnswerDraft,
)
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.rag.answering import GroundedAnswerService
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.services.chunking import DocumentChunker

EVAL_DATASET_PATH = Path(__file__).parent / "data" / "rag_eval_cases.json"
EVAL_METADATA = TrustedDocumentMetadata(
    tenant_id="rag-eval-tenant",
    subject_id="rag-eval-user",
)


class EvalDocument(BaseModel):
    document_id: str
    filename: str
    text: str


class EvalCase(BaseModel):
    case_id: str
    question: str
    relevant_document_ids: set[str]
    support_phrase: str | None
    expected_claim: str | None
    expected_abstention: bool


class EvalDataset(BaseModel):
    documents: list[EvalDocument]
    cases: list[EvalCase]


class EvalEmbeddings:
    model_name = "rag-eval-deterministic"
    dimensions = 3

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        text = text.casefold()
        if "meal" in text or "allowance" in text:
            return [1.0, 0.0, 0.0]
        if "password" in text or "rotate" in text or "credential" in text:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]


class EvalLLM:
    def __init__(self, cases: Sequence[EvalCase]) -> None:
        self._cases = {case.question: case for case in cases}

    async def generate(
        self,
        *,
        question: str,
        evidence: Sequence[EvidenceExcerpt],
    ) -> LLMAnswerDraft:
        case = self._cases[question]
        if case.support_phrase is None or case.expected_claim is None:
            return LLMAnswerDraft(insufficient_evidence=True, claims=[])

        matching_evidence = next(
            (
                item
                for item in evidence
                if case.support_phrase.casefold() in item.text.casefold()
            ),
            None,
        )
        if matching_evidence is None:
            return LLMAnswerDraft(insufficient_evidence=True, claims=[])

        return LLMAnswerDraft(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text=case.expected_claim,
                    source_ids=[matching_evidence.source_id],
                )
            ],
        )

    async def close(self) -> None:
        return None


@pytest.fixture
def eval_pipeline():
    dataset = EvalDataset.model_validate_json(
        EVAL_DATASET_PATH.read_text(encoding="utf-8")
    )
    client = QdrantClient(":memory:")
    embeddings = EvalEmbeddings()
    vector_store = QdrantVectorStore(
        client,
        collection_name="rag_eval_chunks",
        vector_dimensions=embeddings.dimensions,
        embedding_model_name=embeddings.model_name,
        create_payload_indexes=False,
    )
    indexer = DocumentIndexer(
        chunker=DocumentChunker(chunk_size_chars=500, overlap_chars=40),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    document_ids: dict[str, UUID] = {}
    for item in dataset.documents:
        document_id = uuid5(NAMESPACE_URL, item.document_id)
        document_ids[item.document_id] = document_id
        indexer.index(
            ExtractedDocument(
                document_id=document_id,
                filename=item.filename,
                media_type="text/plain",
                sha256="d" * 64,
                text=item.text,
                metadata=DocumentMetadata(trusted=EVAL_METADATA),
            )
        )

    retriever = SemanticRetriever(
        embeddings=embeddings,
        vector_store=vector_store,
        default_limit=5,
    )
    answerer = GroundedAnswerService(
        retriever=retriever,
        llm=EvalLLM(dataset.cases),
    )
    try:
        yield dataset, retriever, answerer, document_ids
    finally:
        client.close()


@pytest.mark.anyio
async def test_small_rag_evaluation_meets_quality_thresholds(eval_pipeline) -> None:
    dataset, retriever, answerer, document_ids = eval_pipeline
    retrieval_hits = 0
    answerable_cases = 0
    correct_citations = 0
    total_citations = 0
    grounded_claims = 0
    total_claims = 0
    correct_abstentions = 0
    abstention_cases = 0

    for case in dataset.cases:
        retrieved = retriever.retrieve(
            case.question,
            limit=2,
            trusted_filter=EVAL_METADATA,
        )
        retrieved_by_document = {
            item.document_id: item
            for item in retrieved
        }
        if case.relevant_document_ids:
            answerable_cases += 1
            if any(
                document_ids[item] in retrieved_by_document
                for item in case.relevant_document_ids
            ):
                retrieval_hits += 1

        answer = await answerer.answer(
            case.question,
            trusted_filter=EVAL_METADATA,
        )
        assert answer.insufficient_evidence is case.expected_abstention

        if case.expected_abstention:
            abstention_cases += 1
            correct_abstentions += int(
                answer.insufficient_evidence and not answer.citations
            )
            continue

        total_citations += len(answer.citations)
        total_claims += 1
        assert case.expected_claim is not None
        assert case.support_phrase is not None
        claim_text = answer.answer.rsplit(" [", maxsplit=1)[0]
        claim_is_grounded = claim_text == case.expected_claim

        for citation in answer.citations:
            chunk = retrieved_by_document.get(citation.document_id)
            citation_is_relevant = (
                citation.document_id
                in {document_ids[item] for item in case.relevant_document_ids}
            )
            correct_citations += int(citation_is_relevant)
            claim_is_grounded = claim_is_grounded and (
                chunk is not None
                and case.support_phrase.casefold() in chunk.text.casefold()
            )
        grounded_claims += int(claim_is_grounded)

    metrics = {
        "retrieval_recall_at_2": retrieval_hits / answerable_cases,
        "citation_accuracy": correct_citations / total_citations,
        "grounded_claim_rate": grounded_claims / total_claims,
        "abstention_accuracy": correct_abstentions / abstention_cases,
    }
    assert metrics == {
        "retrieval_recall_at_2": 1.0,
        "citation_accuracy": 1.0,
        "grounded_claim_rate": 1.0,
        "abstention_accuracy": 1.0,
    }
