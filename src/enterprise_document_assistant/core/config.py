from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EDA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Enterprise Document Assistant"
    environment: Literal["development", "test", "staging", "production"] = (
        "development"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    max_upload_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    demo_max_upload_size_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    demo_session_db_path: Path = Path("data/demo-sessions.sqlite3")
    demo_session_cookie_secure: bool | None = None
    rag_chunk_size_chars: int = Field(default=1600, ge=1)
    rag_chunk_overlap_chars: int = Field(default=200, ge=0)
    rag_retrieval_top_k: int = Field(default=5, ge=1, le=100)
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = Field(default=384, ge=1)
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "enterprise_document_chunks"
    llm_provider: Literal["openai", "azure_openai", "gemini"] = "openai"
    llm_model_name: str | None = None
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    llm_max_retries: int = Field(default=1, ge=0, le=5)
    llm_max_context_chars: int = Field(default=20_000, ge=1)
    llm_max_output_tokens: int = Field(default=1200, ge=1)
    auth_issuer: str | None = None
    auth_audience: str | None = None
    auth_jwks_url: str | None = None
    auth_tenant_claim: str = Field(default="tenant_id", min_length=1)

    @property
    def llm_is_configured(self) -> bool:
        if not self.llm_model_name or not self.llm_model_name.strip():
            return False
        if self.llm_provider == "gemini":
            return bool(
                self.gemini_api_key
                and self.gemini_api_key.get_secret_value().strip()
            )
        return bool(
            self.llm_api_key
            and self.llm_api_key.get_secret_value().strip()
            and (
                self.llm_provider != "azure_openai"
                or (self.llm_base_url and self.llm_base_url.strip())
            )
        )

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        if self.rag_chunk_overlap_chars >= self.rag_chunk_size_chars:
            raise ValueError(
                "rag_chunk_overlap_chars must be smaller than rag_chunk_size_chars."
            )
        auth_values = (self.auth_issuer, self.auth_audience, self.auth_jwks_url)
        if any(value is not None for value in auth_values):
            if not all(value and value.strip() for value in auth_values):
                raise ValueError(
                    "auth_issuer, auth_audience, and auth_jwks_url must be configured together."
                )
            issuer = self.auth_issuer
            jwks_url = self.auth_jwks_url
            assert issuer is not None and jwks_url is not None
            for url in (issuer, jwks_url):
                parsed_url = urlsplit(url)
                is_local_http = (
                    self.environment in {"development", "test"}
                    and parsed_url.scheme == "http"
                    and parsed_url.hostname in {"localhost", "127.0.0.1", "::1"}
                )
                if parsed_url.scheme != "https" and not is_local_http:
                    raise ValueError(
                        "OIDC issuer and JWKS URLs must use HTTPS outside local development."
                    )
                if parsed_url.username or parsed_url.password:
                    raise ValueError("OIDC URLs must not contain embedded credentials.")
        if not self.auth_tenant_claim.strip():
            raise ValueError("auth_tenant_claim must not be empty.")
        if (
            self.environment in {"staging", "production"}
            and self.demo_session_cookie_secure is False
        ):
            raise ValueError(
                "The demo session cookie must be Secure in staging and production."
            )
        return self

    @property
    def secure_demo_session_cookie(self) -> bool:
        if self.demo_session_cookie_secure is not None:
            return self.demo_session_cookie_secure
        return self.environment in {"staging", "production"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
