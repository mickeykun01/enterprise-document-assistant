from uuid import UUID

from pydantic import BaseModel


class EvidenceExcerpt(BaseModel):
    source_id: str
    text: str


class GroundedClaim(BaseModel):
    text: str
    source_ids: list[str]


class LLMAnswerDraft(BaseModel):
    insufficient_evidence: bool
    claims: list[GroundedClaim]


class AnswerCitation(BaseModel):
    source_id: str
    filename: str
    document_id: UUID
    chunk_number: int


class GroundedAnswer(BaseModel):
    answer: str
    insufficient_evidence: bool
    citations: list[AnswerCitation]
