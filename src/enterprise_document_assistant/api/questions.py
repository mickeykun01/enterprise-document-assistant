from typing import Annotated

from fastapi import APIRouter, Depends

from enterprise_document_assistant.api.authenticated_route import (
    AuthenticatedAPIRoute,
)
from enterprise_document_assistant.api.dependencies import (
    get_api_service_runtime,
    get_current_principal,
)
from enterprise_document_assistant.api.runtime import (
    APIServiceRuntime,
    AssistantNotConfigured,
)
from enterprise_document_assistant.core.errors import APIError
from enterprise_document_assistant.models.answer import GroundedAnswer
from enterprise_document_assistant.models.api import QuestionRequest
from enterprise_document_assistant.models.auth import AuthenticatedPrincipal
from enterprise_document_assistant.models.document import TrustedDocumentMetadata
from enterprise_document_assistant.services.llm import (
    LLMServiceError,
    LLMTimeoutError,
)

router = APIRouter(tags=["questions"], route_class=AuthenticatedAPIRoute)


@router.post("/questions", response_model=GroundedAnswer)
async def answer_question(
    payload: QuestionRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    runtime: Annotated[APIServiceRuntime, Depends(get_api_service_runtime)],
) -> GroundedAnswer:
    try:
        services = await runtime.get_assistant_services()
        return await services.answerer.answer(
            payload.question,
            trusted_filter=TrustedDocumentMetadata(
                tenant_id=principal.tenant_id,
                subject_id=principal.subject_id,
            ),
        )
    except AssistantNotConfigured as error:
        raise APIError(
            status_code=503,
            code="answering_not_configured",
            message="Question answering is not configured.",
        ) from error
    except LLMTimeoutError as error:
        raise APIError(
            status_code=504,
            code=error.code,
            message="The answer provider timed out.",
        ) from error
    except LLMServiceError as error:
        raise APIError(
            status_code=502,
            code=error.code,
            message="The answer provider could not complete the request.",
        ) from error
