from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_provider_status_does_not_leak_secrets(owner_headers):
    response = client.get("/api/providers", headers=owner_headers())
    assert response.status_code == 200
    body = response.json()
    assert "active_provider" in body
    assert "HF_TOKEN" not in str(body)
    assert "R2_SECRET_ACCESS_KEY" not in str(body)

def test_job_validation(owner_headers):
    response = client.post("/api/jobs", headers=owner_headers(), json={"prompt": "tiny"})
    assert response.status_code == 422


def test_validation_errors_do_not_echo_submitted_data(owner_headers):
    private_prompt = "private-prompt-marker"
    response = client.post("/api/jobs", headers=owner_headers(),
                           json={"prompt": [private_prompt]})
    assert response.status_code == 422
    assert private_prompt not in response.text
    assert response.json()["detail"][0]["loc"][-1] == "prompt"

def test_job_creation_and_polling(monkeypatch, owner_headers):
    import app.api.routes as routes

    def fake_run_generation(job_id, prompt):
        return None

    monkeypatch.setattr(routes, "run_generation", fake_run_generation)
    headers = owner_headers()
    response = client.post("/api/jobs", headers=headers, json={"prompt": "A small low-poly robot"})
    assert response.status_code == 202
    job = response.json()
    assert job["provider"] in {"huggingface_space", "demo", "shap_e", "shap-e"}
    polled = client.get(f"/api/jobs/{job['id']}", headers=headers)
    assert polled.status_code == 200
    assert polled.json()["prompt"] == "A small low-poly robot"
    assert polled.json()["input_type"] == "text"

def test_unknown_job_is_404(owner_headers):
    response = client.get("/api/jobs/not-a-real-job", headers=owner_headers())
    assert response.status_code == 404

def test_asset_list_shape(owner_headers):
    response = client.get("/api/assets", headers=owner_headers())
    assert response.status_code == 200
    assert isinstance(response.json()["items"], list)

def test_asset_path_rejects_traversal():
    from app.services.storage import get_asset_path
    import pytest
    with pytest.raises(ValueError):
        get_asset_path("../secrets.txt")

def test_foundry_run_api_queues_and_lists(monkeypatch, owner_headers):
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
    headers = owner_headers()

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

def test_foundry_run_api_cancel_maps_missing_and_running(monkeypatch, owner_headers):
    import app.api.routes as routes

    monkeypatch.setattr(routes.foundry_runs_service, "cancel_run", lambda run_id: None)
    monkeypatch.setattr(routes, "require_run_access", lambda *args, **kwargs: "owner")
    headers = owner_headers()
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


def test_worker_completion_requires_artifact_id(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "configured-worker-secret")
    response = client.post(
        "/api/foundry/runs/run-123/complete",
        headers={"X-PolyGen-Worker-Token": "configured-worker-secret"},
        json={
            "worker_id": "worker-a",
            "lease_token": "x" * 32,
            "metrics": {"accuracy": 0.95},
        },
    )
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "artifact_id"]
    assert error["type"] == "missing"


def test_worker_completion_rechecks_verified_artifact_bytes(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "configured-worker-secret")
    monkeypatch.setattr(
        routes.foundry_runs_service,
        "get_leased_run",
        lambda run_id, worker_id, lease_token: {
            "id": run_id, "project_id": "project-123", "model_id": "model-123"
        },
    )
    verified = {
        "id": "artifact-123",
        "worker_id": "worker-a",
        "uri": "r2://polygen/models/model.joblib",
        "status": "verified",
    }
    verification_calls = []
    def verify(project_id, run_id, artifact_id, worker_id):
        verification_calls.append((project_id, run_id, artifact_id, worker_id))
        return verified
    monkeypatch.setattr(routes.foundry_artifacts_service, "verify_upload", verify)
    completed = {
        "id": "run-123",
        "project_id": "project-123",
        "model_id": "model-123",
        "metrics": {"accuracy": 0.95},
        "status": "succeeded",
    }
    monkeypatch.setattr(routes.foundry_runs_service, "complete_run", lambda *args, **kwargs: completed)
    monkeypatch.setattr(routes.foundry_automations_service, "trigger_event", lambda *args, **kwargs: [])
    response = client.post(
        "/api/foundry/runs/run-123/complete",
        headers={"X-PolyGen-Worker-Token": "configured-worker-secret"},
        json={
            "worker_id": "worker-a",
            "lease_token": "x" * 32,
            "metrics": {"accuracy": 0.95},
            "artifact_id": "artifact-123",
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"
    assert verification_calls == [("project-123", "run-123", "artifact-123", "worker-a")]


def test_worker_run_claim_requires_explicit_capabilities(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "worker-secret-for-claim-tests")
    response = client.post(
        "/api/foundry/workers/runs/claim",
        headers={"X-PolyGen-Worker-Token": "worker-secret-for-claim-tests"},
        json={"worker_id": "worker-test"},
    )
    assert response.status_code == 422


def test_worker_run_claim_passes_declared_capabilities(monkeypatch):
    import app.api.routes as routes
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "worker-secret-for-claim-tests")
    seen = {}
    monkeypatch.setattr(
        routes.foundry_runs_service,
        "claim_next_run",
        lambda worker_id, lease_seconds, capabilities: seen.update({
            "worker_id": worker_id,
            "lease_seconds": lease_seconds,
            "capabilities": capabilities,
        }) or None,
    )
    response = client.post(
        "/api/foundry/workers/runs/claim",
        headers={"X-PolyGen-Worker-Token": "worker-secret-for-claim-tests"},
        json={
            "worker_id": "sklearn-worker",
            "lease_seconds": 120,
            "capabilities": [
                {"framework": "scikit-learn", "task_type": "classification"},
                {"framework": "scikit-learn", "task_type": "regression"},
            ],
        },
    )
    assert response.status_code == 200
    assert seen == {
        "worker_id": "sklearn-worker",
        "lease_seconds": 120,
        "capabilities": [
            {"framework": "scikit-learn", "task_type": "classification"},
            {"framework": "scikit-learn", "task_type": "regression"},
        ],
    }
