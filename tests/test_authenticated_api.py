import json
from time import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWKClient

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.api.dependencies import get_api_service_runtime
from enterprise_document_assistant.core.auth import OIDCJWTVerifier
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.answer import GroundedAnswer
from enterprise_document_assistant.models.document import (
    ExtractedDocument,
    TrustedDocumentMetadata,
)

ISSUER = "https://identity.example.test/"
AUDIENCE = "enterprise-document-assistant"
JWKS_URL = "https://identity.example.test/.well-known/jwks.json"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_openapi_marks_only_protected_routes_as_bearer_authenticated() -> None:
    app = create_app(Settings(_env_file=None))
    schema = app.openapi()

    assert schema["paths"]["/documents"]["post"]["security"]
    assert schema["paths"]["/documents/extract"]["post"]["security"]
    assert schema["paths"]["/questions"]["post"]["security"]
    assert "security" not in schema["paths"]["/health"]["get"]


@pytest.fixture
def authenticated_app(monkeypatch: pytest.MonkeyPatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks_client = PyJWKClient(JWKS_URL)
    monkeypatch.setattr(
        jwks_client,
        "get_signing_key_from_jwt",
        lambda _: SimpleNamespace(key=private_key.public_key()),
    )
    app = create_app(
        Settings(
            _env_file=None,
            auth_issuer=ISSUER,
            auth_audience=AUDIENCE,
            auth_jwks_url=JWKS_URL,
        )
    )
    app.state.token_verifier = OIDCJWTVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url=JWKS_URL,
        jwks_client=jwks_client,
    )
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": "user-123",
            "tenant_id": "tenant-456",
            "exp": int(time()) + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    return app, token


@pytest.mark.anyio
async def test_document_and_question_routes_require_bearer_authentication() -> None:
    app = create_app(Settings(_env_file=None))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        extract_response = await client.post(
            "/documents/extract",
            files={"file": ("notes.txt", b"private text", "text/plain")},
        )
        malformed_upload_response = await client.post(
            "/documents/extract",
            content=b"not a valid multipart body",
            headers={"Content-Type": "multipart/form-data; boundary=broken"},
        )
        index_response = await client.post(
            "/documents",
            files={"file": ("notes.txt", b"private text", "text/plain")},
        )
        answer_response = await client.post(
            "/questions",
            json={"question": "What does the document say?"},
        )

    for response in (
        extract_response,
        malformed_upload_response,
        index_response,
        answer_response,
    ):
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_invalid_bearer_token_is_rejected_before_service_access(
    authenticated_app,
) -> None:
    app, token = authenticated_app
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/questions",
            headers={"Authorization": f"Bearer {token[:-1]}x"},
            json={"question": "What does the document say?"},
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


@pytest.mark.anyio
async def test_upload_assigns_trusted_owner_and_preserves_client_metadata(
    authenticated_app,
) -> None:
    app, token = authenticated_app

    class FakeIndexer:
        document: ExtractedDocument | None = None

        def index(self, document: ExtractedDocument) -> list[object]:
            self.document = document
            return [object(), object()]

    indexer = FakeIndexer()

    class FakeRuntime:
        async def get_rag_services(self) -> SimpleNamespace:
            return SimpleNamespace(indexer=indexer)

    app.dependency_overrides[get_api_service_runtime] = lambda: FakeRuntime()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/documents",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("policy.txt", b"Only authorized content.", "text/plain")},
            data={
                "client_metadata": json.dumps(
                    {"tenant_id": "attacker-tenant", "owner": "attacker"}
                )
            },
        )

    assert response.status_code == 201
    assert response.json()["chunk_count"] == 2
    assert indexer.document is not None
    assert indexer.document.metadata.trusted == TrustedDocumentMetadata(
        tenant_id="tenant-456",
        subject_id="user-123",
    )
    assert indexer.document.metadata.untrusted.values == {
        "tenant_id": "attacker-tenant",
        "owner": "attacker",
    }


@pytest.mark.anyio
async def test_question_route_builds_owner_filter_from_verified_claims(
    authenticated_app,
) -> None:
    app, token = authenticated_app

    class FakeAnswerer:
        question: str | None = None
        trusted_filter: TrustedDocumentMetadata | None = None

        async def answer(
            self,
            question: str,
            *,
            trusted_filter: TrustedDocumentMetadata | None = None,
        ) -> GroundedAnswer:
            self.question = question
            self.trusted_filter = trusted_filter
            return GroundedAnswer(
                answer="The document requires MFA. [S1]",
                insufficient_evidence=False,
                citations=[],
            )

    answerer = FakeAnswerer()

    class FakeRuntime:
        async def get_assistant_services(self) -> SimpleNamespace:
            return SimpleNamespace(answerer=answerer)

    app.dependency_overrides[get_api_service_runtime] = lambda: FakeRuntime()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/questions",
            headers={"Authorization": f"Bearer {token}"},
            json={"question": "What does the policy require?"},
        )

    assert response.status_code == 200
    assert answerer.question == "What does the policy require?"
    assert answerer.trusted_filter == TrustedDocumentMetadata(
        tenant_id="tenant-456",
        subject_id="user-123",
    )


@pytest.mark.anyio
async def test_question_route_rejects_client_supplied_identity(
    authenticated_app,
) -> None:
    app, token = authenticated_app
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/questions",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "question": "What does the policy require?",
                "tenant_id": "attacker-tenant",
            },
        )

    assert response.status_code == 422
