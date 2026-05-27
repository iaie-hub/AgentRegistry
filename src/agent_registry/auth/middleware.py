"""JWT authentication middleware implemented as a FastAPI dependency.

Provides the `get_current_user` dependency that:
1. Skips authentication for public endpoints
2. Extracts and validates the Bearer token from the Authorization header
3. Checks the token against the active token repository (sliding window)
4. Verifies token_version against the database
5. Confirms the user account is active
6. Returns the authenticated User or raises HTTP 401

All 401 responses use a generic error format to prevent information leakage.
"""

from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent_registry.auth.exceptions import TokenExpired, TokenInvalid
from agent_registry.auth.models import TokenClaims
from agent_registry.auth.token import decode_token
from agent_registry.user.models import User

# Public endpoints that do not require authentication.
PUBLIC_ENDPOINTS: set[str] = {
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/init-status",
    "/api/v1/auth/init",
}

# Reusable 401 response — intentionally generic to avoid detail leakage.
_AUTH_REQUIRED_RESPONSE = {
    "success": False,
    "error": "Authentication required",
    "code": "TOKEN_INVALID",
}

# Optional bearer scheme so FastAPI doesn't auto-return 403 for missing header.
_bearer_scheme = HTTPBearer(auto_error=False)


def _raise_401() -> None:
    """Raise a generic 401 HTTPException."""
    raise HTTPException(status_code=401, detail=_AUTH_REQUIRED_RESPONSE)


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Optional[User]:
    """FastAPI dependency that authenticates the current request.

    For public endpoints, returns None without performing any checks.
    For protected endpoints, validates the JWT and returns the authenticated User.

    Raises:
        HTTPException(401): For any authentication failure (missing token,
            expired, invalid signature, revoked, version mismatch, or
            inactive account).
    """
    # 1. Skip authentication for public endpoints.
    if request.url.path in PUBLIC_ENDPOINTS:
        return None

    async def _handle_missing_token():
        user_repo = request.app.state.user_repo
        if user_repo is not None:
            count = await user_repo.count()
            if count == 0:
                raise HTTPException(
                    status_code=401,
                    detail={
                        "success": False,
                        "error": "System uninitialized",
                        "code": "UNINITIALIZED",
                    },
                )
        _raise_401()

    # 2. Extract Bearer token from Authorization header.
    if credentials is None:
        await _handle_missing_token()
        return None  # unreachable, satisfies type checker

    token = credentials.credentials
    if not token:
        await _handle_missing_token()

    # 3. Verify JWT signature and expiration.
    try:
        claims: TokenClaims = decode_token(token)
    except (TokenExpired, TokenInvalid):
        _raise_401()
        return None  # unreachable

    # 4. Check jti against active tokens and refresh sliding window.
    active_token_repo = request.app.state.active_token_repo
    if active_token_repo is not None:
        is_active = await active_token_repo.touch_and_validate(claims.jti)
        if not is_active:
            _raise_401()

    # 5. Query user from DB and verify token_version.
    user_repo = request.app.state.user_repo
    if user_repo is None:
        _raise_401()
        return None  # unreachable

    user: Optional[User] = await user_repo.get_by_id(claims.sub)
    if user is None:
        _raise_401()
        return None  # unreachable

    # 6. Reject if token.token_version < user.token_version.
    if claims.token_version < user.token_version:
        _raise_401()

    # 7. Check user account_status is active.
    if user.account_status != "active":
        _raise_401()

    # 8. Inject current_user into request state.
    request.state.current_user = user
    return user
