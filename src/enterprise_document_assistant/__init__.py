import uvicorn

from enterprise_document_assistant.core.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "enterprise_document_assistant.api.app:app",
        host=settings.host,
        port=settings.port,
        log_config=None,
    )
