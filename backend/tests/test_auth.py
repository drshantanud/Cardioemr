"""Token verification, without a database: the standard `aud` check and the
Amazon Cognito access-token check (client_id + token_use, no aud)."""
from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth import TokenVerifier
from app.errors import Problem

ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TEST"
CLIENT = "app-client-1"


class _Jwks:
    def __init__(self, key):
        self._key = key

    def get_signing_key_from_jwt(self, _token):
        return type("K", (), {"key": self._key})()


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _token(key, **claims) -> str:
    now = int(time.time())
    base = {"iss": ISSUER, "sub": "user-1", "iat": now, "exp": now + 300}
    base.update(claims)
    return jwt.encode({k: v for k, v in base.items() if v is not None}, key, algorithm="RS256")


def _cognito(key):
    return TokenVerifier(ISSUER, "cardioemr-api", jwk_client=_Jwks(key.public_key()), client_id=CLIENT)


def test_cognito_access_token_accepted(key):
    assert _cognito(key).subject(_token(key, client_id=CLIENT, token_use="access")) == "user-1"


@pytest.mark.parametrize("claims", [
    {"client_id": "other-client", "token_use": "access"},           # another app client of the pool
    {"aud": CLIENT, "token_use": "id"},                             # Cognito ID token
    {"client_id": CLIENT, "token_use": "id"},
    {"client_id": CLIENT},                                          # no token_use
    {"token_use": "access"},                                        # no client_id
    {"client_id": CLIENT, "token_use": "access", "iss": "https://cognito-idp.ap-south-1.amazonaws.com/other"},
    {"client_id": CLIENT, "token_use": "access", "exp": int(time.time()) - 60},
])
def test_cognito_rejects(key, claims):
    with pytest.raises(Problem) as e:
        _cognito(key).subject(_token(key, **claims))
    assert e.value.status == 401


def test_cognito_rejects_wrong_signature(key):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(Problem):
        _cognito(key).subject(_token(other, client_id=CLIENT, token_use="access"))


def test_audience_mode_unchanged(key):
    v = TokenVerifier(ISSUER, "cardioemr-api", jwk_client=_Jwks(key.public_key()))
    assert v.subject(_token(key, aud="cardioemr-api")) == "user-1"
    with pytest.raises(Problem):
        v.subject(_token(key, client_id=CLIENT, token_use="access"))   # no aud: refused without client_id set
    with pytest.raises(Problem):
        v.subject(_token(key, aud="something-else"))
