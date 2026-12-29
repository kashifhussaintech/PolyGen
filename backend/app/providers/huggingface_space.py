from pathlib import Path
import hashlib
import time
from functools import lru_cache
from threading import Lock
from typing import Any, Optional

from app.core.config import HF_API_NAME, HF_CLIENT_TIMEOUT_SECONDS, HF_IMAGE_API_NAME, HF_SPACE_ID, HF_TOKEN


class HuggingFaceSpaceProvider:
    name = "huggingface_space_shap_e"

    # Cache configuration
    _MAX_CACHE_ENTRIES = 32
    _CACHE_TTL_SECONDS = 300  # 5 minutes
    _MAX_RETRIES = 2
    _RETRY_DELAY_SECONDS = 3

    def __init__(self):
        self._client: Any = None
        self._client_lock = Lock()
        self._prompt_cache: dict[str, tuple[float, str]] = {}  # key -> (timestamp, result_path)
        self._cache_lock = Lock()

    def _create_client(self):
        if not HF_SPACE_ID:
            raise RuntimeError("POLYGEN_HF_SPACE_ID is not configured. Deploy the included Hugging Face ZeroGPU Space first.")
        try:
            from gradio_client import Client
        except ImportError as exc:
            raise RuntimeError("Install gradio_client to call the GPU Space") from exc
        return Client(HF_SPACE_ID, hf_token=HF_TOKEN or None, verbose=False, httpx_kwargs={"timeout": HF_CLIENT_TIMEOUT_SECONDS})

    def _get_client(self):
        """Get or create the cached gradio client (thread-safe)."""
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = self._create_client()
        return self._client

    def _cache_key(self, prompt: str, is_image: bool, image_hash: Optional[str] = None) -> str:
        """Generate a deterministic cache key for a prompt."""
        if is_image and image_hash:
            content = f"img:{image_hash}"
        else:
            content = f"txt:{prompt.strip().lower()}"
        return hashlib.sha256(content.encode()).hexdigest()[:32]

    def _get_cached_result(self, cache_key: str) -> Optional[str]:
        """Retrieve cached result if still valid (thread-safe)."""
        with self._cache_lock:
            entry = self._prompt_cache.get(cache_key)
            if entry is None:
                return None
            timestamp, result_path = entry
            if time.time() - timestamp > self._CACHE_TTL_SECONDS:
                del self._prompt_cache[cache_key]
                return None
            return result_path

    def _set_cached_result(self, cache_key: str, result_path: str):
        """Store result in cache with LRU eviction (thread-safe)."""
        with self._cache_lock:
            # Evict oldest if at capacity
            if len(self._prompt_cache) >= self._MAX_CACHE_ENTRIES:
                oldest_key = min(self._prompt_cache.keys(), key=lambda k: self._prompt_cache[k][0])
                del self._prompt_cache[oldest_key]
            self._prompt_cache[cache_key] = (time.time(), result_path)

    def _call_with_retry(self, func, *args, **kwargs):
        """Execute a function with retry logic for transient failures."""
        last_exc = None
        for attempt in range(self._MAX_RETRIES + 1):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                last_exc = exc
                error_msg = str(exc).lower()
                # Retrying cannot change the account quota or GPU reservation.
                if "quota" in error_msg or "duration" in error_msg:
                    raise
                if any(kw in error_msg for kw in ("capacity unavailable", "no gpu capacity")):
                    if attempt < self._MAX_RETRIES:
                        time.sleep(self._RETRY_DELAY_SECONDS * (attempt + 1))
                        # Reset client on retry to get fresh connection
                        with self._client_lock:
                            self._client = None
                        continue
                raise
        raise last_exc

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

    def _compute_image_hash(self, image_path: str) -> str:
        """Compute SHA256 hash of image file for caching."""
        with open(image_path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def generate(self, prompt: str) -> str:
        cache_key = self._cache_key(prompt, is_image=False)
        cached = self._get_cached_result(cache_key)
        if cached:
            return cached

        def _predict():
            return self._get_client().predict(prompt, api_name=HF_API_NAME)

        result = self._call_with_retry(_predict)
        result_path = self._resolve_generated_file(result)
        self._set_cached_result(cache_key, result_path)
        return result_path

    def generate_from_image(self, image_path: str) -> str:
        source = Path(image_path)
        if not source.is_file():
            raise RuntimeError("Image input file is missing")

        image_hash = self._compute_image_hash(image_path)
        cache_key = self._cache_key("", is_image=True, image_hash=image_hash)
        cached = self._get_cached_result(cache_key)
        if cached:
            return cached

        try:
            from gradio_client import handle_file
        except ImportError as exc:
            raise RuntimeError("Install gradio_client to upload images to the GPU Space") from exc

        def _predict():
            return self._get_client().predict(handle_file(str(source)), api_name=HF_IMAGE_API_NAME)

        result = self._call_with_retry(_predict)
        result_path = self._resolve_generated_file(result)
        self._set_cached_result(cache_key, result_path)
        return result_path
