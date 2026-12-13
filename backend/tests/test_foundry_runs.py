import hashlib

import pytest
from fastapi.testclient import TestClient

from app.services import foundry, foundry_datasets, foundry_runs


def test_local_artifact_upload_requires_current_lease_and_verified_bytes(run_context, monkeypatch):
    from app.api import routes
    from app.main import app
    from app.services import foundry_artifacts

    _, model = run_context
    monkeypatch.setattr(routes, "FOUNDRY_WORKER_TOKEN", "test-worker-token")
    monkeypatch.setattr(foundry_artifacts, "FOUNDRY_LOCAL_TREES", True)
    monkeypatch.setattr(foundry_artifacts, "DATABASE_PATH", foundry_runs.DATABASE_PATH)
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    client = TestClient(app)
    headers = {"X-PolyGen-Worker-Token": "test-worker-token", "X-PolyGen-Lease-Token": claim["lease_token"]}
    lease = {"worker_id": "worker-a", "lease_token": claim["lease_token"]}
    data = b'{"format":"polygen.tree.v1"}'
    response = client.post(
        f"/api/foundry/runs/{run['id']}/artifacts",
        headers=headers,
        json={**lease, "filename": "served-tree.json", "size_bytes": len(data),
              "sha256": hashlib.sha256(data).hexdigest()},
    )
    assert response.status_code == 201
    artifact = response.json()["artifact"]
    assert artifact["storage_provider"] == "sqlite"
    artifact_url = f"/api/foundry/runs/{run['id']}/artifacts/{artifact['id']}"
    content_url = artifact_url + "/content"
    params = {"worker_id": "worker-a"}

    invalid_lease = {**headers, "X-PolyGen-Lease-Token": "x" * 32}
    assert client.put(content_url, params=params, headers=invalid_lease, content=data).status_code == 403
    assert client.put(content_url, params=params, headers=headers, content=data + b"x").status_code == 413
    assert client.put(content_url, params=params, headers=headers, content=b"x" * len(data)).status_code == 422
    assert client.post(artifact_url + "/verify", headers=headers, json=lease).status_code == 409
    for _ in range(2):
        assert client.put(content_url, params=params, headers=headers, content=data).status_code == 204
    verified = client.post(artifact_url + "/verify", headers=headers, json=lease)
    assert verified.status_code == 200
    assert verified.json()["verified"] is True
    with foundry_artifacts.open_artifact(verified.json()["artifact"]) as stream:
        assert stream.read() == data
    with foundry_runs._connect() as con:
        con.execute("UPDATE foundry_experiment_runs SET lease_expires_at=? WHERE id=?",
                    ("2000-01-01T00:00:00+00:00", run["id"]))
    assert client.put(content_url, params=params, headers=headers, content=data).status_code == 403


@pytest.fixture
def run_context(tmp_path, monkeypatch):
    database = tmp_path / "runs.db"
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_datasets, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_runs, "DATABASE_PATH", database)
    project = foundry.create_project("Run tests")
    model = foundry.create_model(
        name="Tabular baseline",
        task_type="classification",
        framework="scikit-learn",
        project_id=project["id"],
    )
    monkeypatch.setattr(
        foundry_datasets,
        "get_dataset",
        lambda dataset_id: {
            "id": dataset_id,
            "project_id": project["id"],
            "status": "ready",
        } if dataset_id == "dataset-1" else None,
    )
    return project, model


