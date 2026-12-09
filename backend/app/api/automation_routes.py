"""Project-scoped AI automation APIs and machine-worker execution endpoints."""
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.security import get_current_user, require_project_access
from app.services import foundry_automations as automation_service

router = APIRouter(tags=["Foundry automations"])


class WorkflowCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    trigger_type: str = Field(default="manual", pattern="^(manual|event|schedule)$")
    trigger_config: dict = Field(default_factory=dict)
    steps: list[dict] = Field(min_length=1, max_length=20)


class WorkflowEnableRequest(BaseModel):
    enabled: bool


class WorkflowPlanRequest(BaseModel):
    prompt: str = Field(min_length=8, max_length=2000)


class WorkerClaimRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_seconds: int = Field(default=120, ge=30, le=600)


class WorkerExecuteRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)


def _require_worker_token(token):
    from app.core.config import FOUNDRY_WORKER_TOKEN
    import secrets
    if not FOUNDRY_WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="Foundry worker API is disabled; configure POLYGEN_FOUNDRY_WORKER_TOKEN")
    if not token or not secrets.compare_digest(token, FOUNDRY_WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid Foundry worker token")


@router.post("/foundry/projects/{project_id}/automations", status_code=201)
def create_project_automation(project_id: str, payload: WorkflowCreateRequest, user=Depends(get_current_user)):
    require_project_access(project_id, user, "editor")
    try:
        return automation_service.create_workflow(
            project_id=project_id,
            created_by=user["id"],
            name=payload.name,
            description=payload.description,
            trigger_type=payload.trigger_type,
            trigger_config=payload.trigger_config,
            steps=payload.steps,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/projects/{project_id}/automations")
def list_project_automations(project_id: str, limit: int = 100, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    try:
        return {"items": automation_service.list_workflows(project_id, limit)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/automations/{workflow_id}")
def get_project_automation(workflow_id: str, user=Depends(get_current_user)):
    workflow = automation_service.get_workflow(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Automation workflow not found")
    require_project_access(workflow["project_id"], user, "viewer")
    return workflow


@router.patch("/foundry/automations/{workflow_id}")
def set_project_automation_enabled(
    workflow_id: str,
    payload: WorkflowEnableRequest,
    user=Depends(get_current_user),
):
    workflow = automation_service.get_workflow(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Automation workflow not found")
    require_project_access(workflow["project_id"], user, "editor")
    updated = automation_service.set_workflow_enabled(workflow_id, workflow["project_id"], payload.enabled)
    return updated


@router.post("/foundry/projects/{project_id}/automations/plan")
def plan_project_automation(project_id: str, payload: WorkflowPlanRequest, user=Depends(get_current_user)):
    require_project_access(project_id, user, "editor")
    try:
        from app.services.automation_planner import propose_workflow
        proposal = propose_workflow(project_id, payload.prompt)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"proposal": proposal, "requires_user_approval": True, "saved": False}


@router.post("/foundry/automations/{workflow_id}/runs", status_code=201)
def start_project_automation(workflow_id: str, user=Depends(get_current_user)):
    workflow = automation_service.get_workflow(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Automation workflow not found")
    require_project_access(workflow["project_id"], user, "editor")
    try:
        return automation_service.queue_manual_run(
            workflow_id, workflow["project_id"], user["id"]
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/foundry/automations/{workflow_id}/runs")
def list_project_automation_runs(workflow_id: str, limit: int = 50, user=Depends(get_current_user)):
    workflow = automation_service.get_workflow(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Automation workflow not found")
    require_project_access(workflow["project_id"], user, "viewer")
    try:
        return {"items": automation_service.list_workflow_runs(workflow_id, workflow["project_id"], limit)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/automation-runs/{run_id}")
def get_project_automation_run(run_id: str, user=Depends(get_current_user)):
    run = automation_service.get_workflow_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Automation run not found")
    require_project_access(run["project_id"], user, "viewer")
    return run


# Machine-to-machine automation worker endpoints.
@router.post("/foundry/workers/automations/runs/claim")
def claim_automation_run(
    payload: WorkerClaimRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_worker_token(worker_token)
    try:
        return automation_service.claim_next_automation_run(payload.worker_id, payload.lease_seconds)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/workers/automations/runs/recover-expired")
def recover_automation_runs(worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token")):
    _require_worker_token(worker_token)
    return automation_service.recover_expired_automation_runs()


@router.post("/foundry/workers/automations/schedules/tick")
def tick_automation_schedules(worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token")):
    _require_worker_token(worker_token)
    return {"queued": automation_service.queue_due_schedules()}


@router.post("/foundry/workers/automations/runs/{run_id}/execute")
def execute_automation_run(
    run_id: str,
    payload: WorkerExecuteRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_worker_token(worker_token)
    try:
        return automation_service.execute_automation_run(run_id, payload.worker_id, payload.lease_token)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
