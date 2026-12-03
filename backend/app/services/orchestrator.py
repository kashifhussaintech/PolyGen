from pathlib import Path

from app.core.config import GENERATION_PROVIDER
from app.providers.huggingface_space import HuggingFaceSpaceProvider
from app.services.jobs import update_job
from app.services.storage import save_generated_file
from app.services.assets import save_asset


def _store_generated_asset(job_id: str, generated_path: str, original_name: str):
    asset = save_generated_file(generated_path, original_name[:80])
    save_asset(asset)
    update_job(job_id, status="succeeded", message="3D asset generated and stored.", asset_id=asset["id"])


def run_generation(job_id: str, prompt: str):
    update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and model inference.")
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate(prompt)
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, prompt)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        update_job(job_id, status="failed", message="Generation failed. Check provider configuration and GPU quota.", error=f"{type(exc).__name__}: {exc}")


def run_image_generation(job_id: str, image_path: str, original_name: str):
    update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and image-to-3D inference.")
    source = Path(image_path)
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate_from_image(str(source))
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        _store_generated_asset(job_id, generated_path, original_name)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        update_job(job_id, status="failed", message="Image-to-3D generation failed. Check provider configuration and GPU quota.", error=f"{type(exc).__name__}: {exc}")
    finally:
        source.unlink(missing_ok=True)
