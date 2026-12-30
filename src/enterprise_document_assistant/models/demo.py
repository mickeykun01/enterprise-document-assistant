from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from enterprise_document_assistant.models.answer import GroundedAnswer


class DemoSessionLimits(BaseModel):
    max_uploads_per_session: int
    max_file_size_bytes: int
    max_pages_per_file: int
    max_pages_per_session: int
    max_questions_per_session: int


class DemoSessionUsage(BaseModel):
    uploads: int
    uploaded_pages: int
    questions: int


class DemoSessionRemaining(BaseModel):
    uploads: int
    pages: int
    questions: int


class DemoSessionSnapshot(BaseModel):
    limits: DemoSessionLimits
    usage: DemoSessionUsage
    remaining: DemoSessionRemaining


class DemoSessionCreatedResponse(DemoSessionSnapshot):
    expires_at: datetime
    expires_in_seconds: int


class DemoDocumentSummary(BaseModel):
    document_id: UUID
    filename: str
    page_count: int | None
    chunk_count: int
    uploaded_at: datetime | None
    source: Literal["sample", "upload"]


class DemoDocumentUploadResponse(DemoSessionSnapshot):
    document_id: UUID
    filename: str
    page_count: int
    chunk_count: int


class DemoDocumentListResponse(DemoSessionSnapshot):
    documents: list[DemoDocumentSummary]


class DemoQuestionResponse(GroundedAnswer):
    limits: DemoSessionLimits
    usage: DemoSessionUsage
    remaining: DemoSessionRemaining
