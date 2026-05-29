"""Clawhub Agent management API routes.

Provides endpoints to upload, list, retrieve, download, delete, and set visibility of agents.
All routes require standard user authentication.
"""

import os
import uuid
from typing import Optional, Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent_registry.auth.middleware import get_current_user
from agent_registry.user.models import User

router = APIRouter(
    prefix="/api/v1/clawhub/agent",
    tags=["clawhub_agents"],
    dependencies=[Depends(get_current_user)],
)


# ─── Request/Response schemas ───

class UpdateVisibilityRequest(BaseModel):
    """Request body for updating an agent's visibility."""
    visibility: Literal["public", "private"]


class DeleteResponse(BaseModel):
    success: bool = True
    message: str = "Agent deleted successfully"


# ─── Endpoints ───

@router.post("", status_code=201)
async def upload_agent(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    file: UploadFile = None,
    current_user: User = Depends(get_current_user)
):
    """Upload a new agent as a ZIP file.

    Saves the file to disk and persists metadata in SQLite.
    """
    if not file:
        raise HTTPException(status_code=400, detail="File is required")

    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    # Ensure directory exists
    upload_dir = "data/agenthub"
    os.makedirs(upload_dir, exist_ok=True)

    agent_id = str(uuid.uuid4())
    file_path = os.path.join(upload_dir, f"{agent_id}.zip")

    try:
        # Save file asynchronously
        contents = await file.read()
        file_size = len(contents)
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    try:
        agent_record = await repo.create(
            name=name,
            description=description,
            file_path=file_path,
            file_size=file_size,
            visibility="private",
            uploader_id=current_user.id,
            agent_id=agent_id,
        )
    except Exception as e:
        # Clean up file on DB failure
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Failed to create agent record: {str(e)}")

    return {
        "success": True,
        "agent": agent_record
    }


@router.get("")
async def list_agents(
    request: Request,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user)
):
    """List agents visible to the current user (own + public; admin sees all)."""
    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    offset = (page - 1) * page_size
    agents, total = await repo.list_visible(
        user_id=current_user.id,
        role=current_user.role,
        offset=offset,
        limit=page_size
    )

    for a in agents:
        a["can_manage"] = (current_user.role == "admin" or a["uploader_id"] == current_user.id)

    return {
        "success": True,
        "agents": agents,
        "total": total,
        "page": page,
        "page_size": page_size
    }


@router.get("/{agent_id}")
async def get_agent(
    request: Request,
    agent_id: str,
    current_user: User = Depends(get_current_user)
):
    """Retrieve details for a specific agent."""
    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    agent = await repo.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Access control
    if (
        current_user.role != "admin"
        and agent["uploader_id"] != current_user.id
        and agent["visibility"] != "public"
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    agent["can_manage"] = (current_user.role == "admin" or agent["uploader_id"] == current_user.id)

    return {
        "success": True,
        "agent": agent
    }


@router.get("/{agent_id}/download")
async def download_agent(
    request: Request,
    agent_id: str,
    current_user: User = Depends(get_current_user)
):
    """Download the ZIP file of the agent."""
    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    agent = await repo.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Access control
    if (
        current_user.role != "admin"
        and agent["uploader_id"] != current_user.id
        and agent["visibility"] != "public"
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    file_path = agent["file_path"]
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Agent file not found on disk")

    return FileResponse(
        path=file_path,
        media_type="application/zip",
        filename=f"{agent['name']}.zip"
    )


@router.delete("/{agent_id}", response_model=DeleteResponse)
async def delete_agent(
    request: Request,
    agent_id: str,
    current_user: User = Depends(get_current_user)
):
    """Delete an agent record and its corresponding file."""
    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    agent = await repo.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Only owner or admin can delete
    if current_user.role != "admin" and agent["uploader_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Delete file from disk
    file_path = agent["file_path"]
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except Exception as e:
            # log warning but proceed to delete record
            pass

    # Delete DB record
    await repo.delete(agent_id)

    return DeleteResponse()


@router.put("/{agent_id}/visibility")
async def update_visibility(
    request: Request,
    agent_id: str,
    body: UpdateVisibilityRequest,
    current_user: User = Depends(get_current_user)
):
    """Set visibility of an agent (public or private)."""
    repo = request.app.state.clawhub_agent_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub agent repository not initialized")

    agent = await repo.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Only owner or admin can change visibility
    if current_user.role != "admin" and agent["uploader_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")

    updated_agent = await repo.update_visibility(agent_id, body.visibility)
    if updated_agent is None:
         raise HTTPException(status_code=500, detail="Failed to update visibility")

    return {
        "success": True,
        "agent": updated_agent
    }
