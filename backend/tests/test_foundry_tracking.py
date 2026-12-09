import pytest

from app.services import foundry, foundry_datasets, foundry_runs, foundry_tracking


@pytest.fixture
def tracked_run(tmp_path, monkeypatch):
    database = tmp_path / "tracking.db"
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_datasets, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_runs, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_tracking.foundry_runs, "DATABASE_PATH", database)
    project = foundry.create_project("Tracking tests")
    model = foundry.create_model(
        name="Tracked model", task_type="classification",
        framework="scikit-learn", project_id=project["id"],
    )
    monkeypatch.setattr(
        foundry_datasets, "get_dataset",
        lambda dataset_id: {
            "id": dataset_id, "project_id": project["id"], "status": "ready"
        } if dataset_id == "dataset-1" else None,
    )
    run = foundry_runs.create_run(model_id=model["id"], dataset_id="dataset-1")
    claim = foundry_runs.claim_next_run("worker-a")
    return run, "worker-a", claim["lease_token"]


def test_tracking_records_events_metrics_and_checkpoint_history(tracked_run):
    run, worker, lease_token = tracked_run
    event = foundry_tracking.record_event(
        run["id"], worker, "info", "Training started", {"epoch": 1}, lease_token=lease_token
    )
    metric = foundry_tracking.record_metrics(
        run["id"], worker, 1, {"loss": 0.82, "accuracy": 0.71}, lease_token=lease_token
    )
    checkpoint = foundry_tracking.record_checkpoint(
        run["id"], worker, "epoch-1", 1, "r2://polygen/checkpoints/run/epoch-1",
        {"loss": 0.82}, lease_token=lease_token,
    )
    history = foundry_tracking.get_tracking(run["id"])
    assert event["message"] == "Training started"
    assert metric["metrics"]["loss"] == 0.82
    assert checkpoint["artifact_uri"].startswith("r2://")
    assert history["events"][0]["metadata"] == {"epoch": 1}
    assert history["metrics"][0]["step"] == 1
    assert history["checkpoints"][0]["name"] == "epoch-1"


def test_tracking_rejects_non_owner_and_completed_runs(tracked_run):
    run, _, lease_token = tracked_run
    with pytest.raises(PermissionError):
        foundry_tracking.record_event(run["id"], "other-worker", "info", "nope")
    foundry_runs.complete_run(run["id"], "worker-a", {"accuracy": 0.8}, lease_token=lease_token)
    with pytest.raises(PermissionError, match="lease token"):
        foundry_tracking.record_event(run["id"], "worker-a", "info", "too late", lease_token=lease_token)


def test_tracking_validates_event_payloads_and_levels(tracked_run):
    run, worker, lease_token = tracked_run
    with pytest.raises(ValueError, match="level"):
        foundry_tracking.record_event(run["id"], worker, "debug", "message", lease_token=lease_token)
    with pytest.raises(ValueError, match="message"):
        foundry_tracking.record_event(run["id"], worker, "info", "", lease_token=lease_token)
    with pytest.raises(ValueError, match="valid JSON"):
        foundry_tracking.record_event(run["id"], worker, "info", "message", {"bad": object()}, lease_token=lease_token)


def test_tracking_metrics_are_finite_numeric_and_unique_per_step(tracked_run):
    run, worker, lease_token = tracked_run
    with pytest.raises(ValueError, match="numeric"):
        foundry_tracking.record_metrics(run["id"], worker, 1, {"label": "good"}, lease_token=lease_token)
    with pytest.raises(ValueError, match="finite"):
        foundry_tracking.record_metrics(run["id"], worker, 1, {"loss": float("nan")}, lease_token=lease_token)
    foundry_tracking.record_metrics(run["id"], worker, 1, {"loss": 0.4}, lease_token=lease_token)
    with pytest.raises(ValueError, match="already"):
        foundry_tracking.record_metrics(run["id"], worker, 1, {"loss": 0.3}, lease_token=lease_token)


def test_tracking_checkpoint_requires_durable_uri_and_unique_identity(tracked_run):
    run, worker, lease_token = tracked_run
    with pytest.raises(ValueError, match="URI"):
        foundry_tracking.record_checkpoint(run["id"], worker, "bad", 1, "../weights.bin", lease_token=lease_token)
    foundry_tracking.record_checkpoint(run["id"], worker, "best", 1, "https://storage.example/model.bin", lease_token=lease_token)
    with pytest.raises(ValueError, match="already"):
        foundry_tracking.record_checkpoint(run["id"], worker, "best", 1, "https://storage.example/model.bin", lease_token=lease_token)


def test_tracking_limits_and_unknown_run(tracked_run):
    run, _, lease_token = tracked_run
    assert foundry_tracking.get_tracking("missing") is None
    with pytest.raises(ValueError, match="limit"):
        foundry_tracking.get_tracking(run["id"], 0)
