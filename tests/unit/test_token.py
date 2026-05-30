"""Unit tests for JWT token creation and verification utilities."""

import time
from unittest.mock import patch
from uuid import uuid4

import pytest

from agent_registry.auth.exceptions import TokenExpired, TokenInvalid
from agent_registry.auth.models import TokenClaims
from agent_registry.auth.token import (
    SECRET_KEY,
    _ALGORITHM,
    _TOKEN_LIFETIME_SECONDS,
    create_token,
    decode_token,
)
from agent_registry.user.models import User


def _make_user(**overrides) -> User:
    """Create a User instance with sensible defaults."""
    defaults = {
        "id": str(uuid4()),
        "username": "testuser",
        "password_hash": "$2b$12$fakehashvalue",
        "role": "operator",
        "token_version": 3,
    }
    defaults.update(overrides)
    return User(**defaults)


class TestCreateToken:
    def test_returns_string(self):
        user = _make_user()
        token = create_token(user)
        assert isinstance(token, str)
        # JWT has 3 dot-separated parts
        assert token.count(".") == 2

    def test_claims_match_user(self):
        user = _make_user(username="alice", role="admin", token_version=5)
        token = create_token(user)
        claims = decode_token(token)

        assert claims.sub == user.id
        assert claims.username == "alice"
        assert claims.role == "admin"
        assert claims.token_version == 5

    def test_exp_minus_iat_equals_86400(self):
        user = _make_user()
        token = create_token(user)
        claims = decode_token(token)

        assert claims.exp - claims.iat == _TOKEN_LIFETIME_SECONDS

    def test_jti_is_unique_per_call(self):
        user = _make_user()
        token1 = create_token(user)
        token2 = create_token(user)
        claims1 = decode_token(token1)
        claims2 = decode_token(token2)

        assert claims1.jti != claims2.jti


class TestDecodeToken:
    def test_valid_token_returns_token_claims(self):
        user = _make_user()
        token = create_token(user)
        claims = decode_token(token)

        assert isinstance(claims, TokenClaims)
        assert claims.sub == user.id

    def test_expired_token_raises_token_expired(self):
        user = _make_user()
        # Create a token that expired 10 seconds ago
        with patch("agent_registry.auth.token.time") as mock_time:
            mock_time.time.return_value = time.time() - 90000  # 25 hours ago
            token = create_token(user)

        with pytest.raises(TokenExpired):
            decode_token(token)

    def test_tampered_token_raises_token_invalid(self):
        user = _make_user()
        token = create_token(user)
        # Tamper with the payload section
        parts = token.split(".")
        parts[1] = parts[1][:-3] + "abc"
        tampered = ".".join(parts)

        with pytest.raises(TokenInvalid):
            decode_token(tampered)

    def test_wrong_secret_raises_token_invalid(self):
        import jwt as pyjwt

        user = _make_user()
        payload = {
            "sub": user.id,
            "username": user.username,
            "role": user.role,
            "token_version": user.token_version,
            "jti": str(uuid4()),
            "iat": int(time.time()),
            "exp": int(time.time()) + 86400,
        }
        token = pyjwt.encode(payload, "wrong-secret", algorithm="HS256")

        with pytest.raises(TokenInvalid):
            decode_token(token)

    def test_malformed_token_raises_token_invalid(self):
        with pytest.raises(TokenInvalid):
            decode_token("not.a.valid.jwt")

    def test_empty_string_raises_token_invalid(self):
        with pytest.raises(TokenInvalid):
            decode_token("")

    def test_missing_claims_raises_token_invalid(self):
        import jwt as pyjwt

        # Token with missing required claims
        payload = {
            "sub": "user-123",
            "iat": int(time.time()),
            "exp": int(time.time()) + 86400,
        }
        token = pyjwt.encode(payload, SECRET_KEY, algorithm="HS256")

        with pytest.raises(TokenInvalid):
            decode_token(token)
