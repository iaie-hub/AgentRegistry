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

    First checks if a valid JWT token is provided. If not (or if invalid),
    checks for a valid API Key.

    Raises:
        HTTPException(401): For any authentication failure.
    """
    # Default state for API Key auth
    request.state.is_api_key_auth = False

    # 1. Skip authentication for public endpoints.
    if request.url.path in PUBLIC_ENDPOINTS:
        return None

    # Check for API Key in X-API-Key header
    api_key_header = request.headers.get("x-api-key")
    bearer_token = credentials.credentials if credentials else None

    # Determine if it's an API Key or JWT Token
    potential_api_key = None
    potential_jwt = None

    if bearer_token:
        if bearer_token.startswith("api-ar-"):
            potential_api_key = bearer_token
        else:
            potential_jwt = bearer_token
    elif api_key_header:
        potential_api_key = api_key_header

    # If both are missing, handle system initialization or raise 401
    if not potential_jwt and not potential_api_key:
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
        await _handle_missing_token()
        return None  # unreachable, satisfies type checker

    # ─── First: Try JWT Validation if a potential JWT exists ───
    if potential_jwt:
        try:
            claims: TokenClaims = decode_token(potential_jwt)
            
            # Verify jti is active (sliding window) via unified AuthCache
            auth_cache = request.app.state.auth_cache
            if auth_cache is not None:
                # 30 minutes default sliding window
                is_active = await auth_cache.validate_and_touch_token(claims.jti)
                if not is_active:
                    _raise_401()
            else:
                # Fallback to sqlite if auth_cache is not available (e.g. testing)
                active_token_repo = request.app.state.active_token_repo
                if active_token_repo is not None:
                    is_active = await active_token_repo.touch_and_validate(claims.jti)
                    if not is_active:
                        _raise_401()

            # Query user from DB and verify token_version
            user_repo = request.app.state.user_repo
            if user_repo is None:
                _raise_401()
                return None

            user = await user_repo.get_by_id(claims.sub)
            if user is None:
                _raise_401()
                return None

            if claims.token_version < user.token_version:
                _raise_401()

            if user.account_status != "active":
                _raise_401()

            request.state.current_user = user
            request.state.is_api_key_auth = False
            return user

        except (TokenExpired, TokenInvalid):
            # If JWT validation fails, fall back to API Key if present
            if not potential_api_key:
                _raise_401()
                return None

    # ─── Second: Try API Key Validation if potential_api_key exists ───
    if potential_api_key:
        auth_cache = request.app.state.auth_cache
        user_id = None
        
        if auth_cache is not None:
            user_id = await auth_cache.validate_api_key(potential_api_key)
        else:
            # Fallback to repo if cache is not initialized
            api_key_repo = request.app.state.api_key_repo
            if api_key_repo is not None:
                key_record = await api_key_repo.get_by_key(potential_api_key)
                if key_record:
                    user_id = key_record["user_id"]

        if user_id is None:
            _raise_401()
            return None

        # Fetch active user from database
        user_repo = request.app.state.user_repo
        if user_repo is None:
            _raise_401()
            return None

        user = await user_repo.get_by_id(user_id)
        if user is None or user.account_status != "active" or user.approval_status != "approved":
            _raise_401()
            return None

        # Asynchronously touch the API key's last_used_at timestamp
        api_key_repo = request.app.state.api_key_repo
        if api_key_repo is not None:
            import asyncio
            asyncio.create_task(api_key_repo.touch_key(potential_api_key))

        request.state.current_user = user
        request.state.is_api_key_auth = True
        return user

    _raise_401()
    return None
