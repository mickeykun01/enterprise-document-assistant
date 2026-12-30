from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from enterprise_document_assistant.api.runtime import APIServiceRuntime
from enterprise_document_assistant.core.auth import (
    AuthenticationProviderUnavailable,
    InvalidAccessToken,
    OIDCJWTVerifier,
)
from enterprise_document_assistant.core.errors import APIError
from enterprise_document_assistant.models.auth import AuthenticatedPrincipal

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_principal(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> AuthenticatedPrincipal:
    principal = getattr(request.state, "authenticated_principal", None)
    if isinstance(principal, AuthenticatedPrincipal):
        return principal

    if credentials is None:
        raise APIError(
            status_code=401,
            code="authentication_required",
            message="A valid Bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    verifier: OIDCJWTVerifier | None = request.app.state.token_verifier
    if verifier is None:
        raise APIError(
            status_code=503,
            code="authentication_unavailable",
            message="Authentication is not configured.",
        )

    try:
        return verifier.verify(credentials.credentials)
    except InvalidAccessToken as error:
        raise APIError(
            status_code=401,
            code="invalid_token",
            message="The Bearer token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except AuthenticationProviderUnavailable as error:
        raise APIError(
            status_code=503,
            code="authentication_unavailable",
            message="The identity provider is temporarily unavailable.",
        ) from error


async def get_api_service_runtime(request: Request) -> APIServiceRuntime:
    return request.app.state.api_service_runtime
