from dataclasses import dataclass

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.rag.answering import GroundedAnswerService
from enterprise_document_assistant.rag.runtime import RAGServices, create_rag_services
from enterprise_document_assistant.services.llm import (
    GeminiProvider,
    LLMProvider,
    OpenAIResponsesProvider,
)


@dataclass
class AssistantServices:
    rag: RAGServices
    llm: LLMProvider
    answerer: GroundedAnswerService

    async def close(self) -> None:
        try:
            await self.llm.close()
        finally:
            self.rag.close()


def create_assistant_services(
    settings: Settings,
    *,
    rag_services: RAGServices | None = None,
) -> AssistantServices:
    if not settings.llm_model_name or not settings.llm_model_name.strip():
        raise ValueError("EDA_LLM_MODEL_NAME must be configured.")
    if settings.llm_provider == "gemini":
        if (
            settings.gemini_api_key is None
            or not settings.gemini_api_key.get_secret_value().strip()
        ):
            raise ValueError("EDA_GEMINI_API_KEY must be configured.")
        api_key = settings.gemini_api_key.get_secret_value()
    else:
        if (
            settings.llm_api_key is None
            or not settings.llm_api_key.get_secret_value().strip()
        ):
            raise ValueError("EDA_LLM_API_KEY must be configured.")
        api_key = settings.llm_api_key.get_secret_value()
    if settings.llm_provider == "azure_openai" and (
        not settings.llm_base_url or not settings.llm_base_url.strip()
    ):
        raise ValueError(
            "EDA_LLM_BASE_URL must be configured for the Azure OpenAI provider."
        )

    rag = rag_services or create_rag_services(settings)
    if settings.llm_provider == "gemini":
        llm: LLMProvider = GeminiProvider(
            model_name=settings.llm_model_name,
            api_key=api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    else:
        llm = OpenAIResponsesProvider(
            model_name=settings.llm_model_name,
            api_key=api_key,
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    answerer = GroundedAnswerService(
        retriever=rag.retriever,
        llm=llm,
        max_context_chars=settings.llm_max_context_chars,
    )
    return AssistantServices(rag=rag, llm=llm, answerer=answerer)
