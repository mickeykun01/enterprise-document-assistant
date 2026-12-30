from uuid import UUID

from pydantic import BaseModel, Field

from enterprise_document_assistant.models.document import DocumentMetadata


class DocumentChunk(BaseModel):
    chunk_id: UUID
    document_id: UUID
    chunk_index: int = Field(ge=0)
    text: str = Field(min_length=1)
    filename: str
    media_type: str
    document_sha256: str
    metadata: DocumentMetadata
    chunking_version: str = "char-v1"
