from pathlib import Path

from app.core.config import HF_API_NAME, HF_CLIENT_TIMEOUT_SECONDS, HF_IMAGE_API_NAME, HF_SPACE_ID, HF_TOKEN


class HuggingFaceSpaceProvider:
    name = "huggingface_space_shap_e"

    def _create_client(self):
        if not HF_SPACE_ID:
            raise RuntimeError("POLYGEN_HF_SPACE_ID is not configured. Deploy the included Hugging Face ZeroGPU Space first.")
        try:
            from gradio_client import Client
        except ImportError as exc:
            raise RuntimeError("Install gradio_client to call the GPU Space") from exc
        return Client(HF_SPACE_ID, hf_token=HF_TOKEN or None, verbose=False, httpx_kwargs={"timeout": HF_CLIENT_TIMEOUT_SECONDS})

    @staticmethod
    def _resolve_generated_file(result) -> str:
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

    def generate(self, prompt: str) -> str:
        client = self._create_client()
        result = client.predict(prompt, api_name=HF_API_NAME)
        return self._resolve_generated_file(result)

    def generate_from_image(self, image_path: str) -> str:
        source = Path(image_path)
        if not source.is_file():
            raise RuntimeError("Image input file is missing")
        try:
            from gradio_client import handle_file
        except ImportError as exc:
            raise RuntimeError("Install gradio_client to upload images to the GPU Space") from exc
        client = self._create_client()
        result = client.predict(
            handle_file(str(source)),
            api_name=HF_IMAGE_API_NAME,
        )
        return self._resolve_generated_file(result)
