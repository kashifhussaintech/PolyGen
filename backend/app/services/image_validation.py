import os
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError


MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
SUPPORTED_IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
PIL_FORMAT_TYPES = {
    "PNG": ("image/png", ".png"),
    "JPEG": ("image/jpeg", ".jpg"),
    "WEBP": ("image/webp", ".webp"),
}


class ImageValidationError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def detect_image_type(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if (
        len(data) >= 12
        and data[:4] == b"RIFF"
        and data[8:12] == b"WEBP"
    ):
        return "image/webp", ".webp"
    return None


def validate_image_bytes(data: bytes) -> tuple[str, str]:
    if not data:
        raise ImageValidationError("Image file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageValidationError("Image must be 10 MB or smaller.", status_code=413)

    if detect_image_type(data) is None:
        raise ImageValidationError(
            "Unsupported image format. Upload a PNG, JPG, or WebP image.",
            status_code=415,
        )


    try:
        with Image.open(BytesIO(data)) as image:
            image_format = image.format
            width, height = image.size
            if width <= 0 or height <= 0:
                raise ImageValidationError("Image has invalid dimensions.")
            if width * height > MAX_IMAGE_PIXELS:
                raise ImageValidationError(
                    "Image dimensions are too large. Use an image under 40 megapixels.",
                    status_code=413,
                )
            if getattr(image, "is_animated", False):
                raise ImageValidationError("Use a single still image.")
            image.verify()
        # verify() alone can accept truncated JPEG pixel data.
        with Image.open(BytesIO(data)) as decoded:
            decoded.load()
    except ImageValidationError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError) as exc:
        raise ImageValidationError(
            "Image could not be decoded. Upload a valid PNG, JPG, or WebP image."
        ) from exc

    resolved = PIL_FORMAT_TYPES.get(image_format or "")
    if resolved is None:
        raise ImageValidationError(
            "Unsupported image format. Upload a PNG, JPG, or WebP image.",
            status_code=415,
        )
    return resolved


def safe_upload_filename(filename: str | None) -> str:
    normalized = (filename or "").replace("\\", "/")
    name = Path(normalized).name.strip()
    return name[:200] or "uploaded-image"


def save_temp_image(data: bytes, suffix: str) -> Path:
    file_descriptor, raw_path = tempfile.mkstemp(
        prefix="polygen_image_",
        suffix=suffix,
    )
    path = Path(raw_path)
    try:
        with os.fdopen(file_descriptor, "wb") as image_file:
            image_file.write(data)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path
