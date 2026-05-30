"""Clawhub Skill management API routes.

Provides endpoints to upload, list, retrieve, download, delete, and set visibility of skills.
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
    prefix="/api/v1/clawhub/skill",
    tags=["clawhub_skills"],
    dependencies=[Depends(get_current_user)],
)


# ─── Request/Response schemas ───

class UpdateVisibilityRequest(BaseModel):
    """Request body for updating a skill's visibility."""
    visibility: Literal["public", "private"]


class DeleteResponse(BaseModel):
    success: bool = True
    message: str = "Skill deleted successfully"


# ─── Endpoints ───

@router.post("", status_code=201)
async def upload_skill(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    file: UploadFile = None,
    current_user: User = Depends(get_current_user)
):
    """Upload a new skill as a ZIP file.

    Saves the file to disk and persists metadata in SQLite.
    """
    if not file:
        raise HTTPException(status_code=400, detail="File is required")

    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    # Ensure directory exists
    upload_dir = "data/skillhub"
    os.makedirs(upload_dir, exist_ok=True)

    skill_id = str(uuid.uuid4())
    file_path = os.path.join(upload_dir, f"{skill_id}.zip")

    try:
        # Save file asynchronously
        contents = await file.read()
        file_size = len(contents)
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    try:
        skill_record = await repo.create(
            name=name,
            description=description,
            file_path=file_path,
            file_size=file_size,
            visibility="private",
            uploader_id=current_user.id,
            skill_id=skill_id,
        )
    except Exception as e:
        # Clean up file on DB failure
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Failed to create skill record: {str(e)}")

    return {
        "success": True,
        "skill": skill_record
    }


@router.get("")
async def list_skills(
    request: Request,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user)
):
    """List skills visible to the current user (own + public; admin sees all)."""
    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    offset = (page - 1) * page_size
    skills, total = await repo.list_visible(
        user_id=current_user.id,
        role=current_user.role,
        offset=offset,
        limit=page_size
    )

    for s in skills:
        s["can_manage"] = (current_user.role == "admin" or s["uploader_id"] == current_user.id)

    return {
        "success": True,
        "skills": skills,
        "total": total,
        "page": page,
        "page_size": page_size
    }


@router.get("/{skill_id}")
async def get_skill(
    request: Request,
    skill_id: str,
    current_user: User = Depends(get_current_user)
):
    """Retrieve details for a specific skill."""
    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    skill = await repo.get(skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")

    # Access control
    if (
        current_user.role != "admin"
        and skill["uploader_id"] != current_user.id
        and skill["visibility"] != "public"
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    skill["can_manage"] = (current_user.role == "admin" or skill["uploader_id"] == current_user.id)

    return {
        "success": True,
        "skill": skill
    }


@router.get("/{skill_id}/download")
async def download_skill(
    request: Request,
    skill_id: str,
    current_user: User = Depends(get_current_user)
):
    """Download the ZIP file of the skill."""
    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    skill = await repo.get(skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")

    # Access control
    if (
        current_user.role != "admin"
        and skill["uploader_id"] != current_user.id
        and skill["visibility"] != "public"
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    file_path = skill["file_path"]
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Skill file not found on disk")

    return FileResponse(
        path=file_path,
        media_type="application/zip",
        filename=f"{skill['name']}.zip"
    )


@router.delete("/{skill_id}", response_model=DeleteResponse)
async def delete_skill(
    request: Request,
    skill_id: str,
    current_user: User = Depends(get_current_user)
):
    """Delete a skill record and its corresponding file."""
    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    skill = await repo.get(skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")

    # Only owner or admin can delete
    if current_user.role != "admin" and skill["uploader_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Delete file from disk
    file_path = skill["file_path"]
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except Exception as e:
            # log warning but proceed to delete record
            pass

    # Delete DB record
    await repo.delete(skill_id)

    return DeleteResponse()


@router.put("/{skill_id}/visibility")
async def update_visibility(
    request: Request,
    skill_id: str,
    body: UpdateVisibilityRequest,
    current_user: User = Depends(get_current_user)
):
    """Set visibility of a skill (public or private)."""
    repo = request.app.state.clawhub_skill_repo
    if repo is None:
        raise HTTPException(status_code=500, detail="Clawhub skill repository not initialized")

    skill = await repo.get(skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")

    # Only owner or admin can change visibility
    if current_user.role != "admin" and skill["uploader_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")

    updated_skill = await repo.update_visibility(skill_id, body.visibility)
    if updated_skill is None:
         raise HTTPException(status_code=500, detail="Failed to update visibility")

    return {
        "success": True,
        "skill": updated_skill
    }
