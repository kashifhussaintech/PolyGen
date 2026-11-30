from app.core.config import GENERATION_PROVIDER
from app.providers.huggingface_space import HuggingFaceSpaceProvider
from app.services.jobs import update_job
from app.services.storage import save_generated_file
from app.services.assets import save_asset

def run_generation(job_id: str, prompt: str):
    update_job(job_id, status="running", message="Waiting for Hugging Face ZeroGPU allocation and model inference.")
    try:
        if GENERATION_PROVIDER in {"huggingface_space", "shap_e", "shap-e"}:
            provider = HuggingFaceSpaceProvider()
            generated_path = provider.generate(prompt)
        else:
            raise RuntimeError(f"Unsupported generation provider '{GENERATION_PROVIDER}'. Set POLYGEN_GENERATION_PROVIDER=huggingface_space.")
        asset = save_generated_file(generated_path, prompt[:80])
        save_asset(asset)
        update_job(job_id, status="succeeded", message="3D asset generated and stored.", asset_id=asset["id"])
    except Exception as exc:
        import traceback
        traceback.print_exc()
        update_job(job_id, status="failed", message="Generation failed. Check provider configuration and GPU quota.", error=f"{type(exc).__name__}: {exc}")
