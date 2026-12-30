import asyncio
from collections.abc import Sequence
from typing import Protocol

from enterprise_document_assistant.models.answer import (
    AnswerCitation,
    EvidenceExcerpt,
    GroundedAnswer,
    LLMAnswerDraft,
)
from enterprise_document_assistant.models.document import TrustedDocumentMetadata
from enterprise_document_assistant.models.retrieval import RetrievedChunk
from enterprise_document_assistant.services.llm import LLMProvider, LLMResponseError

INSUFFICIENT_EVIDENCE_ANSWER = (
    "I don't have enough information in the indexed documents to answer that."
)


class Retriever(Protocol):
    def retrieve(
        self,
        query: str,
        *,
        limit: int | None = None,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> list[RetrievedChunk]: ...


class GroundedAnswerService:
    def __init__(
        self,
        *,
        retriever: Retriever,
        llm: LLMProvider,
        max_context_chars: int = 20_000,
    ) -> None:
        if max_context_chars < 1:
            raise ValueError("max_context_chars must be positive.")
        self._retriever = retriever
        self._llm = llm
        self._max_context_chars = max_context_chars

    async def answer(
        self,
        question: str,
        *,
        trusted_filter: TrustedDocumentMetadata | None = None,
    ) -> GroundedAnswer:
        if not question.strip():
            raise ValueError("question must not be empty.")

        retrieved = await asyncio.to_thread(
            self._retriever.retrieve,
            question,
            trusted_filter=trusted_filter,
        )
        evidence, source_chunks = self._build_evidence(retrieved)
        if not evidence:
            return self._abstain()

        draft = await self._llm.generate(question=question, evidence=evidence)
        return self._build_answer(draft, source_chunks)

    def _build_evidence(
        self, chunks: Sequence[RetrievedChunk]
    ) -> tuple[list[EvidenceExcerpt], dict[str, RetrievedChunk]]:
        evidence: list[EvidenceExcerpt] = []
        source_chunks: dict[str, RetrievedChunk] = {}
        remaining_chars = self._max_context_chars

        for index, chunk in enumerate(chunks, start=1):
            if remaining_chars <= 0:
                break
            text = chunk.text[:remaining_chars].strip()
            if not text:
                continue
            source_id = f"S{index}"
            evidence.append(EvidenceExcerpt(source_id=source_id, text=text))
            source_chunks[source_id] = chunk
            remaining_chars -= len(text)

        return evidence, source_chunks

    def _build_answer(
        self,
        draft: LLMAnswerDraft,
        source_chunks: dict[str, RetrievedChunk],
    ) -> GroundedAnswer:
        if draft.insufficient_evidence:
            if draft.claims:
                raise LLMResponseError(
                    "The LLM marked the answer insufficient but also returned claims."
                )
            return self._abstain()
        if not draft.claims:
            raise LLMResponseError("The LLM returned no cited answer claims.")

        citations_by_source: dict[str, AnswerCitation] = {}
        answer_lines: list[str] = []
        for claim in draft.claims:
            text = claim.text.strip()
            if not text:
                raise LLMResponseError("The LLM returned an empty answer claim.")
            if not claim.source_ids:
                raise LLMResponseError("Every answer claim must cite evidence.")

            claim_citations: list[str] = []
            for source_id in claim.source_ids:
                chunk = source_chunks.get(source_id)
                if chunk is None:
                    raise LLMResponseError(
                        f"The LLM cited an unknown evidence source: {source_id}."
                    )
                citations_by_source.setdefault(
                    source_id,
                    AnswerCitation(
                        source_id=source_id,
                        filename=chunk.filename,
                        document_id=chunk.document_id,
                        chunk_number=chunk.chunk_index + 1,
                    ),
                )
                claim_citations.append(source_id)
            answer_lines.append(f"{text} [{', '.join(claim_citations)}]")

        return GroundedAnswer(
            answer=" ".join(answer_lines),
            insufficient_evidence=False,
            citations=list(citations_by_source.values()),
        )

    @staticmethod
    def _abstain() -> GroundedAnswer:
        return GroundedAnswer(
            answer=INSUFFICIENT_EVIDENCE_ANSWER,
            insufficient_evidence=True,
            citations=[],
        )
