from pathlib import Path
from app.core.config import HF_SPACE_ID, HF_TOKEN, HF_API_NAME

class HuggingFaceSpaceProvider:
    name = "huggingface_space_shap_e"

    def generate(self, prompt: str) -> str:
        if not HF_SPACE_ID:
            raise RuntimeError("POLYGEN_HF_SPACE_ID is not configured. Deploy the included Hugging Face ZeroGPU Space first.")
        try:
            from gradio_client import Client
        except ImportError as exc:
            raise RuntimeError("Install gradio_client to call the GPU Space") from exc
        client = Client(HF_SPACE_ID, hf_token=HF_TOKEN or None, verbose=False)
        result = client.predict(prompt, api_name=HF_API_NAME)
        # Gradio file outputs may be a path, dict, or FileData object.
        if isinstance(result, dict):
            result = result.get("path") or result.get("url")
        elif hasattr(result, "path"):
            result = result.path
        if not result:
            raise RuntimeError("GPU Space returned no downloadable asset")
        path = Path(str(result))
        if not path.is_file():
            raise RuntimeError("GPU Space response did not resolve to a local downloaded file")
        return str(path)