def test_local_fallback_targets_only_submitted_run(run_context, monkeypatch, tmp_path):
    import asyncio
    import hashlib
    from fastapi import BackgroundTasks
    from app.services import foundry_artifacts, local_foundry

    _, model = run_context
    monkeypatch.setattr(local_foundry, "FOUNDRY_LOCAL", True)
    monkeypatch.setattr(foundry_artifacts, "FOUNDRY_LOCAL", True)
    monkeypatch.setattr(foundry_artifacts, "DATABASE_PATH", foundry_runs.DATABASE_PATH)
    monkeypatch.setattr(local_foundry.foundry_automations, "trigger_event", lambda *a, **kw: None)
    source = tmp_path / "data.csv"
    source.write_text("x,target\n1,yes\n")
    metadata = {"sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    monkeypatch.setattr(foundry_datasets, "get_dataset_file", lambda _: (source, metadata))
    monkeypatch.setattr(local_foundry, "TRAINER", source)

    def train(context, path, output):
        assert path == source
        output.write_bytes(b"test model")
        return {"accuracy": 0.9}, output

    monkeypatch.setattr(local_foundry, "_trainer", lambda: train)
    older, current = [foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1") for _ in range(2)]
    tasks = BackgroundTasks()
    assert local_foundry.schedule(current, tasks)["local"]
    asyncio.run(tasks())
    assert foundry_runs.get_run(older["id"])["status"] == "queued"
    result = foundry_runs.get_run(current["id"])
    assert result["status"] == "succeeded"
    assert result["artifact_uri"].startswith("polygen-local://")
    monkeypatch.setattr(local_foundry, "FOUNDRY_LOCAL", False)
    assert local_foundry.schedule(older, BackgroundTasks()) == older


def test_run_is_persisted_as_queued_with_immutable_parameters(run_context):
    project, model = run_context
    run = foundry_runs.create_run(
        model_id=model["id"], dataset_id="dataset-1", parameters={"epochs": 3, "seed": 7}
    )
    assert run["status"] == "queued"
    assert run["project_id"] == project["id"]
    assert run["parameters"] == {"epochs": 3, "seed": 7}
    assert foundry_runs.get_run(run["id"])["parameters"]["epochs"] == 3


def test_run_rejects_missing_model_or_dataset(run_context):
    _, model = run_context
    with pytest.raises(LookupError, match="model"):
        foundry_runs.create_run(model_id="missing", dataset_id="dataset-1")
    with pytest.raises(LookupError, match="dataset"):
        foundry_runs.create_run(model_id=model["id"], dataset_id="missing")


def test_run_requires_same_project_and_ready_dataset(run_context, monkeypatch):
    _, model = run_context
    monkeypatch.setattr(
        foundry_datasets, "get_dataset",
        lambda _: {"id": "dataset-2", "project_id": "another-project", "status": "ready"},
    )
    with pytest.raises(ValueError, match="same project"):
        foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-2")
    monkeypatch.setattr(
        foundry_datasets, "get_dataset",
        lambda _: {"id": "dataset-3", "project_id": model["project_id"], "status": "needs_review"},
    )
    with pytest.raises(ValueError, match="pass validation"):
        foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-3")


def test_run_parameters_must_be_bounded_json(run_context):
    _, model = run_context
    with pytest.raises(ValueError, match="valid JSON"):
        foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1", parameters={"bad": object()})
    with pytest.raises(ValueError, match="50 KB"):
        foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1", parameters={"large": "x" * 51_000})


def test_worker_claim_is_atomic_and_run_can_only_be_claimed_once(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claimed = foundry_runs.claim_next_run("worker-a")
    assert claimed["lease_token"]
    assert "lease_token" not in foundry_runs.get_run(run["id"])
    assert claimed["id"] == run["id"]
    assert claimed["status"] == "running"
    assert claimed["worker_id"] == "worker-a"
    assert claimed["attempt"] == 1
    assert foundry_runs.claim_next_run("worker-b") is None


def test_only_owning_worker_can_complete_run(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    with pytest.raises(PermissionError):
        foundry_runs.complete_run(run["id"], "worker-b", {"accuracy": 0.9}, lease_token=claim["lease_token"])
    with pytest.raises(PermissionError, match="lease token"):
        foundry_runs.complete_run(run["id"], "worker-a", {"accuracy": 0.9})
    completed = foundry_runs.complete_run(
        run["id"], "worker-a", {"accuracy": 0.9}, "r2://models/model-1",
        lease_token=claim["lease_token"],
    )
    assert completed["status"] == "succeeded"
    assert completed["metrics"] == {"accuracy": 0.9}
    assert completed["artifact_uri"] == "r2://models/model-1"
    assert completed["finished_at"]


def test_metrics_must_be_finite_numeric_values(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    with pytest.raises(ValueError, match="numeric"):
        foundry_runs.complete_run(run["id"], "worker-a", {"label": "great"}, lease_token=claim["lease_token"])
    with pytest.raises(ValueError, match="finite"):
        foundry_runs.complete_run(run["id"], "worker-a", {"loss": float("nan")}, lease_token=claim["lease_token"])


def test_worker_failure_is_recorded_and_bounded(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    failed = foundry_runs.fail_run(run["id"], "worker-a", "provider unavailable", lease_token=claim["lease_token"])
    assert failed["status"] == "failed"
    assert failed["error"] == "provider unavailable"
    assert failed["finished_at"]


def test_queued_cancel_and_running_cooperative_cancel(run_context):
    _, model = run_context
    queued = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    cancelled = foundry_runs.cancel_run(queued["id"])
    assert cancelled["status"] == "cancelled"
    running = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    requested = foundry_runs.cancel_run(running["id"])
    assert requested["status"] == "running"
    assert requested["cancel_requested"] is True
    assert foundry_runs.is_cancel_requested(running["id"], "worker-a", claim["lease_token"]) is True
    acknowledged = foundry_runs.acknowledge_cancel(running["id"], "worker-a", claim["lease_token"])
    assert acknowledged["status"] == "cancelled"


def test_run_listing_filters_and_validates_limits(run_context):
    project, model = run_context
    foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    foundry_runs.cancel_run(run["id"])
    assert len(foundry_runs.list_runs(project_id=project["id"], status="queued")) == 1
    assert len(foundry_runs.list_runs(model_id=model["id"], status="cancelled")) == 1
    with pytest.raises(ValueError, match="status"):
        foundry_runs.list_runs(status="unknown")
    with pytest.raises(ValueError, match="limit"):
        foundry_runs.list_runs(limit=0)


def test_worker_heartbeat_rejects_wrong_and_expired_lease(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a", lease_seconds=30)
    with pytest.raises(PermissionError, match="lease token"):
        foundry_runs.heartbeat_run(run["id"], "worker-a", "wrong-lease-token")
    heartbeat = foundry_runs.heartbeat_run(run["id"], "worker-a", claim["lease_token"], lease_seconds=60)
    assert heartbeat["heartbeat_at"]
    assert heartbeat["lease_expires_at"] > claim["lease_expires_at"]

    with foundry_runs._connect() as con:
        con.execute(
            "UPDATE foundry_experiment_runs SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", run["id"]),
        )
    with pytest.raises(PermissionError, match="expired"):
        foundry_runs.heartbeat_run(run["id"], "worker-a", claim["lease_token"])


def test_expired_worker_lease_is_requeued_then_failed_after_max_attempts(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    first = foundry_runs.claim_next_run("worker-a")
    with foundry_runs._connect() as con:
        con.execute(
            "UPDATE foundry_experiment_runs SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", run["id"]),
        )
    assert foundry_runs.recover_expired_runs() == {"requeued": 1, "failed": 0}
    assert foundry_runs.get_run(run["id"])["status"] == "queued"

    second = foundry_runs.claim_next_run("worker-b")
    assert second["attempt"] == 2
    with foundry_runs._connect() as con:
        con.execute(
            "UPDATE foundry_experiment_runs SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", run["id"]),
        )
    assert foundry_runs.recover_expired_runs(max_attempts=2) == {"requeued": 0, "failed": 1}
    assert foundry_runs.get_run(run["id"])["status"] == "failed"
    with pytest.raises(PermissionError):
        foundry_runs.heartbeat_run(run["id"], "worker-a", first["lease_token"])


def test_worker_lease_duration_is_bounded(run_context):
    _, model = run_context
    with pytest.raises(ValueError, match="between"):
        foundry_runs.claim_next_run("worker-a", lease_seconds=10)



def test_worker_capability_pairs_do_not_form_cross_product(run_context):
    project, sklearn_model = run_context
    transformer_model = foundry.create_model(
        name="Text classifier",
        task_type="text-classification",
        framework="transformers",
        project_id=project["id"],
        base_model="distilbert-base-uncased",
        configuration={"text_column": "text", "target_column": "label"},
    )
    transformer_run = foundry_runs.create_run(
        model_id=transformer_model["id"], dataset_id="dataset-1"
    )
    sklearn_run = foundry_runs.create_run(
        model_id=sklearn_model["id"], dataset_id="dataset-1"
    )

    sklearn_claim = foundry_runs.claim_next_run(
        "sklearn-worker",
        capabilities=[
            {"framework": "scikit-learn", "task_type": "classification"},
            {"framework": "scikit-learn", "task_type": "regression"},
        ],
    )
    assert sklearn_claim["id"] == sklearn_run["id"]

    transformer_claim = foundry_runs.claim_next_run(
        "transformer-worker",
        capabilities=[
            {"framework": "transformers", "task_type": "text-classification"},
        ],
    )
    assert transformer_claim["id"] == transformer_run["id"]
