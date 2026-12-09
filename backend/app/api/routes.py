from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pathlib import Path
from pydantic import BaseModel, Field
from app.core.config import FOUNDRY_WORKER_TOKEN, GENERATION_PROVIDER, HF_SPACE_ID, R2_BUCKET, R2_ACCESS_KEY_ID
from app.services.jobs import create_job, get_job, list_jobs
from app.services.assets import list_assets
from app.services.orchestrator import run_generation, run_image_generation
from app.services.image_validation import (
    MAX_IMAGE_BYTES,
    ImageValidationError,
    safe_upload_filename,
    save_temp_image,
    validate_image_bytes,
)
from app.services.storage import get_asset_path, create_presigned_download
import secrets
import logging

router = APIRouter()
class JobRequest(BaseModel):
    prompt: str = Field(min_length=8, max_length=1200)

@router.get("/health")
def health():
    return {"status": "healthy", "service": "polygen-api", "version": "0.2.0"}

@router.get("/providers")
def providers():
    return {"active_provider": GENERATION_PROVIDER, "gpu_space_configured": bool(HF_SPACE_ID),
            "asset_storage": "cloudflare_r2" if R2_ACCESS_KEY_ID else "local",
            "r2_bucket": R2_BUCKET if R2_ACCESS_KEY_ID else None,
            "note": "Hugging Face ZeroGPU has daily quotas; availability is not guaranteed."}

@router.post("/jobs", status_code=202)
def submit_job(payload: JobRequest, background_tasks: BackgroundTasks):
    job = create_job(payload.prompt, GENERATION_PROVIDER)
    background_tasks.add_task(run_generation, job["id"], payload.prompt)
    return {**job, "message": "Generation queued. Cloud inference will start if the configured GPU Space is available."}

@router.post("/jobs/image", status_code=202)
async def submit_image_job(background_tasks: BackgroundTasks, image: UploadFile = File(...)):
    try:
        data = await image.read(MAX_IMAGE_BYTES + 1)
    finally:
        await image.close()

    try:
        content_type, suffix = validate_image_bytes(data)
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    original_name = safe_upload_filename(image.filename)
    temp_path = None
    try:
        temp_path = save_temp_image(data, suffix)
        job = create_job(
            f"Image: {original_name}",
            GENERATION_PROVIDER,
            input_type="image",
            image_filename=original_name,
            image_content_type=content_type,
            image_size_bytes=len(data),
        )
        background_tasks.add_task(run_image_generation, job["id"], str(temp_path), original_name)
        temp_path = None
        return {**job, "message": "Image accepted. Image-to-3D generation will start if the configured GPU Space is available."}
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

@router.get("/jobs")
def get_jobs():
    return {"items": list_jobs()}

@router.get("/jobs/{job_id}")
def get_job_status(job_id: str):
    job = get_job(job_id)
    if not job: raise HTTPException(status_code=404, detail="Job not found")
    return job

@router.get("/assets")
def get_assets():
    return {"items": list_assets()}

@router.get("/assets/{asset_id}/download")
def download_asset(asset_id: str):
    asset = next((a for a in list_assets() if a["id"] == asset_id), None)
    if not asset: raise HTTPException(status_code=404, detail="Asset not found")
    if asset.get("storage") == "cloudflare_r2":
        try:
            return RedirectResponse(create_presigned_download(asset["object_key"], asset["filename"]))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Could not create R2 download link: {type(exc).__name__}")
    try: path = get_asset_path(asset["filename"])
    except (ValueError, FileNotFoundError): raise HTTPException(status_code=404, detail="Asset file not found")
    return FileResponse(path, filename=asset["filename"], media_type="application/octet-stream")

# ---------------------------------------------------------------------------
# PolyGen AI Model Foundry: initial project and model metadata APIs.
# These endpoints manage configuration and version metadata only. They do not
# start training; training jobs will be added through a separate worker engine.
from typing import Literal
from app.services import foundry as foundry_service
from app.services import tenancy
from app.core.security import get_current_user, require_project_access, require_model_access, require_dataset_access, require_run_access


class FoundryProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class FoundryModelRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    task_type: str = Field(min_length=2, max_length=80)
    framework: str = Field(min_length=2, max_length=40)
    project_id: str | None = None
    description: str = Field(default="", max_length=2000)
    base_model: str | None = Field(default=None, max_length=300)
    configuration: dict = Field(default_factory=dict)


