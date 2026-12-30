import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from google import genai
from google.genai import types as genai_types
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI

from enterprise_document_assistant.models.answer import (
    EvidenceExcerpt,
    GroundedClaim,
    LLMAnswerDraft,
)
from enterprise_document_assistant.core.logging import JsonFormatter
from enterprise_document_assistant.services.llm import (
    GeminiProvider,
    LLMResponseError,
    LLMServiceError,
    LLMTimeoutError,
    OpenAIResponsesProvider,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_provider_uses_responses_structured_output_without_state_storage() -> None:
    client = AsyncOpenAI(api_key="unit-test-key")
    provider = OpenAIResponsesProvider(
        model_name="deployment-name",
        api_key="unit-test-key",
        client=client,
    )
    draft = LLMAnswerDraft(
        insufficient_evidence=False,
        claims=[GroundedClaim(text="The policy requires MFA.", source_ids=["S1"])],
    )

    try:
        with patch.object(
            client.responses,
            "parse",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(output_parsed=draft),
        ) as parse:
            result = await provider.generate(
                question="What does the policy require?",
                evidence=[EvidenceExcerpt(source_id="S1", text="MFA is required.")],
            )
    finally:
        await client.close()

    assert result == draft
    request = parse.await_args.kwargs
    assert request["model"] == "deployment-name"
    assert request["text_format"] is LLMAnswerDraft
    assert request["store"] is False
    assert request["max_output_tokens"] == 1200
    prompt_data = json.loads(request["input"])
    assert prompt_data["question"] == "What does the policy require?"
    assert prompt_data["evidence"] == [
        {"source_id": "S1", "text": "MFA is required."}
    ]


@pytest.mark.anyio
async def test_provider_maps_sdk_timeout_to_service_timeout() -> None:
    client = AsyncOpenAI(api_key="unit-test-key")
    provider = OpenAIResponsesProvider(
        model_name="deployment-name",
        api_key="unit-test-key",
        client=client,
    )
    timeout_error = APITimeoutError(
        request=httpx.Request("POST", "https://api.openai.com/v1/responses")
    )

    try:
        with patch.object(
            client.responses,
            "parse",
            new_callable=AsyncMock,
            side_effect=timeout_error,
        ):
            with pytest.raises(LLMTimeoutError, match="timed out"):
                await provider.generate(question="Q?", evidence=[])
    finally:
        await client.close()


@pytest.mark.anyio
async def test_provider_maps_connection_errors_to_service_errors() -> None:
    client = AsyncOpenAI(api_key="unit-test-key")
    provider = OpenAIResponsesProvider(
        model_name="deployment-name",
        api_key="unit-test-key",
        client=client,
    )
    connection_error = APIConnectionError(
        request=httpx.Request("POST", "https://api.openai.com/v1/responses")
    )

    try:
        with patch.object(
            client.responses,
            "parse",
            new_callable=AsyncMock,
            side_effect=connection_error,
        ):
            with pytest.raises(LLMServiceError, match="Could not connect"):
                await provider.generate(question="Q?", evidence=[])
    finally:
        await client.close()


@pytest.mark.anyio
async def test_provider_rejects_missing_structured_output() -> None:
    client = AsyncOpenAI(api_key="unit-test-key")
    provider = OpenAIResponsesProvider(
        model_name="deployment-name",
        api_key="unit-test-key",
        client=client,
    )

    try:
        with patch.object(
            client.responses,
            "parse",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(output_parsed=None),
        ):
            with pytest.raises(LLMResponseError, match="valid answer"):
                await provider.generate(question="Q?", evidence=[])
    finally:
        await client.close()


@pytest.mark.anyio
async def test_gemini_provider_uses_structured_output_and_shared_evidence_prompt() -> None:
    client = genai.Client(api_key="unit-test-key")
    provider = GeminiProvider(
        model_name="gemini-test-model",
        api_key="unit-test-key",
        client=client,
    )
    draft = LLMAnswerDraft(
        insufficient_evidence=False,
        claims=[GroundedClaim(text="The policy requires MFA.", source_ids=["S1"])],
    )

    try:
        with patch.object(
            client.aio.models,
            "generate_content",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(parsed=draft, text=draft.model_dump_json()),
        ) as generate_content:
            result = await provider.generate(
                question="What does the policy require?",
                evidence=[EvidenceExcerpt(source_id="S1", text="MFA is required.")],
            )
    finally:
        await client.aio.aclose()

    assert result == draft
    request = generate_content.await_args.kwargs
    assert request["model"] == "gemini-test-model"
    assert request["contents"] == json.dumps(
        {
            "question": "What does the policy require?",
            "evidence": [{"source_id": "S1", "text": "MFA is required."}],
        },
        ensure_ascii=False,
    )
    assert request["config"].response_schema is None
    assert request["config"].response_json_schema["propertyOrdering"] == [
        "insufficient_evidence",
        "claims",
    ]
    assert request["config"].response_mime_type == "application/json"
    assert request["config"].max_output_tokens == 1200


@pytest.mark.anyio
async def test_gemini_provider_serializes_json_schema_with_rest_casing() -> None:
    captured_body: dict[str, object] = {}

    async def capture_request(request: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(await request.aread()))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": (
                                        '{"insufficient_evidence":true,'
                                        '"claims":[]}'
                                    )
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(capture_request),
        trust_env=False,
    )
    client = genai.Client(
        api_key="unit-test-key",
        http_options=genai_types.HttpOptions(httpx_async_client=http_client),
    )
    provider = GeminiProvider(
        model_name="gemini-test-model",
        api_key="unit-test-key",
        client=client,
    )

    try:
        result = await provider.generate(question="Q?", evidence=[])
    finally:
        await client.aio.aclose()

    assert result == LLMAnswerDraft(insufficient_evidence=True, claims=[])
    schema = captured_body["generationConfig"]["responseJsonSchema"]
    assert schema["propertyOrdering"] == ["insufficient_evidence", "claims"]
    assert schema["properties"]["claims"]["items"]["propertyOrdering"] == [
        "text",
        "source_ids",
    ]

    def has_snake_case_property_ordering(value: object) -> bool:
        if isinstance(value, dict):
            return "property_ordering" in value or any(
                has_snake_case_property_ordering(item)
                for item in value.values()
            )
        if isinstance(value, list):
            return any(has_snake_case_property_ordering(item) for item in value)
        return False

    assert not has_snake_case_property_ordering(captured_body)


