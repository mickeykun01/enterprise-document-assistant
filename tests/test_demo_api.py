import sqlite3
from datetime import datetime
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from enterprise_document_assistant.api.app import create_app
from enterprise_document_assistant.api.demo import SESSION_COOKIE_NAME
from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.api.runtime import APIServiceRuntime
from enterprise_document_assistant.services.demo_sessions import (
    SESSION_LIFETIME_SECONDS,
    DemoSessionStore,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def disable_sample_indexing_for_session_endpoint_tests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        APIServiceRuntime,
        "get_rag_services",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "enterprise_document_assistant.api.app.seed_demo_samples",
        Mock(return_value=()),
    )


@pytest.mark.anyio
async def test_create_demo_session_returns_limits_and_persists_cookie_session(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "demo" / "sessions.sqlite3"
    settings = Settings(
        _env_file=None,
        environment="development",
        demo_session_db_path=database_path,
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            response = await client.post("/demo/sessions")

        assert response.status_code == 201
        body = response.json()
        assert set(body) == {
            "expires_at",
            "expires_in_seconds",
            "limits",
            "usage",
            "remaining",
        }
        assert body["expires_in_seconds"] == SESSION_LIFETIME_SECONDS
        assert body["limits"] == {
            "max_uploads_per_session": 5,
            "max_file_size_bytes": 5 * 1024 * 1024,
            "max_pages_per_file": 25,
            "max_pages_per_session": 75,
            "max_questions_per_session": 20,
        }
        assert body["usage"] == {
            "uploads": 0,
            "uploaded_pages": 0,
            "questions": 0,
        }
        assert body["remaining"] == {
            "uploads": 5,
            "pages": 75,
            "questions": 20,
        }
        assert SESSION_COOKIE_NAME not in response.text

        cookie = SimpleCookie()
        cookie.load(response.headers["set-cookie"])
        session_cookie = cookie[SESSION_COOKIE_NAME]
        assert session_cookie["httponly"]
        assert session_cookie["path"] == "/demo"
        assert session_cookie["samesite"].lower() == "strict"
        assert session_cookie["max-age"] == str(SESSION_LIFETIME_SECONDS)
        assert session_cookie["secure"] == ""

        token = session_cookie.value
        session = app.state.demo_session_store.get_session(token)
        expires_at = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
        assert int(expires_at.timestamp()) == session.expires_at

    persisted_session = DemoSessionStore(database_path).get_session(token)
    assert persisted_session == session


@pytest.mark.anyio
async def test_production_demo_cookie_is_secure_and_route_is_public(
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        environment="production",
        demo_session_db_path=tmp_path / "production-sessions.sqlite3",
    )
    app = create_app(settings)

    assert "security" not in app.openapi()["paths"]["/demo/sessions"]["post"]

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="https://test",
        ) as client:
            response = await client.post("/demo/sessions")

    assert response.status_code == 201
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    assert cookie[SESSION_COOKIE_NAME]["secure"]


@pytest.mark.anyio
async def test_session_creation_failure_uses_api_error_response(
    tmp_path: Path,
) -> None:
    app = create_app(
        Settings(
            _env_file=None,
            demo_session_db_path=tmp_path / "sessions.sqlite3",
        )
    )

    class UnavailableSessionStore:
        def create_session(self) -> None:
            raise sqlite3.OperationalError("database unavailable")

    async with app.router.lifespan_context(app):
        app.state.demo_session_store = UnavailableSessionStore()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            response = await client.post("/demo/sessions")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "demo_session_unavailable",
            "message": "A demo session could not be created.",
        }
    }
