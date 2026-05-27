"""User domain models and Pydantic v2 schemas.

Defines the core user entity and its public/create/update/filter projections
for use across the auth, user management, and API layers.
"""

from datetime import UTC, datetime
from typing import Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


Role = Literal["admin", "operator", "viewer"]
ApprovalStatus = Literal["pending", "approved", "rejected"]
AccountStatus = Literal["active", "suspended"]


class User(BaseModel):
    """Full internal user record including password hash."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    username: str = Field(min_length=1, max_length=64)
    password_hash: str = Field(max_length=255)
    role: Role
    approval_status: ApprovalStatus = "approved"
    account_status: AccountStatus = "active"
    token_version: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UserPublic(BaseModel):
    """User record without sensitive fields (password_hash, token_version)."""

    id: str
    username: str
    role: Role
    approval_status: ApprovalStatus
    account_status: AccountStatus
    created_at: datetime
    updated_at: datetime
    is_online: Optional[bool] = None


class UserCreate(BaseModel):
    """Schema for creating a new user in the repository layer."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    username: str = Field(min_length=1, max_length=64)
    password_hash: str = Field(max_length=255)
    role: Role = "viewer"
    approval_status: ApprovalStatus = "approved"
    account_status: AccountStatus = "active"
    token_version: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UserUpdate(BaseModel):
    """Schema for partial user updates. Only set fields are applied."""

    username: Optional[str] = Field(default=None, min_length=1, max_length=64)
    password_hash: Optional[str] = Field(default=None, max_length=255)
    role: Optional[Role] = None
    approval_status: Optional[ApprovalStatus] = None
    account_status: Optional[AccountStatus] = None
    token_version: Optional[int] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UserFilter(BaseModel):
    """Filter criteria for listing users."""

    role: Optional[Role] = None
    approval_status: Optional[ApprovalStatus] = None
    account_status: Optional[AccountStatus] = None