@pytest.mark.anyio
async def test_gemini_provider_maps_timeout_and_connection_errors() -> None:
    client = genai.Client(api_key="unit-test-key")
    provider = GeminiProvider(
        model_name="gemini-test-model",
        api_key="unit-test-key",
        client=client,
    )

    try:
        with patch.object(
            client.aio.models,
            "generate_content",
            new_callable=AsyncMock,
            side_effect=httpx.ReadTimeout("private test failure"),
        ):
            with pytest.raises(LLMTimeoutError, match="timed out"):
                await provider.generate(question="Q?", evidence=[])

        with patch.object(
            client.aio.models,
            "generate_content",
            new_callable=AsyncMock,
            side_effect=httpx.ConnectError("private test failure"),
        ):
            with pytest.raises(LLMServiceError, match="Could not connect"):
                await provider.generate(question="Q?", evidence=[])
    finally:
        await client.aio.aclose()


@pytest.mark.anyio
async def test_gemini_provider_logs_sanitized_api_error_without_exposing_secrets(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_key = "gemini-test-secret"
    question = "private question contents"
    evidence = [
        EvidenceExcerpt(
            source_id="private-source-id",
            text="private evidence contents",
        )
    ]
    request_contents = json.dumps(
        {
            "question": question,
            "evidence": [
                {"source_id": "private-source-id", "text": "private evidence contents"}
            ],
        },
        ensure_ascii=False,
    )
    authorization_value = "private-bearer-token"
    provider_message = (
        f"Invalid request; api_key={api_key}; "
        f"Authorization: Bearer {authorization_value}; payload={request_contents}"
    )
    monkeypatch.setattr(
        "enterprise_document_assistant.services.llm._gemini_proxy_in_use",
        lambda: True,
    )
    client = genai.Client(api_key=api_key)
    provider = GeminiProvider(
        model_name="gemini-test-model",
        api_key=api_key,
        client=client,
    )

    try:
        with caplog.at_level(
            logging.WARNING,
            logger="enterprise_document_assistant.services.llm",
        ):
            with patch.object(
                client.aio.models,
                "generate_content",
                new_callable=AsyncMock,
                side_effect=genai.errors.APIError(
                    400,
                    {"error": {"message": provider_message}},
                    response=httpx.Response(
                        400,
                        headers={"content-type": "text/html"},
                        text=provider_message,
                    ),
                ),
            ):
                with pytest.raises(LLMServiceError, match="HTTP 400") as error:
                    await provider.generate(question=question, evidence=evidence)
    finally:
        await client.aio.aclose()

    record = next(
        record
        for record in caplog.records
        if record.message == "gemini_api_error"
    )
    assert record.status_code == 400
    assert "Invalid request" in record.error_message
    assert record.response_content_type == "text/html"
    assert "Invalid request" in record.response_body
    assert record.proxy_used is True
    formatted_log = JsonFormatter().format(record)
    assert "Invalid request" in formatted_log
    assert '"status_code": 400' in formatted_log
    assert '"response_content_type": "text/html"' in formatted_log
    assert '"proxy_used": true' in formatted_log
    for sensitive_value in (
        api_key,
        authorization_value,
        request_contents,
        question,
        "private-source-id",
        "private evidence contents",
    ):
        assert sensitive_value not in record.error_message
        assert sensitive_value not in record.response_body
        assert sensitive_value not in formatted_log
    assert "HTTP 400" in str(error.value)


@pytest.mark.anyio
async def test_gemini_provider_rejects_missing_structured_output() -> None:
    client = genai.Client(api_key="unit-test-key")
    provider = GeminiProvider(
        model_name="gemini-test-model",
        api_key="unit-test-key",
        client=client,
    )

    try:
        with patch.object(
            client.aio.models,
            "generate_content",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(parsed=None, text=None),
        ):
            with pytest.raises(LLMResponseError, match="valid answer"):
                await provider.generate(question="Q?", evidence=[])
    finally:
        await client.aio.aclose()
