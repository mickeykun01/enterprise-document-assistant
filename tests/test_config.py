import pytest
from pydantic import ValidationError

from enterprise_document_assistant.core.config import Settings


def test_settings_load_prefixed_environment_variables(monkeypatch) -> None:
    monkeypatch.setenv("EDA_APP_NAME", "Configured Assistant")
    monkeypatch.setenv("EDA_PORT", "8123")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Configured Assistant"
    assert settings.port == 8123


def test_authentication_settings_must_be_configured_together() -> None:
    with pytest.raises(ValidationError, match="must be configured together"):
        Settings(
            _env_file=None,
            auth_issuer="https://identity.example.test/",
        )


def test_production_auth_urls_require_https() -> None:
    with pytest.raises(ValidationError, match="must use HTTPS"):
        Settings(
            _env_file=None,
            environment="production",
            auth_issuer="http://identity.example.test/",
            auth_audience="enterprise-document-assistant",
            auth_jwks_url="http://identity.example.test/keys",
        )


def test_demo_session_cookie_defaults_by_environment_and_cannot_be_insecure_in_prod() -> None:
    assert Settings(_env_file=None, environment="development").secure_demo_session_cookie is False
    assert Settings(_env_file=None, environment="production").secure_demo_session_cookie is True
    assert (
        Settings(
            _env_file=None,
            environment="development",
            demo_session_cookie_secure=True,
        ).secure_demo_session_cookie
        is True
    )

    with pytest.raises(ValidationError, match="must be Secure"):
        Settings(
            _env_file=None,
            environment="production",
            demo_session_cookie_secure=False,
        )
