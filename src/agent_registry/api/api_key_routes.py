"""API Key management routes.

Provides endpoints to create, list, delete, and reset API Keys.
All routes explicitly require standard JWT token authentication and reject API Key authentication.
"""

import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from agent_registry.auth.middleware import get_current_user
from agent_registry.user.models import User

router = APIRouter(
    prefix="/api/v1/api-keys",
    tags=["api_keys"],
    dependencies=[Depends(get_current_user)],
)


# ─── Schemas ───

class CreateApiKeyRequest(BaseModel):
    """Request body for creating an API Key."""
    name: str = Field(min_length=1, max_length=100, description="The display name of the API key")


class ApiKeyMasked(BaseModel):
    """Masked API Key for list views."""
    id: str
    name: str
    key_masked: str
    created_at: str
    last_used_at: Optional[str]


class ApiKeyPlain(BaseModel):
    """Plain API Key returned once upon creation or reset."""
    id: str
    name: str
    key_value: str
    created_at: str
    last_used_at: Optional[str]


class ApiKeyListResponse(BaseModel):
    success: bool = True
    keys: list[ApiKeyMasked]


class ApiKeyResponse(BaseModel):
    success: bool = True
    key: ApiKeyPlain


class DeleteResponse(BaseModel):
    success: bool = True
    message: str = "API Key deleted successfully"


# ─── Helper Functions ───

def _require_token_auth(request: Request) -> None:
    """Enforce Requirement 5: API Key management routes only support Token authentication."""
    if getattr(request.state, "is_api_key_auth", False):
        raise HTTPException(
            status_code=403,
            detail="API Key management endpoints only support Token authentication"
        )


def _mask_api_key(api_key: str) -> str:
    """Helper to mask key, displaying first 8 and last 8 digits, e.g. api-ar-xxxx...yyyy."""
    if len(api_key) <= 16:
        return api_key
    return f"{api_key[:8]}...{api_key[-8:]}"


# ─── Endpoints ───

@router.get("", response_model=ApiKeyListResponse)
async def list_api_keys(request: Request, current_user: User = Depends(get_current_user)):
    """List all API keys belonging to the logged-in user. API keys are returned masked."""
    _require_token_auth(request)
    
    api_key_repo = request.app.state.api_key_repo
    if api_key_repo is None:
        raise HTTPException(status_code=500, detail="API Key repository not initialized")

    records = await api_key_repo.list_by_user(current_user.id)
    masked_keys = [
        ApiKeyMasked(
            id=r["id"],
            name=r["name"],
            key_masked=_mask_api_key(r["key_value"]),
            created_at=r["created_at"],
            last_used_at=r.get("last_used_at"),
        )
        for r in records
    ]
    return ApiKeyListResponse(keys=masked_keys)


@router.post("", response_model=ApiKeyResponse, status_code=201)
async def create_api_key(
    request: Request,
    body: CreateApiKeyRequest,
    current_user: User = Depends(get_current_user)
):
    """Create a new API Key for the logged-in user. Returns the full plaintext key once."""
    _require_token_auth(request)

    api_key_repo = request.app.state.api_key_repo
    auth_cache = request.app.state.auth_cache
    if api_key_repo is None or auth_cache is None:
        raise HTTPException(status_code=500, detail="Required system components not initialized")

    # Generate a unique 64-character API key
    # api-ar- prefix has length 7, secrets.token_hex(29)[:57] has length 57, total is exactly 64.
    prefix = "api-ar-"
    random_part = secrets.token_hex(29)[:57]
    api_key_value = prefix + random_part

    # Persist in SQLite database
    record = await api_key_repo.create(body.name, current_user.id, api_key_value)
    
    # Update memory cache O(1) maps
    await auth_cache.add_api_key(api_key_value, current_user.id)

    return ApiKeyResponse(
        key=ApiKeyPlain(
            id=record["id"],
            name=record["name"],
            key_value=record["key_value"],
            created_at=record["created_at"],
            last_used_at=record.get("last_used_at"),
        )
    )


@router.delete("/{key_id}", response_model=DeleteResponse)
async def delete_api_key(
    request: Request,
    key_id: str,
    current_user: User = Depends(get_current_user)
):
    """Delete an API Key for the logged-in user."""
    _require_token_auth(request)

    api_key_repo = request.app.state.api_key_repo
    auth_cache = request.app.state.auth_cache
    if api_key_repo is None or auth_cache is None:
        raise HTTPException(status_code=500, detail="Required system components not initialized")

    # Query key records to retrieve full key_value (needed for cache eviction)
    records = await api_key_repo.list_by_user(current_user.id)
    target_record = next((r for r in records if r["id"] == key_id), None)
    if target_record is None:
        raise HTTPException(status_code=404, detail="API Key not found")

    # Delete from SQLite DB
    await api_key_repo.delete(key_id, current_user.id)
    
    # Evict from memory cache O(1) map
    await auth_cache.remove_api_key(target_record["key_value"])

    return DeleteResponse()


@router.post("/{key_id}/reset", response_model=ApiKeyResponse)
async def reset_api_key(
    request: Request,
    key_id: str,
    current_user: User = Depends(get_current_user)
):
    """Reset the value of an API Key. Returns the new full plaintext key once."""
    _require_token_auth(request)

    api_key_repo = request.app.state.api_key_repo
    auth_cache = request.app.state.auth_cache
    if api_key_repo is None or auth_cache is None:
        raise HTTPException(status_code=500, detail="Required system components not initialized")

    # Query key records to retrieve full key_value (needed for cache eviction of old key)
    records = await api_key_repo.list_by_user(current_user.id)
    target_record = next((r for r in records if r["id"] == key_id), None)
    if target_record is None:
        raise HTTPException(status_code=404, detail="API Key not found")

    # Generate new unique 64-character API key
    prefix = "api-ar-"
    random_part = secrets.token_hex(29)[:57]
    new_api_key_value = prefix + random_part

    # Update in SQLite DB
    record = await api_key_repo.reset(key_id, current_user.id, new_api_key_value)
    if record is None:
        raise HTTPException(status_code=500, detail="Failed to reset API key in database")

    # Evict old key from memory cache and add new key
    await auth_cache.remove_api_key(target_record["key_value"])
    await auth_cache.add_api_key(new_api_key_value, current_user.id)

    return ApiKeyResponse(
        key=ApiKeyPlain(
            id=record["id"],
            name=record["name"],
            key_value=record["key_value"],
            created_at=record["created_at"],
            last_used_at=record.get("last_used_at"),
        )
    )
