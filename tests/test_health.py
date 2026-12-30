import httpx
import pytest

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.core.auth import AuthenticationProviderUnavailable
from enterprise_document_assistant.core.config import Settings


def _ready_settings() -> Settings:
    return Settings(
        _env_file=None,
        auth_issuer="https://identity.example.test/",
        auth_audience="enterprise-document-assistant",
        auth_jwks_url="https://identity.example.test/keys",
        llm_model_name="test-model",
        llm_api_key="test-only-key",
    )


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_health_is_liveness_and_readiness_checks_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ReadyVerifier:
        def check_jwks(self) -> None:
            return None

    class ReadyQdrant:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

        def get_collections(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "enterprise_document_assistant.api.runtime.QdrantClient",
        ReadyQdrant,
    )
    app = create_app(_ready_settings())
    app.state.token_verifier = ReadyVerifier()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        health_response = await client.get("/health")
        ready_response = await client.get("/ready")

    assert health_response.status_code == 200
    assert ready_response.status_code == 200
    assert ready_response.json() == {"status": "ready"}
    assert len(ready_response.headers["x-request-id"]) == 32


@pytest.mark.anyio
async def test_readiness_returns_503_when_qdrant_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ReadyVerifier:
        def check_jwks(self) -> None:
            return None

    class OfflineQdrant:
        def __init__(self, **_: object) -> None:
            pass

        def get_collections(self) -> None:
            raise OSError("private test failure")

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "enterprise_document_assistant.api.runtime.QdrantClient",
        OfflineQdrant,
    )
    app = create_app(_ready_settings())
    app.state.token_verifier = ReadyVerifier()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_ready"


@pytest.mark.anyio
async def test_readiness_returns_503_when_identity_provider_is_unavailable() -> None:
    class OfflineVerifier:
        def check_jwks(self) -> None:
            raise AuthenticationProviderUnavailable("test outage")

    app = create_app(_ready_settings())
    app.state.token_verifier = OfflineVerifier()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_ready"


@pytest.mark.anyio
async def test_unconfigured_dependencies_do_not_break_liveness() -> None:
    app = create_app(Settings(_env_file=None))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        health_response = await client.get("/health")
        ready_response = await client.get("/ready")

    assert health_response.status_code == 200
    assert ready_response.status_code == 503


def test_gemini_readiness_uses_its_dedicated_api_key() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        llm_model_name="gemini-test-model",
        gemini_api_key="gemini-test-key",
    )
    settings_without_key = Settings(
        _env_file=None,
        llm_provider="gemini",
        llm_model_name="gemini-test-model",
        llm_api_key="openai-test-key",
    )

    assert settings.llm_is_configured
    assert not settings_without_key.llm_is_configured


def test_gemini_api_key_uses_dedicated_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EDA_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("EDA_LLM_MODEL_NAME", "gemini-test-model")
    monkeypatch.setenv("EDA_GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.delenv("EDA_LLM_API_KEY", raising=False)

    settings = Settings(_env_file=None)

    assert settings.llm_is_configured
    assert settings.gemini_api_key is not None
    assert settings.gemini_api_key.get_secret_value() == "gemini-test-key"


@pytest.mark.anyio
async def test_readiness_accepts_configured_gemini_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ReadyVerifier:
        def check_jwks(self) -> None:
            return None

    class ReadyQdrant:
        def __init__(self, **_: object) -> None:
            pass

        def get_collections(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "enterprise_document_assistant.api.runtime.QdrantClient",
        ReadyQdrant,
    )
    settings = Settings(
        _env_file=None,
        auth_issuer="https://identity.example.test/",
        auth_audience="enterprise-document-assistant",
        auth_jwks_url="https://identity.example.test/keys",
        llm_provider="gemini",
        llm_model_name="gemini-test-model",
        gemini_api_key="gemini-test-key",
    )
    app = create_app(settings)
    app.state.token_verifier = ReadyVerifier()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 200
