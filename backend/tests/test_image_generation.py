from io import BytesIO
from pathlib import Path

import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image

import app.api.routes as routes
import app.services.jobs as jobs
import app.services.orchestrator as orchestrator
import app.services.storage as storage
from app.main import app
from app.services.image_validation import (
    MAX_IMAGE_BYTES,
    detect_image_type,
    safe_upload_filename,
    validate_image_bytes,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def authenticated_images(owner_headers):
    client.headers.update(owner_headers())
    yield
    client.headers.pop("Authorization", None)


def image_bytes(image_format: str) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (8, 8), (120, 30, 200)).save(buffer, format=image_format)
    return buffer.getvalue()


PNG_BYTES = image_bytes("PNG")
JPEG_BYTES = image_bytes("JPEG")
WEBP_BYTES = image_bytes("WEBP")


@pytest.fixture
def isolated_jobs_db(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DATABASE_PATH", tmp_path / "jobs.db")
    return tmp_path


def test_supported_image_signatures_are_detected():
    assert detect_image_type(PNG_BYTES) == ("image/png", ".png")
    assert detect_image_type(JPEG_BYTES) == ("image/jpeg", ".jpg")
    assert detect_image_type(WEBP_BYTES) == ("image/webp", ".webp")
    assert detect_image_type(b"not an image") is None


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (PNG_BYTES, ("image/png", ".png")),
        (JPEG_BYTES, ("image/jpeg", ".jpg")),
        (WEBP_BYTES, ("image/webp", ".webp")),
    ],
)
def test_supported_images_are_decoded(data, expected):
    assert validate_image_bytes(data) == expected


def test_corrupt_image_with_valid_signature_is_rejected():
    with pytest.raises(ValueError, match="could not be decoded"):
        validate_image_bytes(b"\x89PNG\r\n\x1a\nnot-a-real-png")


def test_upload_filename_is_sanitized():
    assert safe_upload_filename("../../reference.png") == "reference.png"
    assert safe_upload_filename("..\\..\\reference.png") == "reference.png"
    assert safe_upload_filename(None) == "uploaded-image"


def test_submit_image_job_creates_image_job(isolated_jobs_db, monkeypatch):
    captured = []

    def fake_run_image_generation(job_id, image_path, original_name, user_id=None):
        captured.append((job_id, Path(image_path), original_name))
        Path(image_path).unlink(missing_ok=True)

    monkeypatch.setattr(routes, "run_image_generation", fake_run_image_generation)
    response = client.post(
        "/api/jobs/image",
        files={"image": ("../../reference.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["input_type"] == "image"
    assert body["image_filename"] == "reference.png"
    assert body["image_content_type"] == "image/png"
    assert body["image_size_bytes"] == len(PNG_BYTES)
    assert body["status"] == "queued"
    assert captured[0][0] == body["id"]
    assert not captured[0][1].exists()

    polled = client.get(f"/api/jobs/{body['id']}")
    assert polled.status_code == 200
    assert polled.json()["input_type"] == "image"


def test_submit_image_job_rejects_unsupported_format(isolated_jobs_db):
    response = client.post(
        "/api/jobs/image",
        files={"image": ("animation.gif", b"GIF89a not allowed", "image/gif")},
    )

    assert response.status_code == 415
    assert "PNG" in response.json()["detail"]


def test_submit_image_job_rejects_empty_file(isolated_jobs_db):
    response = client.post(
        "/api/jobs/image",
        files={"image": ("empty.png", b"", "image/png")},
    )

    assert response.status_code == 400


def test_submit_image_job_rejects_files_over_ten_megabytes(isolated_jobs_db):
    response = client.post(
        "/api/jobs/image",
        files={"image": ("huge.png", b"\x89PNG\r\n\x1a\n" + b"0" * MAX_IMAGE_BYTES, "image/png")},
    )

    assert response.status_code == 413


def test_submit_image_job_requires_upload(isolated_jobs_db):
    response = client.post("/api/jobs/image")

    assert response.status_code == 422


def test_image_generation_cleans_temp_file_and_validates_glb(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DATABASE_PATH", tmp_path / "jobs.db")
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    monkeypatch.setattr(storage, "STORAGE_DIR", assets_dir)
    monkeypatch.setattr(storage, "R2_ACCESS_KEY_ID", "")
    monkeypatch.setattr(storage, "R2_SECRET_ACCESS_KEY", "")
    monkeypatch.setattr(storage, "R2_ENDPOINT", "")
    monkeypatch.setattr(orchestrator, "GENERATION_PROVIDER", "huggingface_space")

    generated = tmp_path / "generated.glb"
    trimesh.creation.box().export(generated)
    saved_assets = []

    class FakeProvider:
        def generate_from_image(self, image_path):
            assert Path(image_path).is_file()
            return str(generated)

    monkeypatch.setattr(orchestrator, "HuggingFaceSpaceProvider", FakeProvider)
    monkeypatch.setattr(orchestrator, "save_asset", saved_assets.append)

    temp_image = tmp_path / "upload.png"
    temp_image.write_bytes(PNG_BYTES)
    job = jobs.create_job(
        "Image: upload.png",
        "huggingface_space",
        input_type="image",
        image_filename="upload.png",
        image_content_type="image/png",
        image_size_bytes=len(PNG_BYTES),
    )

    orchestrator.run_image_generation(job["id"], str(temp_image), "upload.png")

    updated = jobs.get_job(job["id"])
    assert updated["status"] == "succeeded"
    assert updated["asset_id"] == saved_assets[0]["id"]
    assert saved_assets[0]["mesh_validation"]["valid"] is True
    assert saved_assets[0]["mesh_validation"]["face_count"] >= 12
    assert saved_assets[0]["storage"] == "local"
    assert not temp_image.exists()


def test_image_generation_cleans_temp_file_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DATABASE_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(orchestrator, "GENERATION_PROVIDER", "huggingface_space")

    class FailingProvider:
        def generate_from_image(self, image_path):
            raise RuntimeError("simulated provider failure")

    monkeypatch.setattr(orchestrator, "HuggingFaceSpaceProvider", FailingProvider)
    temp_image = tmp_path / "upload.png"
    temp_image.write_bytes(PNG_BYTES)
    job = jobs.create_job("Image: upload.png", "huggingface_space", input_type="image")

    orchestrator.run_image_generation(job["id"], str(temp_image), "upload.png")

    updated = jobs.get_job(job["id"])
    assert updated["status"] == "failed"
    assert "simulated provider failure" not in str(updated)
    assert updated["error"] == "generation_failed"
    assert not temp_image.exists()
