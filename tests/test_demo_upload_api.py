from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from time import sleep
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from qdrant_client import QdrantClient

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.api.demo import SESSION_COOKIE_NAME
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.answer import (
    EvidenceExcerpt,
    GroundedClaim,
    LLMAnswerDraft,
)
from enterprise_document_assistant.models.document import (
    ExtractedDocument,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.answering import GroundedAnswerService
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.rag.runtime import RAGServices
from enterprise_document_assistant.services.chunking import DocumentChunker
from enterprise_document_assistant.services.demo_sessions import (
    MAX_PAGES_PER_FILE,
    MAX_PAGES_PER_SESSION,
    MAX_QUESTIONS_PER_SESSION,
    MAX_UPLOADS_PER_SESSION,
    DemoSessionStore,
)
from enterprise_document_assistant.services.llm import LLMTimeoutError


class DeterministicEmbeddings:
    model_name = "demo-upload-test"
    dimensions = 2

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, float(len(text) % 2)]


class DeterministicDemoLLM:
    def __init__(self) -> None:
        self.calls = 0
        self.last_evidence: Sequence[EvidenceExcerpt] = ()
        self.error: Exception | None = None

    async def generate(
        self,
        *,
        question: str,
        evidence: Sequence[EvidenceExcerpt],
    ) -> LLMAnswerDraft:
        self.calls += 1
        self.last_evidence = evidence
        if self.error is not None:
            raise self.error

        question_lower = question.lower()
        if "unknown unsupported fact" in question_lower:
            return LLMAnswerDraft(insufficient_evidence=True, claims=[])
        if "visitor a" in question_lower:
            target = "visitor a private marker"
        elif "visitor b" in question_lower:
            target = "visitor b private marker"
        elif "upload" in question_lower:
            target = "demo upload content"
        else:
            target = "multi-factor authentication"

        source = next(
            (
                item
                for item in evidence
                if target in " ".join(item.text.lower().split())
            ),
            None,
        )
        if source is None:
            return LLMAnswerDraft(insufficient_evidence=True, claims=[])
        return LLMAnswerDraft(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text=f"The evidence contains {target}.",
                    source_ids=[source.source_id],
                )
            ],
        )

    async def close(self) -> None:
        return None


