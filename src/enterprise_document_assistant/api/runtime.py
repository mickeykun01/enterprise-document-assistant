import asyncio

from qdrant_client import QdrantClient
from starlette.concurrency import run_in_threadpool

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.rag.assistant_runtime import (
    AssistantServices,
    create_assistant_services,
)
from enterprise_document_assistant.rag.runtime import RAGServices, create_rag_services


class AssistantNotConfigured(Exception):
    pass


class QdrantUnavailable(Exception):
    def __init__(self, error_type: str) -> None:
        super().__init__("The Qdrant readiness probe failed.")
        self.error_type = error_type


class APIServiceRuntime:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = asyncio.Lock()
        self._rag: RAGServices | None = None
        self._assistant: AssistantServices | None = None

    async def get_rag_services(self) -> RAGServices:
        async with self._lock:
            if self._rag is None:
                self._rag = await run_in_threadpool(create_rag_services, self._settings)
            return self._rag

    async def get_assistant_services(self) -> AssistantServices:
        if not self._settings.llm_is_configured:
            raise AssistantNotConfigured

        async with self._lock:
            if self._rag is None:
                self._rag = await run_in_threadpool(create_rag_services, self._settings)
            if self._assistant is None:
                self._assistant = await run_in_threadpool(
                    create_assistant_services,
                    self._settings,
                    rag_services=self._rag,
                )
            return self._assistant

    async def check_qdrant(self) -> None:
        async with self._lock:
            try:
                if self._rag is not None:
                    await run_in_threadpool(
                        self._rag.qdrant_client.get_collections
                    )
                else:
                    await run_in_threadpool(self._probe_qdrant)
            except Exception as error:
                raise QdrantUnavailable(type(error).__name__) from error

    def _probe_qdrant(self) -> None:
        api_key = (
            self._settings.qdrant_api_key.get_secret_value()
            if self._settings.qdrant_api_key is not None
            else None
        )
        client = QdrantClient(
            url=self._settings.qdrant_url,
            api_key=api_key,
            timeout=2.0,
        )
        try:
            client.get_collections()
        finally:
            client.close()

    async def close(self) -> None:
        if self._assistant is not None:
            await self._assistant.close()
        elif self._rag is not None:
            self._rag.close()
