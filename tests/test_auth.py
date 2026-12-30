from time import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWKClient

from enterprise_document_assistant.core.auth import (
    InvalidAccessToken,
    OIDCJWTVerifier,
)


@pytest.fixture
def signing_keys() -> tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    return private_key, other_private_key.public_key()


def _token(
    private_key: rsa.RSAPrivateKey,
    **claim_overrides: object,
) -> str:
    claims: dict[str, object] = {
        "iss": "https://identity.example.test/",
        "aud": "enterprise-document-assistant",
        "sub": "user-123",
        "tenant_id": "tenant-456",
        "exp": int(time()) + 60,
    }
    claims.update(claim_overrides)
    return jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def _verifier(
    public_key: rsa.RSAPublicKey,
    monkeypatch: pytest.MonkeyPatch,
) -> OIDCJWTVerifier:
    jwks_client = PyJWKClient("https://identity.example.test/.well-known/jwks.json")
    monkeypatch.setattr(
        jwks_client,
        "get_signing_key_from_jwt",
        lambda _: SimpleNamespace(key=public_key),
    )
    verifier = OIDCJWTVerifier(
        issuer="https://identity.example.test/",
        audience="enterprise-document-assistant",
        jwks_url="https://identity.example.test/.well-known/jwks.json",
        jwks_client=jwks_client,
    )
    return verifier


def test_verifies_signature_and_derives_tenant_and_subject(
    signing_keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, _ = signing_keys
    verifier = _verifier(private_key.public_key(), monkeypatch)
    principal = verifier.verify(_token(private_key))

    assert principal.subject_id == "user-123"
    assert principal.tenant_id == "tenant-456"


@pytest.mark.parametrize(
    "claim_overrides",
    [
        {"iss": "https://attacker.example.test/"},
        {"aud": "another-service"},
        {"exp": int(time()) - 1},
        {"tenant_id": ""},
        {"tenant_id": None},
    ],
)
def test_rejects_invalid_or_incomplete_identity_claims(
    signing_keys,
    monkeypatch: pytest.MonkeyPatch,
    claim_overrides: dict[str, object],
) -> None:
    private_key, _ = signing_keys
    verifier = _verifier(private_key.public_key(), monkeypatch)
    with pytest.raises(InvalidAccessToken):
        verifier.verify(_token(private_key, **claim_overrides))


def test_rejects_token_signed_by_an_untrusted_key(
    signing_keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, untrusted_public_key = signing_keys
    verifier = _verifier(untrusted_public_key, monkeypatch)
    with pytest.raises(InvalidAccessToken):
        verifier.verify(_token(private_key))
