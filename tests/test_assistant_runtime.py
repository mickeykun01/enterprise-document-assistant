from types import SimpleNamespace

import pytest

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.rag.assistant_runtime import (
    create_assistant_services,
)


def test_assistant_runtime_selects_gemini_with_its_dedicated_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    provider = object()

    def create_gemini_provider(**kwargs: object) -> object:
        captured.update(kwargs)
        return provider

    monkeypatch.setattr(
        "enterprise_document_assistant.rag.assistant_runtime.GeminiProvider",
        create_gemini_provider,
    )
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        llm_model_name="gemini-test-model",
        gemini_api_key="gemini-test-key",
    )
    rag_services = SimpleNamespace(retriever=object(), close=lambda: None)

    services = create_assistant_services(settings, rag_services=rag_services)

    assert services.llm is provider
    assert captured["model_name"] == "gemini-test-model"
    assert captured["api_key"] == "gemini-test-key"
    assert captured["timeout_seconds"] == settings.llm_timeout_seconds
    assert captured["max_retries"] == settings.llm_max_retries
    assert captured["max_output_tokens"] == settings.llm_max_output_tokens
