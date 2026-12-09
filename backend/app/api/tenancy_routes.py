"""Project membership administration endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import get_current_user, require_project_access
from app.services import tenancy
from app.services import auth as auth_service

router = APIRouter(prefix="/foundry/projects", tags=["Project access"])


class ProjectMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    role: str = Field(default="viewer", pattern="^(admin|editor|viewer|owner)$")


@router.get("/{project_id}/members")
def members(project_id: str, user=Depends(get_current_user)):
    require_project_access(project_id, user, "admin")
    return {"items": tenancy.list_project_members(project_id)}


@router.post("/{project_id}/members", status_code=201)
def add_member(project_id: str, payload: ProjectMemberRequest, user=Depends(get_current_user)):
    actor_role = require_project_access(project_id, user, "admin")
    if payload.role == "owner" and actor_role != "owner":
        raise HTTPException(status_code=403, detail="Only a project owner can assign the owner role")
    target = auth_service.get_user_by_email(payload.email)
    if target is None or target.get("status") != "active":
        raise HTTPException(status_code=404, detail="An active account with this email was not found")
    target_role = tenancy.get_project_role(project_id, target["id"])
    if target_role == "owner" and actor_role != "owner":
        raise HTTPException(status_code=403, detail="Only a project owner can change another owner's role")
    try:
        return tenancy.grant_project_role(project_id, target["id"], payload.role)
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{project_id}/members/{member_user_id}")
def remove_member(project_id: str, member_user_id: str, user=Depends(get_current_user)):
    actor_role = require_project_access(project_id, user, "admin")
    target_role = tenancy.get_project_role(project_id, member_user_id)
    if target_role == "owner" and actor_role != "owner":
        raise HTTPException(status_code=403, detail="Only a project owner can remove another owner")
    if not tenancy.remove_project_member(project_id, member_user_id):
        raise HTTPException(status_code=404, detail="Project member not found")
    return {"removed": True}
