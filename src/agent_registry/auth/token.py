"""JWT token creation and verification utilities.

Uses HMAC-SHA256 signing with a configurable secret key (from environment
variable AUTH_SECRET_KEY or a development fallback).
"""

import os
import time
from uuid import uuid4

import jwt

from agent_registry.auth.exceptions import TokenExpired, TokenInvalid
from agent_registry.auth.models import TokenClaims
from agent_registry.user.models import User

# Configurable secret key: prefer environment variable, fall back for development.
SECRET_KEY: str = os.environ.get(
    "AUTH_SECRET_KEY", "dev-insecure-secret-key-change-in-production"
)

_ALGORITHM = "HS256"
_TOKEN_LIFETIME_SECONDS = 86400  # 24 hours


def create_token(user: User) -> str:
    """Create a signed JWT for the given user.

    Claims included:
        sub         — user.id
        username    — user.username
        role        — user.role
        token_version — user.token_version
        jti         — unique UUID for this token
        iat         — issued-at unix timestamp
        exp         — expiration unix timestamp (iat + 86400)
    """
    now = int(time.time())
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "token_version": user.token_version,
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + _TOKEN_LIFETIME_SECONDS,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=_ALGORITHM)


def decode_token(token: str) -> TokenClaims:
    """Decode and verify a JWT, returning structured TokenClaims.

    Raises:
        TokenExpired — if the token has passed its exp time.
        TokenInvalid — if the signature is wrong or the token is malformed.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[_ALGORITHM])
        return TokenClaims(
            sub=payload["sub"],
            username=payload["username"],
            role=payload["role"],
            token_version=payload["token_version"],
            jti=payload["jti"],
            iat=payload["iat"],
            exp=payload["exp"],
        )
    except jwt.ExpiredSignatureError:
        raise TokenExpired()
    except (jwt.InvalidTokenError, KeyError):
        raise TokenInvalid()