class FoundryModelUpdate(BaseModel):
    lifecycle_status: Literal["draft", "configured", "training", "ready", "archived"] | None = None
    configuration: dict | None = None
    description: str | None = Field(default=None, max_length=2000)


class FoundryVersionRequest(BaseModel):
    notes: str = Field(default="", max_length=2000)


@router.get("/foundry/catalog")
def get_foundry_catalog():
    return {"items": foundry_service.catalog()}


@router.post("/foundry/projects", status_code=201)
def create_foundry_project(payload: FoundryProjectRequest, user=Depends(get_current_user)):
    try:
        project = foundry_service.create_project(payload.name, payload.description)
        tenancy.grant_project_role(project["id"], user["id"], "owner")
        return project
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/foundry/projects")
def get_foundry_projects(user=Depends(get_current_user)):
    return {"items": tenancy.list_user_projects(user["id"])}


@router.get("/foundry/projects/{project_id}")
def get_foundry_project(project_id: str, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    project = foundry_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Foundry project not found")
    return project


@router.post("/foundry/models", status_code=201)
def create_foundry_model(payload: FoundryModelRequest, user=Depends(get_current_user)):
    if not payload.project_id:
        raise HTTPException(status_code=422, detail="A project_id is required")
    require_project_access(payload.project_id, user, "editor")
    try:
        return foundry_service.create_model(**payload.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/foundry/models")
def get_foundry_models(project_id: str, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    return {"items": foundry_service.list_models(project_id)}


@router.get("/foundry/models/{model_id}")
def get_foundry_model(model_id: str, user=Depends(get_current_user)):
    require_model_access(model_id, user, "viewer")
    model = foundry_service.get_model(model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Foundry model not found")
    return model


@router.patch("/foundry/models/{model_id}")
def patch_foundry_model(model_id: str, payload: FoundryModelUpdate, user=Depends(get_current_user)):
    require_model_access(model_id, user, "editor")
    try:
        model = foundry_service.update_model(model_id, **payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not model:
        raise HTTPException(status_code=404, detail="Foundry model not found")
    return model


@router.post("/foundry/models/{model_id}/versions", status_code=201)
def create_foundry_model_version(model_id: str, payload: FoundryVersionRequest, user=Depends(get_current_user)):
    require_model_access(model_id, user, "editor")
    try:
        version = foundry_service.create_model_version(model_id, payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not version:
        raise HTTPException(status_code=404, detail="Foundry model not found")
    return version


@router.get("/foundry/models/{model_id}/versions")
def get_foundry_model_versions(model_id: str, user=Depends(get_current_user)):
    require_model_access(model_id, user, "viewer")
    versions = foundry_service.list_model_versions(model_id)
    if versions is None:
        raise HTTPException(status_code=404, detail="Foundry model not found")
    return {"items": versions}


# ---------------------------------------------------------------------------
# PolyGen AI Model Foundry: Dataset Studio APIs.
from app.services import foundry_datasets as foundry_datasets_service


@router.post("/foundry/datasets", status_code=201)
async def upload_foundry_dataset(
    project_id: str = Form(...),
    model_id: str | None = Form(default=None),
    file: UploadFile = File(...),
    user=Depends(get_current_user),
):
    require_project_access(project_id, user, "editor")
    try:
        content = await file.read(foundry_datasets_service.MAX_DATASET_BYTES + 1)
    finally:
        await file.close()

    try:
        dataset = foundry_datasets_service.register_dataset(
            project_id=project_id,
            model_id=model_id or None,
            filename=file.filename or "dataset",
            content=content,
        )
        if dataset.get("status") == "ready":
            try:
                foundry_automations_service.trigger_event(
                    "dataset.ready",
                    project_id,
                    {"dataset_id": dataset["id"], "filename": dataset.get("original_filename")},
                    idempotency_key=dataset["id"],
                )
            except Exception:
                logging.getLogger("polygen.automation").exception(
                    "Dataset was saved but its automation event could not be queued"
                )
        return dataset
    except foundry_datasets_service.DatasetTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/datasets")
def get_foundry_datasets(project_id: str, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    return {"items": foundry_datasets_service.list_datasets(project_id)}


@router.get("/foundry/datasets/{dataset_id}/preview")
def get_foundry_dataset_preview(dataset_id: str, limit: int = 20, user=Depends(get_current_user)):
    require_dataset_access(dataset_id, user, "viewer")
    try:
        preview = foundry_datasets_service.get_dataset_preview(dataset_id, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    if preview is None:
        raise HTTPException(status_code=404, detail="Foundry dataset not found")
    return preview


@router.get("/foundry/datasets/{dataset_id}")
def get_foundry_dataset(dataset_id: str, user=Depends(get_current_user)):
    require_dataset_access(dataset_id, user, "viewer")
    dataset = foundry_datasets_service.get_dataset(dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Foundry dataset not found")
    return dataset


# ---------------------------------------------------------------------------
# PolyGen AI Model Foundry: persistent experiment-run control plane.
# Run records are queued for an external worker; these routes never simulate training.
from app.services import foundry_runs as foundry_runs_service
from app.services import foundry_automations as foundry_automations_service


class FoundryRunRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=80)
    dataset_id: str = Field(min_length=1, max_length=80)
    parameters: dict = Field(default_factory=dict)


@router.post("/foundry/runs", status_code=202)
def create_foundry_run(payload: FoundryRunRequest, user=Depends(get_current_user)):
    require_model_access(payload.model_id, user, "editor")
    require_dataset_access(payload.dataset_id, user, "editor")
    try:
        return foundry_runs_service.create_run(**payload.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/runs")
def get_foundry_runs(
    project_id: str,
    model_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    user=Depends(get_current_user),
):
    require_project_access(project_id, user, "viewer")
    try:
        return {
            "items": foundry_runs_service.list_runs(
                project_id=project_id, model_id=model_id, status=status, limit=limit
            )
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/runs/{run_id}")
def get_foundry_run(run_id: str, user=Depends(get_current_user)):
    require_run_access(run_id, user, "viewer")
    run = foundry_runs_service.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Foundry experiment run not found")
    return run


@router.post("/foundry/runs/{run_id}/cancel")
def cancel_foundry_run(run_id: str, user=Depends(get_current_user)):
    require_run_access(run_id, user, "editor")
    try:
        run = foundry_runs_service.cancel_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if run is None:
        raise HTTPException(status_code=404, detail="Foundry experiment run not found")
    return run



# ---------------------------------------------------------------------------
# Day 04: worker-authenticated experiment telemetry.
from app.services import foundry_tracking as foundry_tracking_service


def _require_foundry_worker_token(token):
    if not FOUNDRY_WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="Foundry worker telemetry is disabled; configure POLYGEN_FOUNDRY_WORKER_TOKEN")
    if not token or not secrets.compare_digest(token, FOUNDRY_WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid Foundry worker token")


class FoundryWorkerCapability(BaseModel):
    framework: str = Field(min_length=1, max_length=80)
    task_type: str = Field(min_length=1, max_length=80)


class FoundryWorkerClaimRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_seconds: int = Field(default=120, ge=30, le=600)
    capabilities: list[FoundryWorkerCapability] = Field(min_length=1, max_length=20)


class FoundryWorkerHeartbeatRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    lease_seconds: int = Field(default=120, ge=30, le=600)


class FoundryWorkerCompleteRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    metrics: dict
    artifact_uri: str | None = Field(default=None, max_length=1000)
    artifact_id: str = Field(min_length=1, max_length=80)


class FoundryWorkerFailRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    error: str = Field(min_length=1, max_length=2000)


class FoundryWorkerEventRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    level: Literal["info", "warning", "error"] = "info"
    message: str = Field(min_length=1, max_length=2000)
    metadata: dict = Field(default_factory=dict)


class FoundryWorkerMetricsRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    step: int = Field(strict=True, ge=0, le=1_000_000_000)
    metrics: dict


class FoundryWorkerCheckpointRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    name: str = Field(min_length=1, max_length=120)
    step: int = Field(ge=0, le=1_000_000_000)
    artifact_uri: str = Field(min_length=1, max_length=1000)
    metrics: dict = Field(default_factory=dict)


@router.post("/foundry/runs/{run_id}/events", status_code=201)
def record_foundry_run_event(
    run_id: str,
    payload: FoundryWorkerEventRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_tracking_service.record_event(
            run_id, payload.worker_id, payload.level, payload.message, payload.metadata,
            lease_token=payload.lease_token,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/metrics", status_code=201)
def record_foundry_run_metrics(
    run_id: str,
    payload: FoundryWorkerMetricsRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_tracking_service.record_metrics(
            run_id, payload.worker_id, payload.step, payload.metrics,
            lease_token=payload.lease_token,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/checkpoints", status_code=201)
def record_foundry_run_checkpoint(
    run_id: str,
    payload: FoundryWorkerCheckpointRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_tracking_service.record_checkpoint(
            run_id, payload.worker_id, payload.name, payload.step,
            payload.artifact_uri, payload.metrics, lease_token=payload.lease_token,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/foundry/runs/{run_id}/tracking")
def get_foundry_run_tracking(run_id: str, limit: int = 100, user=Depends(get_current_user)):
    require_run_access(run_id, user, "viewer")
    try:
        result = foundry_tracking_service.get_tracking(run_id, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Foundry experiment run not found")
    return result


# ---------------------------------------------------------------------------
# Day 07: lease-aware worker execution API.
class FoundryWorkerCancelAckRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)


@router.post("/foundry/workers/runs/claim")
def claim_foundry_run(
    payload: FoundryWorkerClaimRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_runs_service.claim_next_run(payload.worker_id, payload.lease_seconds, capabilities=[item.model_dump() for item in payload.capabilities])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/workers/runs/recover-expired")
def recover_expired_foundry_runs(
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    return foundry_runs_service.recover_expired_runs()


@router.post("/foundry/runs/{run_id}/heartbeat")
def heartbeat_foundry_run(
    run_id: str,
    payload: FoundryWorkerHeartbeatRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_runs_service.heartbeat_run(
            run_id, payload.worker_id, payload.lease_token, payload.lease_seconds
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/foundry/runs/{run_id}/cancellation")
def get_foundry_run_cancellation(
    run_id: str,
    worker_id: str,
    lease_token: str,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return {"cancel_requested": foundry_runs_service.is_cancel_requested(run_id, worker_id, lease_token)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/cancelled")
def acknowledge_foundry_run_cancellation(
    run_id: str,
    payload: FoundryWorkerCancelAckRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_runs_service.acknowledge_cancel(run_id, payload.worker_id, payload.lease_token)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/complete")
def complete_foundry_run(
    run_id: str,
    payload: FoundryWorkerCompleteRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        if not payload.artifact_id:
            raise HTTPException(status_code=422, detail="Successful experiment completion requires a verified model artifact")
        run_context = foundry_runs_service.get_leased_run(
            run_id, payload.worker_id, payload.lease_token
        )
        artifact = foundry_artifacts_service.verify_upload(
            run_context["project_id"], run_id, payload.artifact_id, payload.worker_id
        )
        if artifact["status"] != "verified":
            raise HTTPException(status_code=409, detail="Run artifact must be verified before completion")
        if payload.artifact_uri and payload.artifact_uri != artifact["uri"]:
            raise HTTPException(status_code=422, detail="artifact_uri does not match the verified artifact record")
        artifact_uri = artifact["uri"]
        completed = foundry_runs_service.complete_run(
            run_id, payload.worker_id, payload.metrics, artifact_uri,
            lease_token=payload.lease_token,
        )
        try:
            foundry_automations_service.trigger_event(
                "experiment.succeeded",
                completed["project_id"],
                {"run_id": run_id, "model_id": completed["model_id"], "metrics": completed.get("metrics") or {}},
                idempotency_key=run_id,
            )
        except Exception:
            logging.getLogger("polygen.automation").exception(
                "Experiment completed but its automation event could not be queued"
            )
        return completed
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/fail")
def fail_foundry_run(
    run_id: str,
    payload: FoundryWorkerFailRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        failed = foundry_runs_service.fail_run(
            run_id, payload.worker_id, payload.error, lease_token=payload.lease_token
        )
        try:
            foundry_automations_service.trigger_event(
                "experiment.failed",
                failed["project_id"],
                {"run_id": run_id, "model_id": failed["model_id"], "error": failed.get("error")},
                idempotency_key=run_id,
            )
        except Exception:
            logging.getLogger("polygen.automation").exception(
                "Experiment failed but its automation event could not be queued"
            )
        return failed
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Day 07: worker dataset access. Both the shared worker credential and the
# individual run lease are required; arbitrary dataset IDs cannot be fetched.
@router.get("/foundry/workers/runs/{run_id}/context")
def get_foundry_worker_context(
    run_id: str,
    worker_id: str,
    lease_token: str = Header(..., alias="X-PolyGen-Lease-Token"),
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        run = foundry_runs_service.get_leased_run(run_id, worker_id, lease_token)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    model = foundry_service.get_model(run["model_id"])
    dataset = foundry_datasets_service.get_dataset(run["dataset_id"])
    if model is None or dataset is None:
        raise HTTPException(status_code=409, detail="The run's model or dataset is no longer available")
    return {
        "run": run,
        "model": model,
        "dataset": {
            "id": dataset["id"],
            "project_id": dataset["project_id"],
            "original_filename": dataset["original_filename"],
            "format": dataset["format"],
            "size_bytes": dataset["size_bytes"],
            "sha256": dataset["sha256"],
            "row_count": dataset["row_count"],
            "column_count": dataset["column_count"],
            "columns": dataset["columns"],
            "status": dataset["status"],
        },
    }


@router.get("/foundry/workers/runs/{run_id}/dataset")
def download_foundry_worker_dataset(
    run_id: str,
    worker_id: str,
    lease_token: str = Header(..., alias="X-PolyGen-Lease-Token"),
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        run = foundry_runs_service.get_leased_run(run_id, worker_id, lease_token)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    try:
        result = foundry_datasets_service.get_dataset_file(run["dataset_id"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Run dataset not found")
    path, metadata = result
    return FileResponse(
        path,
        filename=Path(metadata["original_filename"]).name,
        media_type="text/csv" if metadata["format"] == "csv" else "application/json",
        headers={
            "X-PolyGen-Dataset-SHA256": metadata["sha256"],
            "X-PolyGen-Dataset-Format": metadata["format"],
        },
    )


# ---------------------------------------------------------------------------
# Day 08: durable artifact registration, upload and integrity verification.
from app.services import foundry_artifacts as foundry_artifacts_service


class FoundryWorkerArtifactRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    filename: str = Field(min_length=1, max_length=180)
    content_type: str = Field(default="application/octet-stream", max_length=120)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(ge=1, le=foundry_artifacts_service.MAX_ARTIFACT_BYTES)


class FoundryWorkerArtifactVerifyRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)


@router.post("/foundry/runs/{run_id}/artifacts", status_code=201)
def create_foundry_artifact_upload(
    run_id: str,
    payload: FoundryWorkerArtifactRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        run = foundry_runs_service.get_leased_run(run_id, payload.worker_id, payload.lease_token)
        return foundry_artifacts_service.create_upload(
            run["project_id"], run_id, payload.worker_id, payload.filename,
            payload.content_type, payload.sha256, payload.size_bytes,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/runs/{run_id}/artifacts/{artifact_id}/verify")
def verify_foundry_artifact_upload(
    run_id: str,
    artifact_id: str,
    payload: FoundryWorkerArtifactVerifyRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        run = foundry_runs_service.get_leased_run(run_id, payload.worker_id, payload.lease_token)
        artifact = foundry_artifacts_service.verify_upload(
            run["project_id"], run_id, artifact_id, payload.worker_id
        )
        return {"artifact": artifact, "verified": artifact["status"] == "verified"}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/runs/{run_id}/artifacts")
def get_foundry_run_artifacts(run_id: str, user=Depends(get_current_user)):
    require_run_access(run_id, user, "viewer")
    try:
        return {"items": foundry_artifacts_service.list_run_artifacts(run_id)}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Model registry promotion: only successful runs with verified artifacts can
# become immutable, traceable model versions.
class FoundryPromoteRunRequest(BaseModel):
    notes: str = Field(default="", max_length=2000)


@router.post("/foundry/runs/{run_id}/promote", status_code=201)
def promote_foundry_run(run_id: str, payload: FoundryPromoteRunRequest, user=Depends(get_current_user)):
    require_run_access(run_id, user, "editor")
    run = foundry_runs_service.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Foundry experiment run not found")
    if run["status"] != "succeeded":
        raise HTTPException(status_code=409, detail="Only successful experiment runs can be promoted")
    if not run.get("artifact_uri"):
        raise HTTPException(status_code=409, detail="Experiment has no verified model artifact")

    artifacts = foundry_artifacts_service.list_run_artifacts(run_id)
    artifact_reference = next(
        (item for item in artifacts if item.get("status") == "verified" and item.get("uri") == run["artifact_uri"]),
        None,
    )
    if artifact_reference is None:
        raise HTTPException(status_code=409, detail="The experiment's model artifact is not verified")
    try:
        # Re-hash the R2 object at promotion time. A still-valid presigned PUT
        # URL must not be able to replace an artifact after worker completion.
        artifact = foundry_artifacts_service.verify_upload(
            run["project_id"], run_id, artifact_reference["id"], artifact_reference["worker_id"]
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail="The verified model artifact is no longer present in R2") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="The model artifact failed its promotion-time integrity check") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if artifact.get("status") != "verified" or artifact.get("uri") != run["artifact_uri"]:
        raise HTTPException(status_code=409, detail="The experiment's model artifact failed promotion-time verification")

    model = foundry_service.get_model(run["model_id"])
    if model is None or model.get("project_id") != run["project_id"]:
        raise HTTPException(status_code=409, detail="Experiment model is no longer available in its project")

    try:
        version = foundry_service.create_model_version(
            run["model_id"],
            payload.notes,
            artifact_id=artifact["id"],
            artifact_uri=artifact["uri"],
            source_run_id=run_id,
            metrics=run.get("metrics") or {},
        )
        foundry_service.update_model(run["model_id"], lifecycle_status="ready")
        return version
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Asynchronous model deployment and inference serving.
from app.services import foundry_deployments as foundry_deployments_service


class FoundryDeploymentRequest(BaseModel):
    notes: str = Field(default="", max_length=1000)


class FoundryInferenceRequest(BaseModel):
    inputs: dict = Field(default_factory=dict)


class FoundryInferenceWorkerClaimRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_seconds: int = Field(default=300, ge=30, le=900)
    capabilities: list[FoundryWorkerCapability] = Field(min_length=1, max_length=20)


class FoundryInferenceWorkerHeartbeatRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    lease_seconds: int = Field(default=300, ge=30, le=900)


class FoundryInferenceWorkerResultRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    result: dict


class FoundryInferenceWorkerFailRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    error: str = Field(min_length=1, max_length=2000)


@router.post("/foundry/models/{model_id}/versions/{version_id}/deployments", status_code=201)
def deploy_foundry_model(model_id: str, version_id: str, payload: FoundryDeploymentRequest, user=Depends(get_current_user)):
    project_id = require_model_access(model_id, user, "editor")
    versions = foundry_service.list_model_versions(model_id)
    if versions is None:
        raise HTTPException(status_code=404, detail="Foundry model not found")
    version = next((item for item in versions if item["id"] == version_id), None)
    if version is None:
        raise HTTPException(status_code=404, detail="Model version not found")
    if not version.get("artifact_id") or not version.get("artifact_uri"):
        raise HTTPException(status_code=409, detail="Only artifact-backed model versions can be deployed")
    model = foundry_service.get_model(model_id)
    if (model.get("framework"), model.get("task_type")) not in {
        ("scikit-learn", "classification"),
        ("scikit-learn", "regression"),
        ("transformers", "text-classification"),
        ("transformers", "text-generation"),
    }:
        raise HTTPException(status_code=409, detail="No inference adapter is currently available for this model family")
    try:
        artifact = foundry_artifacts_service.verify_registered_artifact(project_id, version["artifact_id"])
        if artifact.get("status") != "verified" or artifact.get("uri") != version["artifact_uri"]:
            raise HTTPException(status_code=409, detail="Model version artifact failed integrity verification")
        deployment = foundry_deployments_service.create_deployment(
            project_id, model, version, artifact, notes=payload.notes
        )
        return deployment
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail="Model version artifact is unavailable") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/foundry/projects/{project_id}/deployments")
def list_foundry_deployments(project_id: str, limit: int = 100, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    try:
        return {"items": foundry_deployments_service.list_deployments(project_id, limit)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/deployments/{deployment_id}/disable")
def disable_foundry_deployment(deployment_id: str, user=Depends(get_current_user)):
    deployment = foundry_deployments_service.get_deployment(deployment_id)
    if deployment is None:
        raise HTTPException(status_code=404, detail="Model deployment not found")
    require_project_access(deployment["project_id"], user, "editor")
    updated = foundry_deployments_service.disable_deployment(deployment_id)
    return updated


@router.post("/foundry/deployments/{deployment_id}/predictions", status_code=202)
def enqueue_foundry_prediction(
    deployment_id: str,
    payload: FoundryInferenceRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user=Depends(get_current_user),
):
    deployment = foundry_deployments_service.get_deployment(deployment_id)
    if deployment is None:
        raise HTTPException(status_code=404, detail="Model deployment not found")
    require_project_access(deployment["project_id"], user, "viewer")
    try:
        return foundry_deployments_service.enqueue_inference(
            deployment_id, deployment["project_id"], payload.inputs, idempotency_key
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/projects/{project_id}/predictions")
def list_foundry_predictions(project_id: str, deployment_id: str | None = None, limit: int = 100, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    try:
        return {"items": foundry_deployments_service.list_inference_requests(project_id, deployment_id, limit)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/foundry/projects/{project_id}/predictions/{request_id}")
def get_foundry_prediction(project_id: str, request_id: str, user=Depends(get_current_user)):
    require_project_access(project_id, user, "viewer")
    result = foundry_deployments_service.get_project_inference_request(project_id, request_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Inference request not found")
    return result


@router.post("/foundry/workers/inference/requests/claim")
def claim_foundry_inference_request(
    payload: FoundryInferenceWorkerClaimRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_deployments_service.claim_next_inference(
            payload.worker_id, [item.model_dump() for item in payload.capabilities], payload.lease_seconds
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/workers/inference/requests/recover-expired")
def recover_foundry_inference_requests(
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    return foundry_deployments_service.recover_expired_inference()


@router.get("/foundry/workers/inference/requests/{request_id}/context")
def get_foundry_inference_worker_context(
    request_id: str,
    worker_id: str,
    lease_token: str = Header(..., alias="X-PolyGen-Lease-Token"),
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        request = foundry_deployments_service.get_leased_inference_context(request_id, worker_id, lease_token)
        deployment = foundry_deployments_service.get_deployment(request["deployment_id"])
        if deployment is None:
            raise LookupError("Model deployment not found")
        model = foundry_service.get_model(request["model_id"])
        if model is None:
            raise LookupError("Foundry model not found")
        versions = foundry_service.list_model_versions(request["model_id"]) or []
        version = next((item for item in versions if item["id"] == request["version_id"]), None)
        if version is None:
            raise LookupError("Model version not found")
        artifact = foundry_artifacts_service.verify_registered_artifact(request["project_id"], request["artifact_id"] if "artifact_id" in request else deployment["artifact_id"])
        if artifact.get("status") != "verified" or artifact.get("uri") != deployment["artifact_uri"]:
            raise ValueError("Deployment artifact failed integrity verification")
        download = foundry_artifacts_service.create_verified_download(request["project_id"], deployment["artifact_id"])
        return {
            "request": request,
            "deployment": deployment,
            "model": model,
            "version": version,
            "artifact": download,
        }
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail="Deployment artifact is unavailable") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/workers/inference/requests/{request_id}/heartbeat")
def heartbeat_foundry_inference_request(
    request_id: str,
    payload: FoundryInferenceWorkerHeartbeatRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_deployments_service.heartbeat_inference(
            request_id, payload.worker_id, payload.lease_token, payload.lease_seconds
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/foundry/workers/inference/requests/{request_id}/complete")
def complete_foundry_inference_request(
    request_id: str,
    payload: FoundryInferenceWorkerResultRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_deployments_service.complete_inference(
            request_id, payload.worker_id, payload.lease_token, payload.result
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/foundry/workers/inference/requests/{request_id}/fail")
def fail_foundry_inference_request(
    request_id: str,
    payload: FoundryInferenceWorkerFailRequest,
    worker_token: str | None = Header(default=None, alias="X-PolyGen-Worker-Token"),
):
    _require_foundry_worker_token(worker_token)
    try:
        return foundry_deployments_service.fail_inference(
            request_id, payload.worker_id, payload.lease_token, payload.error
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
