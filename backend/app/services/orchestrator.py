from pathlib import Path

import httpx

from app.core.config import GENERATION_PROVIDER, HF_CLIENT_TIMEOUT_SECONDS
from app.providers.huggingface_space import HuggingFaceSpaceProvider
from app.services.jobs import update_job
from app.services.storage import save_generated_file
from app.services.assets import save_asset


def _failure_message(exc: Exception, operation: str) -> str:
    if "requested gpu duration" in str(exc).lower() and "maximum allowed" in str(exc).lower():
        return "ZeroGPU rejected the requested GPU duration. Reduce the Space GPU reservation before retrying."
    error_name = type(exc).__name__.lower()
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)) or "timeout" in error_name:
        return (
            f"{operation} timed out while waiting for the Hugging Face Space "
            f"(client timeout: {HF_CLIENT_TIMEOUT_SECONDS}s). The Space may be starting, "
            "waiting for ZeroGPU capacity, or temporarily overloaded. Check Space status and quota before retrying."
        )
    if "quota" in str(exc).lower():
        return "Hugging Face ZeroGPU quota or capacity prevented generation. Check Space status and quota."
    if "not configured" in str(exc).lower():
        return "Configure the Hugging Face Space on the backend before submitting."
    return f"{operation} failed. Check the Space status before retrying."


def _store_generated_asset(job_id: str, generated_path: str, original_name: str, user_id: str | None = None):
    job = update_job(job_id, status="running", message="Validating geometry and storing the model.")
    if not job or job["status"] != "running":
        return
    asset = save_generated_file(generated_path, original_name[:80], user_id=user_id)
    save_asset(asset)
    update_job(job_id, status="succeeded", message="3D asset generated and stored.", asset_id=asset["id"])


def run_generation(job_id: str, prompt: str, user_id: str | None = None):
    job = update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and model inference.")
    if not job or job["status"] != "running":
        return
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate(prompt)
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, prompt, user_id=user_id)
    except Exception as exc:
        update_job(job_id, status="failed", message=_failure_message(exc, "Text-to-3D generation"), error="generation_failed")


def run_image_generation(job_id: str, image_path: str, original_name: str, user_id: str | None = None):
    source = Path(image_path)
    try:
        job = update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and image-to-3D inference.")
        if not job or job["status"] != "running":
            return
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate_from_image(str(source))
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, original_name, user_id=user_id)
    except Exception as exc:
        update_job(job_id, status="failed", message=_failure_message(exc, "Image-to-3D generation"), error="generation_failed")
    finally:
        source.unlink(missing_ok=True)
