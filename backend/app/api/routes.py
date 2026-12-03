from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field
from app.core.config import GENERATION_PROVIDER, HF_SPACE_ID, R2_BUCKET, R2_ACCESS_KEY_ID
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
