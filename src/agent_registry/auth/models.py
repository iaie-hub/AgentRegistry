"""Authentication domain models and request/response schemas.

Defines JWT token claims structure and request schemas for login,
registration, password change, and system initialization endpoints.
"""

from pydantic import BaseModel, Field


class TokenClaims(BaseModel):
    """JWT token claims structure."""

    sub: str  # user_id
    username: str
    role: str
    token_version: int
    jti: str  # JWT ID (UUID)
    iat: int  # issued at (unix timestamp)
    exp: int  # expiration (unix timestamp)


class LoginRequest(BaseModel):
    """Request schema for user login."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    """Request schema for user self-registration."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=32)
    confirm_password: str = Field(min_length=8, max_length=32)


class ChangePasswordRequest(BaseModel):
    """Request schema for changing own password."""

    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=32)
    confirm_new_password: str = Field(min_length=8, max_length=32)


class InitRequest(BaseModel):
    """Request schema for initial admin account setup."""

    password: str = Field(min_length=8, max_length=32)
    confirm_password: str = Field(min_length=8, max_length=32)
