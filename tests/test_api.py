import httpx
import pytest

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.core.errors import APIError


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_health_endpoint_returns_service_name() -> None:
    app = create_app(Settings(_env_file=None, app_name="Test Assistant"))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "Test Assistant"}


@pytest.mark.anyio
async def test_api_error_uses_consistent_error_response() -> None:
    app = create_app(Settings(_env_file=None))

    def raise_api_error() -> None:
        raise APIError(status_code=403, code="access_denied", message="Not allowed")

    app.add_api_route("/test-error", raise_api_error)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/test-error")

    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "access_denied", "message": "Not allowed"}
    }
