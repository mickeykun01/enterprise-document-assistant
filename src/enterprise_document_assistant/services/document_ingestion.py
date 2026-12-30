import re
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    UntrustedDocumentMetadata,
)

DEFAULT_MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024

SUPPORTED_MEDIA_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".markdown": "text/markdown",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
}


@dataclass
class DocumentIngestionError(Exception):
    status_code: int
    code: str
    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    lines = [line.rstrip() for line in text.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", normalized)
    return normalized.strip()


def _document_filename(filename: str) -> str:
    normalized_path = filename.replace("\\", "/")
    safe_filename = PurePosixPath(normalized_path).name
    if not safe_filename or safe_filename in {".", ".."}:
        raise DocumentIngestionError(400, "invalid_filename", "A filename is required.")
    return safe_filename


def _extract_pdf(content: bytes, *, max_pages: int | None = None) -> tuple[str, int]:
    if not content.startswith(b"%PDF-"):
        raise DocumentIngestionError(
            422, "invalid_document", "The uploaded file is not a valid PDF."
        )

    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise DocumentIngestionError(
                422, "encrypted_document", "Encrypted PDF files are not supported."
            )
        page_count = len(reader.pages)
        if max_pages is not None and page_count > max_pages:
            raise DocumentIngestionError(
                413,
                "pdf_page_limit_exceeded",
                f"The PDF exceeds the {max_pages}-page limit.",
            )
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        return text, page_count
    except DocumentIngestionError:
        raise
    except (PdfReadError, FileNotDecryptedError, ValueError, OSError) as error:
        raise DocumentIngestionError(
            422, "invalid_document", "The uploaded PDF could not be parsed."
        ) from error


def _extract_docx(content: bytes) -> str:
    try:
        document = Document(BytesIO(content))
    except (BadZipFile, PackageNotFoundError, ValueError, KeyError) as error:
        raise DocumentIngestionError(
            422, "invalid_document", "The uploaded DOCX file could not be parsed."
        ) from error

    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def ingest_document(
    filename: str,
    content: bytes,
    *,
    max_upload_size_bytes: int = DEFAULT_MAX_UPLOAD_SIZE_BYTES,
    untrusted_metadata: UntrustedDocumentMetadata | None = None,
) -> ExtractedDocument:
    document, _ = _ingest_document(
        filename,
        content,
        max_upload_size_bytes=max_upload_size_bytes,
        untrusted_metadata=untrusted_metadata,
    )
    return document


def ingest_pdf_document(
    filename: str,
    content: bytes,
    *,
    max_upload_size_bytes: int,
    max_pages: int,
) -> tuple[ExtractedDocument, int]:
    if max_pages < 1:
        raise ValueError("max_pages must be positive.")
    document, page_count = _ingest_document(
        filename,
        content,
        max_upload_size_bytes=max_upload_size_bytes,
        max_pdf_pages=max_pages,
        required_suffix=".pdf",
    )
    if page_count is None:
        raise RuntimeError("PDF ingestion did not return a page count.")
    return document, page_count


def _ingest_document(
    filename: str,
    content: bytes,
    *,
    max_upload_size_bytes: int = DEFAULT_MAX_UPLOAD_SIZE_BYTES,
    untrusted_metadata: UntrustedDocumentMetadata | None = None,
    max_pdf_pages: int | None = None,
    required_suffix: str | None = None,
) -> tuple[ExtractedDocument, int | None]:
    safe_filename = _document_filename(filename)
    suffix = PurePosixPath(safe_filename).suffix.lower()
    if required_suffix is not None and suffix != required_suffix:
        raise DocumentIngestionError(
            415,
            "unsupported_document_type",
            "Only PDF files are supported for demo uploads.",
        )
    media_type = SUPPORTED_MEDIA_TYPES.get(suffix)
    if media_type is None:
        raise DocumentIngestionError(
            415,
            "unsupported_document_type",
            "Supported formats are PDF, DOCX, TXT, and Markdown.",
        )
    if not content:
        raise DocumentIngestionError(422, "empty_document", "The uploaded file is empty.")
    if len(content) > max_upload_size_bytes:
        raise DocumentIngestionError(
            413,
            "document_too_large",
            f"The uploaded file exceeds the {max_upload_size_bytes}-byte limit.",
        )

    page_count = None
    if suffix == ".pdf":
        extracted_text, page_count = _extract_pdf(
            content,
            max_pages=max_pdf_pages,
        )
    elif suffix == ".docx":
        extracted_text = _extract_docx(content)
    else:
        try:
            extracted_text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentIngestionError(
                422,
                "invalid_document_encoding",
                "TXT and Markdown files must use UTF-8 encoding.",
            ) from error

    normalized_text = _normalize_text(extracted_text)
    if not normalized_text:
        raise DocumentIngestionError(
            422,
            "no_extractable_text",
            "No extractable text was found in the uploaded document.",
        )

    return (
        ExtractedDocument(
            filename=safe_filename,
            media_type=media_type,
            sha256=sha256(content).hexdigest(),
            text=normalized_text,
            metadata=DocumentMetadata(
                untrusted=untrusted_metadata or UntrustedDocumentMetadata(),
            ),
        ),
        page_count,
    )
