from io import BytesIO

import pytest
from docx import Document

from enterprise_document_assistant.models.document import (
    TrustedDocumentMetadata,
    UntrustedDocumentMetadata,
)
from enterprise_document_assistant.services.document_ingestion import (
    DocumentIngestionError,
    ingest_document,
)


def _make_pdf(text: str) -> bytes:
    content_stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        (
            b"<< /Length "
            + str(len(content_stream)).encode("ascii")
            + b" >>\nstream\n"
            + content_stream
            + b"\nendstream"
        ),
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)


def _make_docx() -> bytes:
    document = Document()
    document.add_paragraph("DOCX content")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("filename", "content", "expected_text", "expected_media_type"),
    [
        ("report.pdf", _make_pdf("PDF content"), "PDF content", "application/pdf"),
        (
            "report.docx",
            _make_docx(),
            "DOCX content",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("notes.txt", b"\xef\xbb\xbfText\r\n\r\n\r\ncontent  \r\n", "Text\n\ncontent", "text/plain"),
        ("guide.md", b"# Heading\r\n\r\nBody", "# Heading\n\nBody", "text/markdown"),
    ],
    ids=["pdf", "docx", "txt", "markdown"],
)
def test_ingest_supported_document_formats(
    filename: str,
    content: bytes,
    expected_text: str,
    expected_media_type: str,
) -> None:
    result = ingest_document(filename, content)

    assert result.filename == filename
    assert result.media_type == expected_media_type
    assert result.text == expected_text
    assert len(result.sha256) == 64


def test_client_metadata_remains_separate_from_trusted_metadata() -> None:
    untrusted = UntrustedDocumentMetadata(
        values={"tenant_id": "client-claimed-tenant", "department": "finance"}
    )

    result = ingest_document("report.txt", b"content", untrusted_metadata=untrusted)

    assert result.metadata.untrusted.values["tenant_id"] == "client-claimed-tenant"
    assert result.metadata.trusted is None
    assert TrustedDocumentMetadata(tenant_id="server-assigned").tenant_id == (
        "server-assigned"
    )


@pytest.mark.parametrize(
    ("filename", "content", "limit", "expected_code"),
    [
        ("report.exe", b"content", 100, "unsupported_document_type"),
        ("report.pdf", b"not a pdf", 100, "invalid_document"),
        ("report.txt", b"\xff", 100, "invalid_document_encoding"),
        ("report.txt", b"too large", 2, "document_too_large"),
        ("report.txt", b" \r\n ", 100, "no_extractable_text"),
    ],
)
def test_ingest_rejects_invalid_documents(
    filename: str,
    content: bytes,
    limit: int,
    expected_code: str,
) -> None:
    with pytest.raises(DocumentIngestionError) as error:
        ingest_document(filename, content, max_upload_size_bytes=limit)

    assert error.value.code == expected_code


def test_ingest_sanitizes_filename_path() -> None:
    result = ingest_document(r"..\private\report.txt", b"content")

    assert result.filename == "report.txt"
