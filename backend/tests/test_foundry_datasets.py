import hashlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

import app.api.routes as api_routes
import app.services.foundry as foundry
import app.services.foundry_datasets as datasets
import app.services.foundry_runs as foundry_runs
import app.services.auth as auth
import app.services.tenancy as tenancy
from app.main import app


@pytest.fixture
def foundry_client(tmp_path, monkeypatch, owner_headers):
    database = tmp_path / "foundry-test.db"
    storage = tmp_path / "datasets"
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(datasets, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_runs, "DATABASE_PATH", database)
    monkeypatch.setattr(datasets, "DATASET_STORAGE_DIR", storage)
    monkeypatch.setattr(auth, "DATABASE_PATH", database)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "dataset-test-auth-secret-" + "x" * 32)
    monkeypatch.setattr(tenancy, "DATABASE_PATH", database)
    project = foundry.create_project("Dataset test workspace")
    tokens = auth.register_user(
        "dataset-owner@example.test", "Dataset-owner-password-123!", "Dataset Owner"
    )
    tenancy.grant_project_role(project["id"], tokens["user"]["id"], "owner")
    client = TestClient(app)
    client.headers.update(owner_headers("dataset-owner@example.test", "Dataset-owner-password-123!"))
    return client, project, storage


def test_csv_upload_persists_schema_validation_and_preview(foundry_client):
    client, project, storage = foundry_client
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("training.csv", b"text,label\nhello,1\n,0\n", "text/csv")},
    )
    assert response.status_code == 201
    dataset = response.json()
    assert dataset["format"] == "csv"
    assert dataset["row_count"] == 2
    assert dataset["schema"]["column_count"] == 2
    assert dataset["validation"]["missing_value_count"] == 1
    assert dataset["status"] == "needs_review"
    assert len(dataset["preview"]) == 2
    content = b"text,label\nhello,1\n,0\n"
    assert dataset["sha256"] == hashlib.sha256(content).hexdigest()
    assert [column["name"] for column in dataset["columns"]] == ["text", "label"]
    transfer_path, transfer_metadata = datasets.get_dataset_file(dataset["id"])
    assert transfer_path.read_bytes() == content
    assert transfer_metadata["sha256"] == hashlib.sha256(content).hexdigest()
    assert list(storage.glob("*.csv"))

    listed = client.get("/api/foundry/datasets", params={"project_id": project["id"]})
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == dataset["id"]
    preview = client.get(f"/api/foundry/datasets/{dataset['id']}/preview")
    assert preview.status_code == 200
    assert preview.json()["rows"][0]["text"] == "hello"


@pytest.mark.parametrize(
    ("filename", "content", "expected_format"),
    [
        ("records.json", b'[{"name":"Ada","score":9},{"name":"Lin","score":10}]', "json"),
        ("records.jsonl", b'{"name":"Ada"}\n{"name":"Lin"}\n', "jsonl"),
    ],
)
def test_json_and_jsonl_formats_are_supported(foundry_client, filename, content, expected_format):
    client, project, _ = foundry_client
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": (filename, content, "application/json")},
    )
    assert response.status_code == 201
    assert response.json()["format"] == expected_format
    assert response.json()["row_count"] == 2


def test_upload_rejects_unsupported_extension(foundry_client):
    client, project, _ = foundry_client
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("payload.exe", b"not a dataset", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert "Unsupported dataset format" in response.json()["detail"]


def test_upload_rejects_malformed_jsonl_without_persisting(foundry_client):
    client, project, _ = foundry_client
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("broken.jsonl", b'{"ok":true}\nnot-json\n', "application/json")},
    )
    assert response.status_code == 422
    assert "line 2" in response.json()["detail"]
    assert client.get("/api/foundry/datasets", params={"project_id": project["id"]}).json()["items"] == []


def test_upload_requires_existing_project(foundry_client):
    client, _, _ = foundry_client
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": "missing-project"},
        files={"file": ("training.csv", b"x,y\n1,2\n", "text/csv")},
    )
    assert response.status_code == 404


