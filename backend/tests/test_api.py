from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def _auth_headers(monkeypatch):
    import uuid
    from app.services import auth as auth_service
    monkeypatch.setattr(auth_service, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)
    tokens = auth_service.register_user(
        f"test-{uuid.uuid4()}@example.test", "PolyGen-test-password-123!", "Test User"
    )
    return {"Authorization": "Bearer " + tokens["access_token"]}

def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_provider_status_does_not_leak_secrets():
    response = client.get("/api/providers")
    assert response.status_code == 200
    body = response.json()
    assert "active_provider" in body
    assert "HF_TOKEN" not in str(body)
    assert "R2_SECRET_ACCESS_KEY" not in str(body)

def test_job_validation():
    response = client.post("/api/jobs", json={"prompt": "tiny"})
    assert response.status_code == 422

def test_job_creation_and_polling(monkeypatch):
    import app.api.routes as routes

    def fake_run_generation(job_id, prompt):
        return None

    monkeypatch.setattr(routes, "run_generation", fake_run_generation)
    response = client.post("/api/jobs", json={"prompt": "A small low-poly robot"})
    assert response.status_code == 202
    job = response.json()
    assert job["provider"] in {"huggingface_space", "demo", "shap_e", "shap-e"}
    polled = client.get(f"/api/jobs/{job['id']}")
    assert polled.status_code == 200
    assert polled.json()["prompt"] == "A small low-poly robot"
    assert polled.json()["input_type"] == "text"

def test_unknown_job_is_404():
    response = client.get("/api/jobs/not-a-real-job")
    assert response.status_code == 404

def test_asset_list_shape():
    response = client.get("/api/assets")
    assert response.status_code == 200
    assert isinstance(response.json()["items"], list)

def test_asset_path_rejects_traversal():
    from app.services.storage import get_asset_path
    import pytest
    with pytest.raises(ValueError):
        get_asset_path("../secrets.txt")

def test_foundry_run_api_queues_and_lists(monkeypatch):
    import app.api.routes as routes

    queued = {
        "id": "run-123",
        "model_id": "model-123",
        "dataset_id": "dataset-123",
        "status": "queued",
        "parameters": {"epochs": 2},
    }
    monkeypatch.setattr(routes.foundry_runs_service, "create_run", lambda **kwargs: queued)
    monkeypatch.setattr(routes.foundry_runs_service, "list_runs", lambda **kwargs: [queued])
    monkeypatch.setattr(routes, "require_model_access", lambda *args, **kwargs: "project-123")
    monkeypatch.setattr(routes, "require_dataset_access", lambda *args, **kwargs: "project-123")
    monkeypatch.setattr(routes, "require_project_access", lambda *args, **kwargs: "owner")
    headers = _auth_headers(monkeypatch)

    created = client.post(
        "/api/foundry/runs",
        json={"model_id": "model-123", "dataset_id": "dataset-123", "parameters": {"epochs": 2}},
        headers=headers,
    )
    assert created.status_code == 202
    assert created.json()["status"] == "queued"

    listed = client.get("/api/foundry/runs?project_id=project-123&status=queued", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == "run-123"

def test_foundry_run_api_cancel_maps_missing_and_running(monkeypatch):
    import app.api.routes as routes

    monkeypatch.setattr(routes.foundry_runs_service, "cancel_run", lambda run_id: None)
    monkeypatch.setattr(routes, "require_run_access", lambda *args, **kwargs: "owner")
    headers = _auth_headers(monkeypatch)
    missing = client.post("/api/foundry/runs/missing/cancel", headers=headers)
    assert missing.status_code == 404

    def running_run(_):
        raise ValueError("Only queued experiments can be cancelled")

    monkeypatch.setattr(routes.foundry_runs_service, "cancel_run", running_run)
    conflict = client.post("/api/foundry/runs/run-123/cancel", headers=headers)
    assert conflict.status_code == 409

def test_cors_preflight_allows_foundry_model_patch():
    response = client.options(
        "/api/foundry/models/model-123",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "PATCH" in response.headers["access-control-allow-methods"]

def test_foundry_tracking_api_fails_closed_without_worker_token(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "")
    response = client.post(
        "/api/foundry/runs/run-1/events",
        json={"worker_id": "worker-a", "lease_token": "x" * 32, "message": "started"},
    )
    assert response.status_code == 503

def test_foundry_tracking_api_rejects_invalid_worker_token(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "configured-secret")
    response = client.post(
        "/api/foundry/runs/run-1/events",
        headers={"X-PolyGen-Worker-Token": "wrong-secret"},
        json={"worker_id": "worker-a", "lease_token": "x" * 32, "message": "started"},
    )
    assert response.status_code == 401

def test_foundry_tracking_api_requires_worker_token(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "configured-secret")
    response = client.post(
        "/api/foundry/runs/run-1/events",
        json={"worker_id": "worker-a", "lease_token": "x" * 32, "message": "started"},
    )
    assert response.status_code == 401


def test_foundry_project_api_requires_authentication():
    response = client.get("/api/foundry/projects")
    assert response.status_code == 401


def test_foundry_model_list_requires_project_id_and_authentication():
    response = client.get("/api/foundry/models")
    assert response.status_code == 401