def _make_pdf(text: str = "Demo upload content.", page_count: int = 1) -> bytes:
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

    if page_count == 1:
        return bytes(pdf)

    source = PdfReader(BytesIO(bytes(pdf)), strict=True)
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_page(source.pages[0])
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _make_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("demo-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def demo_upload_context(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        environment="test",
        qdrant_collection="demo_upload_api_test",
        embedding_dimensions=2,
        rag_chunk_size_chars=400,
        rag_chunk_overlap_chars=40,
        demo_session_db_path=tmp_path / "demo-sessions.sqlite3",
    )
    client = QdrantClient(":memory:")
    embeddings = DeterministicEmbeddings()
    vector_store = QdrantVectorStore(
        client,
        collection_name=settings.qdrant_collection,
        vector_dimensions=embeddings.dimensions,
        embedding_model_name=embeddings.model_name,
        create_payload_indexes=False,
    )
    indexer = DocumentIndexer(
        chunker=DocumentChunker(
            chunk_size_chars=settings.rag_chunk_size_chars,
            overlap_chars=settings.rag_chunk_overlap_chars,
        ),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    rag_services = RAGServices(
        indexer=indexer,
        retriever=SemanticRetriever(
            embeddings=embeddings,
            vector_store=vector_store,
            default_limit=50,
        ),
        qdrant_client=client,
    )
    demo_llm = DeterministicDemoLLM()
    answerer = GroundedAnswerService(
        retriever=rag_services.retriever,
        llm=demo_llm,
    )

    class TestRuntime:
        async def get_rag_services(self) -> RAGServices:
            return rag_services

        async def get_assistant_services(self) -> SimpleNamespace:
            return SimpleNamespace(rag=rag_services, answerer=answerer)

        async def close(self) -> None:
            rag_services.close()

    app = create_app(settings)
    app.state.api_service_runtime = TestRuntime()
    app.state.demo_test_llm = demo_llm
    with TestClient(app) as test_client:
        yield app, test_client, rag_services


def _session_cookie(app: Any, client: TestClient) -> str:
    created = app.state.demo_session_store.create_session()
    client.cookies.set(SESSION_COOKIE_NAME, created.token, path="/demo")
    return created.token


def _upload(client: TestClient, content: bytes, filename: str = "policy.pdf"):
    return client.post(
        "/demo/documents",
        files={"file": (filename, content, "application/pdf")},
    )


def test_listing_returns_three_shared_sample_documents(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    response = client.get("/demo/documents")

    assert response.status_code == 200
    documents = response.json()["documents"]
    assert response.json()["usage"] == {
        "uploads": 0,
        "uploaded_pages": 0,
        "questions": 0,
    }
    assert response.json()["remaining"] == {
        "uploads": 5,
        "pages": 75,
        "questions": 20,
    }
    assert response.json()["limits"]["max_questions_per_session"] == 20
    assert len(documents) == 3
    assert {document["filename"] for document in documents} == {
        "employee-onboarding.txt",
        "it-security-policy.txt",
        "leave-and-attendance.txt",
    }
    assert all(
        set(document)
        == {
            "document_id",
            "filename",
            "page_count",
            "chunk_count",
            "uploaded_at",
            "source",
        }
        for document in documents
    )
    assert all(document["source"] == "sample" for document in documents)
    assert all(document["page_count"] is None for document in documents)
    assert all(document["uploaded_at"] is None for document in documents)
    assert all(document["chunk_count"] > 0 for document in documents)


def test_listing_is_session_scoped_and_persistent(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    token = _session_cookie(app, client)
    owner_session = app.state.demo_session_store.get_session(token)

    upload_response = _upload(client, _make_pdf(), "owner-document.pdf")
    assert upload_response.status_code == 201
    owner_listing = client.get("/demo/documents").json()["documents"]
    owner_uploads = [
        document for document in owner_listing if document["source"] == "upload"
    ]
    assert len(owner_uploads) == 1
    assert owner_uploads[0]["document_id"] == upload_response.json()["document_id"]
    assert owner_uploads[0]["page_count"] == 1
    assert owner_uploads[0]["chunk_count"] == upload_response.json()[
        "chunk_count"
    ]
    assert owner_uploads[0]["uploaded_at"] is not None

    persisted_documents = DemoSessionStore(
        app.state.settings.demo_session_db_path
    ).list_documents(owner_session.session_id)
    assert len(persisted_documents) == 4
    assert sum(document.source == "upload" for document in persisted_documents) == 1

    visitor_session = app.state.demo_session_store.create_session()
    client.cookies.set(SESSION_COOKIE_NAME, visitor_session.token, path="/demo")
    visitor_listing = client.get("/demo/documents").json()["documents"]
    assert len(visitor_listing) == 3
    assert all(document["source"] == "sample" for document in visitor_listing)
    assert all(
        document["document_id"] != upload_response.json()["document_id"]
        for document in visitor_listing
    )


def test_listing_rejects_missing_invalid_and_expired_sessions(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context

    missing = client.get("/demo/documents")
    client.cookies.set(SESSION_COOKIE_NAME, "invalid-token", path="/demo")
    invalid = client.get("/demo/documents")
    expired_session = app.state.demo_session_store.create_session(now=1_000)
    client.cookies.set(SESSION_COOKIE_NAME, expired_session.token, path="/demo")
    expired = client.get("/demo/documents")

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "demo_session_required"
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_demo_session"
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "expired_demo_session"


def test_successful_upload_returns_usage_and_indexes_in_session_scope(
    demo_upload_context,
) -> None:
    app, client, rag_services = demo_upload_context
    token = _session_cookie(app, client)
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )

    response = _upload(client, _make_pdf())

    assert response.status_code == 201
    assert token not in response.text
    assert "security" not in app.openapi()["paths"]["/demo/documents"]["post"]
    body = response.json()
    assert body["filename"] == "policy.pdf"
    assert body["page_count"] == 1
    assert body["chunk_count"] >= 1
    assert body["usage"] == {
        "uploads": 1,
        "uploaded_pages": 1,
        "questions": 0,
    }
    assert body["remaining"] == {
        "uploads": 4,
        "pages": 74,
        "questions": 20,
    }
    assert body["limits"]["max_uploads_per_session"] == 5
    refreshed = client.get("/demo/documents").json()
    assert refreshed["usage"] == body["usage"]
    assert refreshed["remaining"] == body["remaining"]
    results = rag_services.retriever.retrieve(
        "policy",
        trusted_filter=TrustedDocumentMetadata(
            tenant_id="public-demo",
            groups=(f"demo:session:{session.session_id}",),
        ),
    )
    assert results
    assert {str(result.document_id) for result in results} == {body["document_id"]}
    assert all(
        result.metadata.trusted
        == TrustedDocumentMetadata(
            tenant_id="public-demo",
            groups=(f"demo:session:{session.session_id}",),
        )
        for result in results
    )


def test_missing_invalid_and_expired_sessions_are_rejected(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    content = _make_pdf()

    missing = _upload(client, content)
    client.cookies.set(SESSION_COOKIE_NAME, "invalid-token", path="/demo")
    invalid = _upload(client, content)
    expired_session = app.state.demo_session_store.create_session(now=1_000)
    client.cookies.set(SESSION_COOKIE_NAME, expired_session.token, path="/demo")
    expired = _upload(client, content)

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "demo_session_required"
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_demo_session"
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "expired_demo_session"


@pytest.mark.parametrize(
    ("filename", "content", "expected_status", "expected_code"),
    [
        ("report.txt", _make_pdf(), 415, "unsupported_document_type"),
        ("broken.pdf", b"%PDF-not-a-valid-document", 422, "invalid_document"),
        ("encrypted.pdf", _make_encrypted_pdf(), 422, "encrypted_document"),
        ("empty.pdf", _make_pdf(text=""), 422, "no_extractable_text"),
    ],
)
def test_invalid_pdf_uploads_are_rejected(
    demo_upload_context,
    filename: str,
    content: bytes,
    expected_status: int,
    expected_code: str,
) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    response = _upload(client, content, filename)

    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_code
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.upload_count == 0
    assert session.uploaded_pages == 0
    listing = client.get("/demo/documents").json()["documents"]
    assert len(listing) == 3
    assert all(document["source"] == "sample" for document in listing)


def test_oversized_pdf_is_rejected_before_indexing(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)
    limit = app.state.settings.demo_max_upload_size_bytes
    oversized = _make_pdf() + b" " * (limit + 1 - len(_make_pdf()))

    response = _upload(client, oversized)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "document_too_large"
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.upload_count == 0


def test_per_file_page_limit_is_enforced(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)
    too_many_pages = _make_pdf(page_count=MAX_PAGES_PER_FILE + 1)

    response = _upload(client, too_many_pages)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "pdf_page_limit_exceeded"
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.upload_count == 0
    assert session.uploaded_pages == 0
    listing = client.get("/demo/documents").json()["documents"]
    assert len(listing) == 3
    assert all(document["source"] == "sample" for document in listing)


def test_upload_and_total_page_quotas_are_enforced(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    for _ in range(MAX_UPLOADS_PER_SESSION):
        response = _upload(client, _make_pdf())
        assert response.status_code == 201

    upload_limit_response = _upload(client, _make_pdf())
    assert upload_limit_response.status_code == 429
    assert upload_limit_response.json()["error"]["code"] == (
        "demo_upload_quota_exceeded"
    )
    exhausted_usage = client.get("/demo/documents").json()
    assert exhausted_usage["usage"]["uploads"] == MAX_UPLOADS_PER_SESSION
    assert exhausted_usage["remaining"] == {
        "uploads": 0,
        "pages": MAX_PAGES_PER_SESSION - MAX_UPLOADS_PER_SESSION,
        "questions": MAX_QUESTIONS_PER_SESSION,
    }

    second_session = app.state.demo_session_store.create_session()
    client.cookies.set(SESSION_COOKIE_NAME, second_session.token, path="/demo")
    twenty_five_pages = _make_pdf(page_count=MAX_PAGES_PER_FILE)
    for _ in range(MAX_PAGES_PER_SESSION // MAX_PAGES_PER_FILE):
        response = _upload(client, twenty_five_pages)
        assert response.status_code == 201

    page_limit_response = _upload(client, _make_pdf())
    assert page_limit_response.status_code == 429
    assert page_limit_response.json()["error"]["code"] == (
        "demo_upload_quota_exceeded"
    )
    current_session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert current_session.upload_count == 3
    assert current_session.uploaded_pages == MAX_PAGES_PER_SESSION
    exhausted_pages = client.get("/demo/documents").json()
    assert exhausted_pages["usage"]["uploaded_pages"] == MAX_PAGES_PER_SESSION
    assert exhausted_pages["remaining"] == {
        "uploads": MAX_UPLOADS_PER_SESSION - 3,
        "pages": 0,
        "questions": MAX_QUESTIONS_PER_SESSION,
    }


def test_concurrent_uploads_cannot_exceed_session_upload_quota(
    demo_upload_context,
) -> None:
    app, client, rag_services = demo_upload_context
    _session_cookie(app, client)
    real_indexer = rag_services.indexer

    class DelayedIndexer:
        def index(self, document: ExtractedDocument) -> list[Any]:
            sleep(0.05)
            return real_indexer.index(document)

    rag_services.indexer = DelayedIndexer()

    with ThreadPoolExecutor(max_workers=MAX_UPLOADS_PER_SESSION + 1) as executor:
        responses = list(
            executor.map(
                lambda _: _upload(client, _make_pdf()),
                range(MAX_UPLOADS_PER_SESSION + 1),
            )
        )

    assert sum(response.status_code == 201 for response in responses) == (
        MAX_UPLOADS_PER_SESSION
    )
    assert sum(response.status_code == 429 for response in responses) == 1
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.upload_count == MAX_UPLOADS_PER_SESSION
    assert session.uploaded_pages == MAX_UPLOADS_PER_SESSION


def test_indexing_failure_rolls_back_reserved_usage(demo_upload_context) -> None:
    app, client, rag_services = demo_upload_context
    _session_cookie(app, client)

    class FailingIndexer:
        def index(self, document: ExtractedDocument) -> list[Any]:
            raise RuntimeError(
                f"simulated indexing failure for {document.filename}"
            )

    rag_services.indexer = FailingIndexer()
    response = _upload(client, _make_pdf())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == (
        "demo_document_indexing_unavailable"
    )
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.upload_count == 0
    assert session.uploaded_pages == 0
    listing = client.get("/demo/documents").json()["documents"]
    assert len(listing) == 3
    assert all(document["source"] == "sample" for document in listing)


def test_question_answers_from_shared_samples_with_grounded_citations(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    response = client.post(
        "/demo/questions",
        json={"question": "What does the IT policy say about MFA?"},
    )

    assert response.status_code == 200
    assert "security" not in app.openapi()["paths"]["/demo/questions"]["post"]
    body = response.json()
    assert set(body) == {
        "answer",
        "insufficient_evidence",
        "citations",
        "limits",
        "usage",
        "remaining",
    }
    assert body["usage"] == {
        "uploads": 0,
        "uploaded_pages": 0,
        "questions": 1,
    }
    assert body["remaining"] == {
        "uploads": 5,
        "pages": 75,
        "questions": 19,
    }
    assert body["insufficient_evidence"] is False
    assert body["citations"]
    assert any(
        citation["filename"] == "it-security-policy.txt"
        for citation in body["citations"]
    )
    assert "multi-factor authentication" in body["answer"]
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.question_count == 1


def test_question_answers_include_only_current_visitor_uploads(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    visitor_a_token = _session_cookie(app, client)
    visitor_a = app.state.demo_session_store.get_session(visitor_a_token)
    visitor_a_upload = _upload(
        client,
        _make_pdf("Visitor A private marker."),
        "visitor-a.pdf",
    )
    assert visitor_a_upload.status_code == 201

    visitor_b = app.state.demo_session_store.create_session()
    client.cookies.set(SESSION_COOKIE_NAME, visitor_b.token, path="/demo")
    visitor_b_upload = _upload(
        client,
        _make_pdf("Visitor B private marker."),
        "visitor-b.pdf",
    )
    assert visitor_b_upload.status_code == 201

    client.cookies.set(SESSION_COOKIE_NAME, visitor_a_token, path="/demo")
    response = client.post(
        "/demo/questions",
        json={"question": "What is the visitor A private marker?"},
    )

    assert response.status_code == 200
    body = response.json()
    assert "visitor a private marker" in body["answer"]
    assert any(
        citation["filename"] == "visitor-a.pdf"
        for citation in body["citations"]
    )
    assert all(
        "visitor b private marker" not in evidence.text.lower()
        for evidence in app.state.demo_test_llm.last_evidence
    )
    assert app.state.demo_session_store.get_session_by_id(
        visitor_a.session_id
    ).question_count == 1
    assert app.state.demo_session_store.get_session_by_id(
        visitor_b.session.session_id
    ).question_count == 0


def test_question_returns_insufficient_evidence_from_existing_answer_schema(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    response = client.post(
        "/demo/questions",
        json={"question": "Is there an unknown unsupported fact?"},
    )

    assert response.status_code == 200
    assert response.json()["insufficient_evidence"] is True
    assert response.json()["citations"] == []


def test_question_rejects_missing_invalid_and_expired_sessions(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context

    missing = client.post("/demo/questions", json={"question": "What is covered?"})
    client.cookies.set(SESSION_COOKIE_NAME, "invalid-token", path="/demo")
    invalid = client.post("/demo/questions", json={"question": "What is covered?"})
    expired_session = app.state.demo_session_store.create_session(now=1_000)
    client.cookies.set(SESSION_COOKIE_NAME, expired_session.token, path="/demo")
    expired = client.post("/demo/questions", json={"question": "What is covered?"})

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "demo_session_required"
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_demo_session"
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "expired_demo_session"


def test_question_quota_is_atomic_and_rejects_the_21st_question(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    responses = [
        client.post(
            "/demo/questions",
            json={"question": "What does the IT policy say about MFA?"},
        )
        for _ in range(20)
    ]
    exceeded = client.post(
        "/demo/questions",
        json={"question": "What does the IT policy say about MFA?"},
    )

    assert all(response.status_code == 200 for response in responses)
    assert responses[-1].json()["usage"]["questions"] == 20
    assert responses[-1].json()["remaining"]["questions"] == 0
    assert exceeded.status_code == 429
    assert exceeded.json()["error"]["code"] == "demo_question_quota_exceeded"
    assert app.state.demo_test_llm.calls == 20
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.question_count == 20
    refreshed = client.get("/demo/documents").json()
    assert refreshed["usage"]["questions"] == 20
    assert refreshed["remaining"]["questions"] == 0


def test_question_count_is_kept_when_provider_fails(demo_upload_context) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)
    app.state.demo_test_llm.error = LLMTimeoutError("simulated provider timeout")

    response = client.post(
        "/demo/questions",
        json={"question": "What does the IT policy say about MFA?"},
    )

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "llm_timeout"
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.question_count == 1
    refreshed = client.get("/demo/documents").json()
    assert refreshed["usage"]["questions"] == 1
    assert refreshed["remaining"]["questions"] == 19


def test_question_does_not_accept_visitor_supplied_retrieval_scope(
    demo_upload_context,
) -> None:
    app, client, _ = demo_upload_context
    _session_cookie(app, client)

    response = client.post(
        "/demo/questions",
        json={
            "question": "What does the IT policy say?",
            "tenant_id": "attacker-tenant",
            "groups": ["demo:sample"],
        },
    )

    assert response.status_code == 422
    session = app.state.demo_session_store.get_session(
        client.cookies.get(SESSION_COOKIE_NAME)
    )
    assert session.question_count == 0
