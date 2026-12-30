import logging
from typing import Literal, NoReturn

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from enterprise_document_assistant.api.runtime import QdrantUnavailable
from enterprise_document_assistant.core.auth import (
    AuthenticationProviderUnavailable,
)
from enterprise_document_assistant.core.errors import APIError

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class ReadinessResponse(BaseModel):
    status: Literal["ready"]


router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=request.app.state.settings.app_name,
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness(request: Request) -> ReadinessResponse:
    settings = request.app.state.settings
    verifier = request.app.state.token_verifier
    if verifier is None:
        _not_ready("authentication")
    if not settings.llm_is_configured:
        _not_ready("answering_configuration")

    try:
        await run_in_threadpool(verifier.check_jwks)
    except AuthenticationProviderUnavailable as error:
        logger.warning(
            "readiness_check_failed",
            extra={
                "dependency": "identity_provider",
                "error_type": type(error).__name__,
            },
        )
        raise APIError(
            status_code=503,
            code="not_ready",
            message="Required services are not ready.",
        ) from error

    try:
        await request.app.state.api_service_runtime.check_qdrant()
    except QdrantUnavailable as error:
        logger.warning(
            "readiness_check_failed",
            extra={
                "dependency": "qdrant",
                "error_type": error.error_type,
            },
        )
        raise APIError(
            status_code=503,
            code="not_ready",
            message="Required services are not ready.",
        ) from error

    return ReadinessResponse(status="ready")


def _not_ready(dependency: str) -> NoReturn:
    logger.warning(
        "readiness_check_failed",
        extra={"dependency": dependency},
    )
    raise APIError(
        status_code=503,
        code="not_ready",
        message="Required services are not ready.",
    )
