from typing import Final

import jwt
from jwt import PyJWKClient
from jwt.exceptions import (
    InvalidTokenError,
    PyJWKClientConnectionError,
    PyJWKClientError,
)

from enterprise_document_assistant.models.auth import AuthenticatedPrincipal

ALLOWED_ALGORITHMS: Final[tuple[str, ...]] = ("RS256", "ES256")
JWKS_TIMEOUT_SECONDS: Final[float] = 5.0
JWKS_CACHE_SECONDS: Final[int] = 300
MAX_ACCESS_TOKEN_LENGTH: Final[int] = 16_384


class InvalidAccessToken(Exception):
    pass


class AuthenticationProviderUnavailable(Exception):
    pass


class OIDCJWTVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_url: str,
        tenant_claim: str = "tenant_id",
        jwks_client: PyJWKClient | None = None,
    ) -> None:
        if not issuer.strip() or not audience.strip() or not jwks_url.strip():
            raise ValueError("OIDC issuer, audience, and JWKS URL are required.")
        if not tenant_claim.strip():
            raise ValueError("tenant_claim must not be empty.")

        self._issuer = issuer
        self._audience = audience
        self._tenant_claim = tenant_claim
        self._jwks_client = jwks_client or PyJWKClient(
            jwks_url,
            cache_jwk_set=True,
            lifespan=JWKS_CACHE_SECONDS,
            timeout=JWKS_TIMEOUT_SECONDS,
        )

    def check_jwks(self) -> None:
        try:
            if not self._jwks_client.get_signing_keys():
                raise AuthenticationProviderUnavailable(
                    "The identity provider published no signing keys."
                )
        except PyJWKClientError as error:
            raise AuthenticationProviderUnavailable(
                "The identity provider signing keys are unavailable."
            ) from error

    def verify(self, token: str) -> AuthenticatedPrincipal:
        if not token or len(token) > MAX_ACCESS_TOKEN_LENGTH:
            raise InvalidAccessToken("The bearer token has an invalid size.")

        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(ALLOWED_ALGORITHMS),
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except PyJWKClientConnectionError as error:
            raise AuthenticationProviderUnavailable(
                "The identity provider signing keys are unavailable."
            ) from error
        except (InvalidTokenError, PyJWKClientError) as error:
            raise InvalidAccessToken("The bearer token is invalid.") from error

        subject_id = claims.get("sub")
        tenant_id = claims.get(self._tenant_claim)
        if (
            not isinstance(subject_id, str)
            or not subject_id.strip()
            or subject_id != subject_id.strip()
            or not isinstance(tenant_id, str)
            or not tenant_id.strip()
            or tenant_id != tenant_id.strip()
        ):
            raise InvalidAccessToken(
                "The bearer token is missing required identity claims."
            )

        return AuthenticatedPrincipal(
            subject_id=subject_id,
            tenant_id=tenant_id,
        )
