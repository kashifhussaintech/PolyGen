from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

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
