from collections.abc import Sequence
from uuid import uuid4

import pytest

from enterprise_document_assistant.models.answer import (
    EvidenceExcerpt,
    GroundedClaim,
    GroundedAnswer,
    LLMAnswerDraft,
)
from enterprise_document_assistant.models.document import TrustedDocumentMetadata
from enterprise_document_assistant.models.retrieval import RetrievedChunk
from enterprise_document_assistant.rag.answering import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    GroundedAnswerService,
)
from enterprise_document_assistant.services.llm import (
    LLMResponseError,
    LLMTimeoutError,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeRetriever:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self.chunks = chunks
        self.calls = 0
        self.last_query: str | None = None
        self.last_filter: TrustedDocumentMetadata | None = None

    def retrieve(
        self,
        query: str,
        *,
        limit: int | None = None,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> list[RetrievedChunk]:
        self.calls += 1
        self.last_query = query
        self.last_filter = trusted_filter
        return self.chunks[:limit] if limit is not None else self.chunks


class FakeLLM:
    def __init__(
        self,
        draft: LLMAnswerDraft | None = None,
        error: Exception | None = None,
    ) -> None:
        self.draft = draft
        self.error = error
        self.evidence: Sequence[EvidenceExcerpt] = []
        self.calls = 0
        self.last_question: str | None = None

    async def generate(
        self,
        *,
        question: str,
        evidence: Sequence[EvidenceExcerpt],
    ) -> LLMAnswerDraft:
        self.calls += 1
        self.last_question = question
        self.evidence = evidence
        if self.error is not None:
            raise self.error
        if self.draft is None:
            raise AssertionError("A test draft is required.")
        return self.draft

    async def close(self) -> None:
        return None


def _chunk(
    *,
    text: str = "The policy requires multi-factor authentication.",
    filename: str = "security-policy.pdf",
    chunk_index: int = 2,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=chunk_index,
        text=text,
        filename=filename,
        media_type="application/pdf",
        document_sha256="c" * 64,
        score=0.91,
        metadata={},
    )


@pytest.mark.anyio
async def test_answer_maps_claim_citations_to_retrieved_sources() -> None:
    chunk = _chunk()
    llm = FakeLLM(
        LLMAnswerDraft(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text="Multi-factor authentication is required.",
                    source_ids=["S1"],
                )
            ],
        )
    )
    answerer = GroundedAnswerService(
        retriever=FakeRetriever([chunk]),
        llm=llm,
    )

    answer = await answerer.answer("What does the policy require?")

    assert answer.answer == "Multi-factor authentication is required. [S1]"
    assert answer.insufficient_evidence is False
    assert answer.citations[0].source_id == "S1"
    assert answer.citations[0].filename == "security-policy.pdf"
    assert answer.citations[0].document_id == chunk.document_id
    assert answer.citations[0].chunk_number == 3
    assert llm.evidence[0].source_id == "S1"
    assert llm.last_question == "What does the policy require?"


@pytest.mark.anyio
async def test_empty_retrieval_abstains_without_calling_llm() -> None:
    retriever = FakeRetriever([])
    llm = FakeLLM()
    answerer = GroundedAnswerService(retriever=retriever, llm=llm)

    answer = await answerer.answer("Who owns this process?")

    assert answer == GroundedAnswer(
        answer=INSUFFICIENT_EVIDENCE_ANSWER,
        insufficient_evidence=True,
        citations=[],
    )
    assert retriever.calls == 1
    assert llm.calls == 0


@pytest.mark.anyio
async def test_retriever_abstention_is_returned_without_citations() -> None:
    llm = FakeLLM(LLMAnswerDraft(insufficient_evidence=True, claims=[]))
    answerer = GroundedAnswerService(retriever=FakeRetriever([_chunk()]), llm=llm)

    answer = await answerer.answer("What is not in this policy?")

    assert answer.insufficient_evidence is True
    assert answer.citations == []


@pytest.mark.anyio
async def test_unknown_source_citation_fails_closed() -> None:
    llm = FakeLLM(
        LLMAnswerDraft(
            insufficient_evidence=False,
            claims=[GroundedClaim(text="Unsupported.", source_ids=["S2"])],
        )
    )
    answerer = GroundedAnswerService(retriever=FakeRetriever([_chunk()]), llm=llm)

    with pytest.raises(LLMResponseError, match="unknown evidence source"):
        await answerer.answer("Question")


@pytest.mark.anyio
async def test_claim_without_citations_fails_closed() -> None:
    llm = FakeLLM(
        LLMAnswerDraft(
            insufficient_evidence=False,
            claims=[GroundedClaim(text="Unsupported.", source_ids=[])],
        )
    )
    answerer = GroundedAnswerService(retriever=FakeRetriever([_chunk()]), llm=llm)

    with pytest.raises(LLMResponseError, match="must cite evidence"):
        await answerer.answer("Question")


@pytest.mark.anyio
async def test_llm_timeout_is_not_silently_converted_to_an_answer() -> None:
    llm = FakeLLM(error=LLMTimeoutError("provider timed out"))
    answerer = GroundedAnswerService(retriever=FakeRetriever([_chunk()]), llm=llm)

    with pytest.raises(LLMTimeoutError):
        await answerer.answer("Question")
