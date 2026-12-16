from pathlib import Path

import httpx

from app.core.config import GENERATION_PROVIDER, HF_CLIENT_TIMEOUT_SECONDS
from app.providers.huggingface_space import HuggingFaceSpaceProvider
from app.services.jobs import update_job
from app.services.storage import save_generated_file
from app.services.assets import save_asset


def _failure_message(exc: Exception, operation: str) -> str:
    error_name = type(exc).__name__.lower()
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)) or "timeout" in error_name:
        return (
            f"{operation} timed out while waiting for the Hugging Face Space "
            f"(client timeout: {HF_CLIENT_TIMEOUT_SECONDS}s). The Space may be starting, "
            "waiting for ZeroGPU capacity, or temporarily overloaded. Check Space status and quota before retrying."
        )
    if "quota" in str(exc).lower():
        return "Hugging Face ZeroGPU quota or capacity prevented generation. Check Space status and quota."
    return f"{operation} failed. Check the detailed backend error and Hugging Face Space logs."


def _store_generated_asset(job_id: str, generated_path: str, original_name: str, user_id: str | None = None):
    update_job(job_id, status="running", message="Validating geometry and storing the model.")
    asset = save_generated_file(generated_path, original_name[:80], user_id=user_id)
    save_asset(asset)
    update_job(job_id, status="succeeded", message="3D asset generated and stored.", asset_id=asset["id"])


def run_generation(job_id: str, prompt: str, user_id: str | None = None):
    update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and model inference.")
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate(prompt)
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, prompt, user_id=user_id)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        update_job(job_id, status="failed", message=_failure_message(exc, "Text-to-3D generation"), error=f"{type(exc).__name__}: {exc}")


def run_image_generation(job_id: str, image_path: str, original_name: str, user_id: str | None = None):
    update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and image-to-3D inference.")
    source = Path(image_path)
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate_from_image(str(source))
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, original_name, user_id=user_id)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        update_job(job_id, status="failed", message=_failure_message(exc, "Image-to-3D generation"), error=f"{type(exc).__name__}: {exc}")
    finally:
        source.unlink(missing_ok=True)
