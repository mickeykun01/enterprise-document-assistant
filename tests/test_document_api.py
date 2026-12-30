import json

import httpx
import pytest

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.models.auth import AuthenticatedPrincipal


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _authenticated_app(settings: Settings):
    class TestVerifier:
        def verify(self, token: str) -> AuthenticatedPrincipal:
            assert token == "stage2-test-token"
            return AuthenticatedPrincipal(
                tenant_id="test-tenant",
                subject_id="test-user",
            )

    app = create_app(settings)
    app.state.token_verifier = TestVerifier()
    return app


@pytest.mark.anyio
async def test_extract_endpoint_returns_text_and_keeps_metadata_untrusted() -> None:
    app = _authenticated_app(Settings(_env_file=None, max_upload_size_bytes=1024))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.post(
            "/documents/extract",
            headers={"Authorization": "Bearer stage2-test-token"},
            files={"file": ("notes.txt", b"Hello\r\nworld", "text/plain")},
            data={
                "client_metadata": json.dumps(
                    {"tenant_id": "client-claimed", "classification": "internal"}
                )
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "notes.txt"
    assert body["text"] == "Hello\nworld"
    assert body["metadata"]["untrusted"]["values"]["tenant_id"] == "client-claimed"
    assert body["metadata"]["trusted"] is None


@pytest.mark.anyio
async def test_extract_endpoint_rejects_oversized_upload() -> None:
    app = _authenticated_app(Settings(_env_file=None, max_upload_size_bytes=4))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.post(
            "/documents/extract",
            headers={"Authorization": "Bearer stage2-test-token"},
            files={"file": ("notes.txt", b"12345", "text/plain")},
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "document_too_large"


@pytest.mark.anyio
async def test_extract_endpoint_rejects_invalid_metadata() -> None:
    app = _authenticated_app(Settings(_env_file=None))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.post(
            "/documents/extract",
            headers={"Authorization": "Bearer stage2-test-token"},
            files={"file": ("notes.txt", b"content", "text/plain")},
            data={"client_metadata": '["not", "an", "object"]'},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_client_metadata"