def test_dataset_cannot_be_linked_to_a_model_in_another_project(foundry_client):
    client, project, _ = foundry_client
    other_project = foundry.create_project("Another workspace")
    model = foundry.create_model(
        name="Unrelated model",
        task_type="text-generation",
        framework="transformers",
        project_id=other_project["id"],
    )
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"], "model_id": model["id"]},
        files={"file": ("training.csv", b"text\nhello\n", "text/csv")},
    )
    assert response.status_code == 422
    assert "does not belong" in response.json()["detail"]


def test_upload_enforces_size_limit(foundry_client, monkeypatch):
    client, project, _ = foundry_client
    monkeypatch.setattr(datasets, "MAX_DATASET_BYTES", 16)
    response = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("large.csv", b"column\n12345678901234567890\n", "text/csv")},
    )
    assert response.status_code == 413


def test_preview_limit_is_bounded(foundry_client):
    client, project, _ = foundry_client
    uploaded = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("training.csv", b"x\n1\n2\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    response = client.get(
        f"/api/foundry/datasets/{dataset_id}/preview",
        params={"limit": 101},
    )
    assert response.status_code == 422


def test_legacy_dataset_hash_is_backfilled_from_stored_file(foundry_client):
    client, project, _ = foundry_client
    content = b"text,label\nhello,1\nworld,0\n"
    uploaded = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("legacy.csv", content, "text/csv")},
    )
    assert uploaded.status_code == 201
    dataset_id = uploaded.json()["id"]
    with sqlite3.connect(datasets.DATABASE_PATH) as con:
        con.execute("UPDATE foundry_datasets SET sha256=NULL WHERE id=?", (dataset_id,))

    dataset = datasets.get_dataset(dataset_id)
    expected = hashlib.sha256(content).hexdigest()
    assert dataset["sha256"] == expected
    with sqlite3.connect(datasets.DATABASE_PATH) as con:
        stored = con.execute(
            "SELECT sha256 FROM foundry_datasets WHERE id=?", (dataset_id,)
        ).fetchone()[0]
    assert stored == expected


def test_worker_context_and_download_include_dataset_hash_and_columns(foundry_client, monkeypatch):
    client, project, _ = foundry_client
    content = b"text,label\nhello,yes\nworld,no\n"
    uploaded = client.post(
        "/api/foundry/datasets",
        data={"project_id": project["id"]},
        files={"file": ("training.csv", content, "text/csv")},
    )
    assert uploaded.status_code == 201
    dataset = uploaded.json()
    model = foundry.create_model(
        name="Worker transfer model",
        task_type="text-generation",
        framework="transformers",
        project_id=project["id"],
        base_model="Qwen/Qwen2.5-1.5B",
    )
    run = foundry_runs.create_run(model_id=model["id"], dataset_id=dataset["id"])
    claim = foundry_runs.claim_next_run("dataset-transfer-worker")
    assert claim["id"] == run["id"]

    worker_secret = "dataset-transfer-worker-secret-1234567890"
    monkeypatch.setattr(api_routes, "FOUNDRY_WORKER_TOKEN", worker_secret)
    headers = {
        "X-PolyGen-Worker-Token": worker_secret,
        "X-PolyGen-Lease-Token": claim["lease_token"],
    }
    params = {"worker_id": "dataset-transfer-worker"}
    context = client.get(
        f"/api/foundry/workers/runs/{run['id']}/context",
        params=params,
        headers=headers,
    )
    assert context.status_code == 200
    expected_hash = hashlib.sha256(content).hexdigest()
    assert context.json()["dataset"]["sha256"] == expected_hash
    assert [column["name"] for column in context.json()["dataset"]["columns"]] == ["text", "label"]

    download = client.get(
        f"/api/foundry/workers/runs/{run['id']}/dataset",
        params=params,
        headers=headers,
    )
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["x-polygen-dataset-sha256"] == expected_hash
