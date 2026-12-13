import hashlib
from io import BytesIO

import pytest

from app.services import foundry_artifacts as artifacts


class FakeR2Client:
    def __init__(self, payload):
        self.payload = payload
        self.deleted = False

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        assert operation == "put_object"
        assert Params["Metadata"]["sha256"] == hashlib.sha256(self.payload).hexdigest()
        assert ExpiresIn == artifacts.PRESIGNED_UPLOAD_TTL_SECONDS
        return "https://r2.example.test/presigned-upload"

    def head_object(self, Bucket, Key):
        return {
            "ContentLength": len(self.payload),
            "Metadata": {"sha256": hashlib.sha256(self.payload).hexdigest()},
        }

    def get_object(self, Bucket, Key):
        return {"Body": BytesIO(self.payload)}


@pytest.fixture
def artifact_context(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "FOUNDRY_LOCAL", False)
    payload = b"polygen model artifact test bytes"
    monkeypatch.setattr(artifacts, "DATABASE_PATH", tmp_path / "artifacts.db")
    monkeypatch.setattr(artifacts, "R2_BUCKET", "test-artifacts")
    client = FakeR2Client(payload)
    monkeypatch.setattr(artifacts, "_r2_client", lambda: client)
    return payload, client


def test_artifact_upload_is_scoped_and_verified_by_streamed_sha256(artifact_context):
    payload, _ = artifact_context
    digest = hashlib.sha256(payload).hexdigest()
    upload = artifacts.create_upload(
        "project-1", "run-1", "worker-1", "model.joblib",
        "application/octet-stream", digest, len(payload),
    )
    assert upload["upload_url"].startswith("https://")
    assert upload["artifact"]["status"] == "pending"
    assert upload["upload_headers"]["x-amz-meta-sha256"] == digest

    verified = artifacts.verify_upload("project-1", "run-1", upload["artifact"]["id"], "worker-1")
    assert verified["status"] == "verified"
    assert verified["verified_sha256"] == digest
    assert verified["verified_size_bytes"] == len(payload)
    assert verified["uri"].startswith("r2://test-artifacts/")
    assert artifacts.get_verified_artifact("run-1", upload["artifact"]["id"])["status"] == "verified"


def test_artifact_cannot_be_verified_from_another_project_or_worker(artifact_context):
    payload, _ = artifact_context
    upload = artifacts.create_upload(
        "project-1", "run-1", "worker-1", "model.joblib",
        "application/octet-stream", hashlib.sha256(payload).hexdigest(), len(payload),
    )
    with pytest.raises(LookupError):
        artifacts.verify_upload("project-2", "run-1", upload["artifact"]["id"], "worker-1")
    with pytest.raises(LookupError):
        artifacts.verify_upload("project-1", "run-1", upload["artifact"]["id"], "worker-2")


def test_artifact_upload_validates_digest_size_and_extension(artifact_context):
    payload, _ = artifact_context
    with pytest.raises(ValueError, match="SHA-256"):
        artifacts.create_upload("p", "r", "w", "model.joblib", "application/octet-stream", "bad", len(payload))
    with pytest.raises(ValueError, match="size"):
        artifacts.create_upload("p", "r", "w", "model.joblib", "application/octet-stream", hashlib.sha256(payload).hexdigest(), 0)
    with pytest.raises(ValueError, match="extension"):
        artifacts.create_upload("p", "r", "w", "model.exe", "application/octet-stream", hashlib.sha256(payload).hexdigest(), len(payload))


def test_artifact_verification_rejects_wrong_size_or_signed_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "FOUNDRY_LOCAL", False)
    payload = b"model payload"
    monkeypatch.setattr(artifacts, "DATABASE_PATH", tmp_path / "artifact-mismatch.db")
    monkeypatch.setattr(artifacts, "R2_BUCKET", "test-artifacts")

    class WrongMetadataClient(FakeR2Client):
        def head_object(self, Bucket, Key):
            return {"ContentLength": len(self.payload), "Metadata": {"sha256": "0" * 64}}

    monkeypatch.setattr(artifacts, "_r2_client", lambda: WrongMetadataClient(payload))
    upload = artifacts.create_upload(
        "p", "r", "w", "model.joblib", "application/octet-stream",
        hashlib.sha256(payload).hexdigest(), len(payload),
    )
    with pytest.raises(ValueError, match="did not match"):
        artifacts.verify_upload("p", "r", upload["artifact"]["id"], "w")
    assert artifacts.list_run_artifacts("r")[0]["status"] == "rejected"
