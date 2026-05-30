"""Authentication API routes.

Provides public and authenticated endpoints for:
- System initialization status check
- Admin account initialization (one-time)
- User login
- User self-registration
- User logout (authenticated)
- Password change (authenticated, stub for task 7.1)

All responses follow the unified format:
- Success: {"success": true, ...additional_data}
- Error: handled by global exception handlers (AuthError/UserError)
"""

from fastapi import APIRouter, Depends, Request

from agent_registry.auth.middleware import get_current_user
from agent_registry.auth.models import (
    ChangePasswordRequest,
    InitRequest,
    LoginRequest,
    RegisterRequest,
)
from agent_registry.auth.service import AuthService
from agent_registry.user.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _get_auth_service(request: Request) -> AuthService:
    """Build an AuthService from app.state repositories."""
    return AuthService(
        user_repository=request.app.state.user_repo,
        active_token_repository=request.app.state.active_token_repo,
        audit_repository=request.app.state.audit_repo,
    )


def _get_client_ip(request: Request) -> str | None:
    """Extract client IP from request."""
    if request.client:
        return request.client.host
    return None


@router.get("/init-status")
async def get_init_status(request: Request):
    """Check if the system has been initialized (at least one user exists).

    This is a public endpoint — no authentication required.
    """
    service = _get_auth_service(request)
    initialized = await service.check_init_status()
    return {"initialized": initialized}


@router.post("/init")
async def initialize_admin(request: Request, body: InitRequest):
    """Initialize the system by creating the first admin account.

    This is a public, one-time endpoint. Once an admin account exists,
    subsequent calls will be rejected with INIT_ALREADY_DONE.
    """
    service = _get_auth_service(request)
    source_ip = _get_client_ip(request)
    await service.initialize_admin(
        password=body.password,
        confirm_password=body.confirm_password,
        source_ip=source_ip,
    )
    return {"success": True}


@router.post("/login")
async def login(request: Request, body: LoginRequest):
    """Authenticate a user and return a JWT token.

    This is a public endpoint. Returns a generic error for both
    username-not-found and password-mismatch to prevent user enumeration.
    """
    service = _get_auth_service(request)
    source_ip = _get_client_ip(request)
    token = await service.login(
        username=body.username,
        password=body.password,
        source_ip=source_ip,
    )
    return {"success": True, "token": token}


@router.post("/register")
async def register(request: Request, body: RegisterRequest):
    """Register a new user account (self-service).

    Creates a user with role=viewer, approval_status=pending.
    The user cannot login until an admin approves their account.
    """
    service = _get_auth_service(request)
    source_ip = _get_client_ip(request)
    await service.register(
        username=body.username,
        password=body.password,
        confirm_password=body.confirm_password,
        source_ip=source_ip,
    )
    return {"success": True, "message": "注册成功，请等待管理员审核"}


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """Logout the current user by adding their token to the blocklist.

    This is an authenticated endpoint — requires a valid JWT.
    """
    from agent_registry.auth.token import decode_token

    # Re-extract the token to get claims (including jti)
    auth_header = request.headers.get("authorization", "")
    token_str = auth_header.replace("Bearer ", "").replace("bearer ", "")
    claims = decode_token(token_str)

    service = _get_auth_service(request)
    source_ip = _get_client_ip(request)
    await service.logout(token_claims=claims, source_ip=source_ip)
    return {"success": True}


@router.post("/change-password")
async def change_password(
    request: Request,
    body: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
):
    """Change the current user's password.

    This is an authenticated endpoint. Validates the current password,
    then updates to the new password and invalidates all existing tokens.
    """
    service = _get_auth_service(request)
    source_ip = _get_client_ip(request)

    await service.change_password(
        user_id=current_user.id,
        current_password=body.current_password,
        new_password=body.new_password,
        confirm_new_password=body.confirm_new_password,
        source_ip=source_ip,
    )
    return {"success": True}
