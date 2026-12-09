import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.services import auth


def _headers(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "promotion-auth.db")
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "promotion-api-test-secret-" + "x" * 32)
    tokens = auth.register_user(
        "promotion-" + str(uuid.uuid4()) + "@example.test",
        "Promotion-api-password-123!",
        "Promotion Tester",
    )
    return {"Authorization": "Bearer " + tokens["access_token"]}


def test_run_promotion_requires_success_and_verified_artifact(tmp_path, monkeypatch):
    import app.api.routes as routes

    headers = _headers(tmp_path, monkeypatch)
    run = {
        "id": "run-promote-1",
        "project_id": "project-promote-1",
        "model_id": "model-promote-1",
        "status": "succeeded",
        "artifact_uri": "r2://polygen/project/run/model.joblib",
        "metrics": {"accuracy": 0.9},
    }
    artifact = {
        "id": "artifact-promote-1",
        "worker_id": "worker-promote-1",
        "uri": run["artifact_uri"],
        "status": "verified",
    }
    monkeypatch.setattr(routes, "require_run_access", lambda *args, **kwargs: "editor")
    monkeypatch.setattr(routes.foundry_runs_service, "get_run", lambda run_id: run)
    monkeypatch.setattr(routes.foundry_artifacts_service, "list_run_artifacts", lambda run_id: [artifact])
    monkeypatch.setattr(
        routes.foundry_artifacts_service, "verify_upload",
        lambda project_id, run_id, artifact_id, worker_id: artifact,
    )
    monkeypatch.setattr(
        routes.foundry_service, "get_model",
        lambda model_id: {"id": model_id, "project_id": run["project_id"]},
    )
    monkeypatch.setattr(
        routes.foundry_service, "create_model_version",
        lambda model_id, notes, **kwargs: {"id": "version-1", "model_id": model_id, "version": 1, **kwargs},
    )
    monkeypatch.setattr(routes.foundry_service, "update_model", lambda *args, **kwargs: None)

    client = TestClient(app)
    response = client.post(
        "/api/foundry/runs/run-promote-1/promote",
        headers=headers,
        json={"notes": "Promote verified baseline"},
    )
    assert response.status_code == 201
    assert response.json()["artifact_id"] == "artifact-promote-1"
    assert response.json()["source_run_id"] == "run-promote-1"


def test_run_promotion_rejects_unverified_artifact(tmp_path, monkeypatch):
    import app.api.routes as routes

    headers = _headers(tmp_path, monkeypatch)
    run = {
        "id": "run-promote-2",
        "project_id": "project-promote-2",
        "model_id": "model-promote-2",
        "status": "succeeded",
        "artifact_uri": "r2://polygen/project/run/model.joblib",
        "metrics": {"accuracy": 0.9},
    }
    monkeypatch.setattr(routes, "require_run_access", lambda *args, **kwargs: "editor")
    monkeypatch.setattr(routes.foundry_runs_service, "get_run", lambda run_id: run)
    monkeypatch.setattr(
        routes.foundry_artifacts_service, "list_run_artifacts",
        lambda run_id: [{"id": "pending-artifact", "uri": run["artifact_uri"], "status": "pending"}],
    )
    client = TestClient(app)
    response = client.post(
        "/api/foundry/runs/run-promote-2/promote",
        headers=headers,
        json={"notes": "This must not be promoted"},
    )
    assert response.status_code == 409



def test_run_promotion_rejects_artifact_changed_after_completion(tmp_path, monkeypatch):
    import app.api.routes as routes

    headers = _headers(tmp_path, monkeypatch)
    run = {
        "id": "run-promote-tampered",
        "project_id": "project-promote-tampered",
        "model_id": "model-promote-tampered",
        "status": "succeeded",
        "artifact_uri": "r2://polygen/project/run/model.joblib",
        "metrics": {"accuracy": 0.9},
    }
    artifact = {
        "id": "artifact-tampered",
        "worker_id": "worker-promote-tampered",
        "uri": run["artifact_uri"],
        "status": "verified",
    }
    monkeypatch.setattr(routes, "require_run_access", lambda *args, **kwargs: "editor")
    monkeypatch.setattr(routes.foundry_runs_service, "get_run", lambda run_id: run)
    monkeypatch.setattr(routes.foundry_artifacts_service, "list_run_artifacts", lambda run_id: [artifact])

    def reject_changed_bytes(*args, **kwargs):
        raise ValueError("Artifact content failed SHA-256 verification")

    monkeypatch.setattr(routes.foundry_artifacts_service, "verify_upload", reject_changed_bytes)
    client = TestClient(app)
    response = client.post(
        "/api/foundry/runs/run-promote-tampered/promote",
        headers=headers,
        json={"notes": "This must not be promoted"},
    )
    assert response.status_code == 409
    assert "integrity check" in response.json()["detail"]
