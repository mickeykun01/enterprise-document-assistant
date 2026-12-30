from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IndexedDocumentResponse(BaseModel):
    document_id: UUID
    filename: str
    chunk_count: int


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be empty.")
        return value.strip()
