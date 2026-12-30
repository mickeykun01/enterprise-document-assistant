import json
import logging

from enterprise_document_assistant.core.logging import (
    JsonFormatter,
    request_id_context,
)


def test_json_formatter_includes_request_context_and_safe_http_fields() -> None:
    context_token = request_id_context.set("test-request-123")
    try:
        record = logging.LogRecord(
            name="enterprise_document_assistant.api",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="http_request_completed",
            args=(),
            exc_info=None,
        )
        record.method = "POST"
        record.route = "/documents"
        record.status_code = 201
        record.duration_ms = 12.5

        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_context.reset(context_token)

    assert payload["request_id"] == "test-request-123"
    assert payload["method"] == "POST"
    assert payload["route"] == "/documents"
    assert payload["status_code"] == 201
    assert payload["duration_ms"] == 12.5
    assert "authorization" not in payload
    assert "body" not in payload
