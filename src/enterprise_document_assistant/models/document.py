from uuid import UUID, uuid4

from pydantic import BaseModel, Field, JsonValue


class UntrustedDocumentMetadata(BaseModel):
    values: dict[str, JsonValue] = Field(default_factory=dict)


class TrustedDocumentMetadata(BaseModel):
    tenant_id: str | None = None
    subject_id: str | None = None
    groups: tuple[str, ...] = ()


class DocumentMetadata(BaseModel):
    untrusted: UntrustedDocumentMetadata = Field(
        default_factory=UntrustedDocumentMetadata
    )
    trusted: TrustedDocumentMetadata | None = None


class ExtractedDocument(BaseModel):
    document_id: UUID = Field(default_factory=uuid4)
    filename: str
    media_type: str
    sha256: str
    text: str
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
