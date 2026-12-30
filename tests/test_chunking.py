from uuid import uuid4

import pytest

from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    UntrustedDocumentMetadata,
)
from enterprise_document_assistant.services.chunking import DocumentChunker


def _document(text: str) -> ExtractedDocument:
    return ExtractedDocument(
        document_id=uuid4(),
        filename="policy.md",
        media_type="text/markdown",
        sha256="a" * 64,
        text=text,
        metadata=DocumentMetadata(
            untrusted=UntrustedDocumentMetadata(
                values={"tenant_id": "untrusted-client-value"}
            )
        ),
    )


def test_chunker_applies_overlap_and_preserves_provenance() -> None:
    text = " ".join(f"term-{index:03}" for index in range(60))
    document = _document(text)
    chunker = DocumentChunker(chunk_size_chars=100, overlap_chars=20)

    chunks = chunker.chunk_document(document)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 100 for chunk in chunks)
    assert {word for chunk in chunks for word in chunk.text.split()} == set(text.split())
    assert all(chunk.document_id == document.document_id for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(
        chunk.metadata.untrusted.values["tenant_id"] == "untrusted-client-value"
        and chunk.metadata.trusted is None
        for chunk in chunks
    )


def test_chunk_ids_are_stable_for_the_same_document() -> None:
    document = _document("One paragraph. Another paragraph.")
    chunker = DocumentChunker(chunk_size_chars=20, overlap_chars=2)

    first = chunker.chunk_document(document)
    second = chunker.chunk_document(document)

    assert [chunk.chunk_id for chunk in first] == [chunk.chunk_id for chunk in second]


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [(0, 0), (100, -1), (100, 100)],
)
def test_chunker_rejects_invalid_size_settings(chunk_size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        DocumentChunker(chunk_size_chars=chunk_size, overlap_chars=overlap)
