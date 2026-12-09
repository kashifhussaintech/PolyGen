import pytest

from app.services import foundry, foundry_datasets, foundry_runs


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
    assert claimed["id"] == run["id"]
    assert claimed["status"] == "running"
    assert claimed["worker_id"] == "worker-a"
    assert claimed["attempt"] == 1
    assert foundry_runs.claim_next_run("worker-b") is None


def test_only_owning_worker_can_complete_run(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    foundry_runs.claim_next_run("worker-a")
    with pytest.raises(PermissionError):
        foundry_runs.complete_run(run["id"], "worker-b", {"accuracy": 0.9})
    completed = foundry_runs.complete_run(
        run["id"], "worker-a", {"accuracy": 0.9}, "r2://models/model-1"
    )
    assert completed["status"] == "succeeded"
    assert completed["metrics"] == {"accuracy": 0.9}
    assert completed["artifact_uri"] == "r2://models/model-1"
    assert completed["finished_at"]


def test_metrics_must_be_finite_numeric_values(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    foundry_runs.claim_next_run("worker-a")
    with pytest.raises(ValueError, match="numeric"):
        foundry_runs.complete_run(run["id"], "worker-a", {"label": "great"})
    with pytest.raises(ValueError, match="finite"):
        foundry_runs.complete_run(run["id"], "worker-a", {"loss": float("nan")})


def test_worker_failure_is_recorded_and_bounded(run_context):
    _, model = run_context
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    foundry_runs.claim_next_run("worker-a")
    failed = foundry_runs.fail_run(run["id"], "worker-a", "provider unavailable")
    assert failed["status"] == "failed"
    assert failed["error"] == "provider unavailable"
    assert failed["finished_at"]


def test_only_queued_runs_can_be_cancelled(run_context):
    _, model = run_context
    queued = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    cancelled = foundry_runs.cancel_run(queued["id"])
    assert cancelled["status"] == "cancelled"
    running = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    foundry_runs.claim_next_run("worker-a")
    with pytest.raises(ValueError, match="Only queued"):
        foundry_runs.cancel_run(running["id"])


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
