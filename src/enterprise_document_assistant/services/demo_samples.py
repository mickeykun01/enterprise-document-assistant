from collections.abc import Sequence
from dataclasses import dataclass
from importlib.resources import files
from uuid import NAMESPACE_URL, UUID, uuid5

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.chunk import DocumentChunk
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.rag.runtime import RAGServices
from enterprise_document_assistant.services.chunking import DocumentChunker
from enterprise_document_assistant.services.document_ingestion import ingest_document

DEMO_SAMPLE_TENANT_ID = "public-demo"
DEMO_SAMPLE_GROUP = "demo:sample"
_SAMPLE_ID_NAMESPACE = uuid5(
    NAMESPACE_URL,
    "https://example.invalid/enterprise-document-assistant/public-demo-samples/v1",
)


@dataclass(frozen=True)
class DemoSample:
    slug: str
    filename: str
    resource_name: str


@dataclass(frozen=True)
class DemoSampleMetadata:
    document_id: UUID
    filename: str
    chunk_count: int


DEMO_SAMPLES = (
    DemoSample(
        slug="employee-onboarding",
        filename="employee-onboarding.txt",
        resource_name="employee-onboarding.txt",
    ),
    DemoSample(
        slug="it-security-policy",
        filename="it-security-policy.txt",
        resource_name="it-security-policy.txt",
    ),
    DemoSample(
        slug="leave-and-attendance",
        filename="leave-and-attendance.txt",
        resource_name="leave-and-attendance.txt",
    ),
)


def demo_sample_document_id(slug: str) -> UUID:
    return uuid5(_SAMPLE_ID_NAMESPACE, slug)


def seed_demo_samples(
    settings: Settings,
    rag_services: RAGServices,
) -> tuple[DemoSampleMetadata, ...]:
    chunker = DocumentChunker(
        chunk_size_chars=settings.rag_chunk_size_chars,
        overlap_chars=settings.rag_chunk_overlap_chars,
    )
    sample_metadata: list[DemoSampleMetadata] = []

    for sample in DEMO_SAMPLES:
        content = (
            files("enterprise_document_assistant")
            .joinpath("data", "demo_samples", sample.resource_name)
            .read_bytes()
        )
        extracted = ingest_document(sample.filename, content)
        document = _trusted_sample_document(extracted, sample.slug)
        chunks = chunker.chunk_document(document)

        if not _is_indexed(settings, rag_services, document, chunks):
            rag_services.indexer.index(document)
        sample_metadata.append(
            DemoSampleMetadata(
                document_id=document.document_id,
                filename=document.filename,
                chunk_count=len(chunks),
            )
        )

    return tuple(sample_metadata)


def _trusted_sample_document(
    extracted: ExtractedDocument,
    slug: str,
) -> ExtractedDocument:
    return extracted.model_copy(
        update={
            "document_id": demo_sample_document_id(slug),
            "metadata": DocumentMetadata(
                trusted=TrustedDocumentMetadata(
                    tenant_id=DEMO_SAMPLE_TENANT_ID,
                    groups=(DEMO_SAMPLE_GROUP,),
                )
            ),
        }
    )


def _is_indexed(
    settings: Settings,
    rag_services: RAGServices,
    document: ExtractedDocument,
    chunks: Sequence[DocumentChunk],
) -> bool:
    if not chunks:
        return False

    records = rag_services.qdrant_client.retrieve(
        collection_name=settings.qdrant_collection,
        ids=[str(chunk.chunk_id) for chunk in chunks],
        with_payload=True,
        with_vectors=False,
    )
    if len(records) != len(chunks):
        return False

    for record, chunk in zip(records, chunks, strict=True):
        payload = record.payload
        if payload is None or str(record.id) != str(chunk.chunk_id):
            return False
        metadata = payload.get("metadata")
        trusted = metadata.get("trusted") if isinstance(metadata, dict) else None
        if (
            payload.get("document_id") != str(document.document_id)
            or payload.get("document_sha256") != document.sha256
            or payload.get("chunk_index") != chunk.chunk_index
            or not isinstance(trusted, dict)
            or trusted.get("tenant_id") != DEMO_SAMPLE_TENANT_ID
            or not isinstance(trusted.get("groups"), list)
            or DEMO_SAMPLE_GROUP not in trusted["groups"]
        ):
            return False

    return True
