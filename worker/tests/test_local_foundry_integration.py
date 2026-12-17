"""Run the backend's local Foundry path with the actual CPU trainer.

From the repository root, with worker dependencies and pytest installed:
python -m pytest -q -s worker/tests/test_local_foundry_integration.py
"""
import hashlib
import json
from pathlib import Path


def test_local_training_and_verified_artifact(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "backend"))
    monkeypatch.setenv("POLYGEN_DATABASE_PATH", str(tmp_path / "foundry.db"))
    monkeypatch.setenv("POLYGEN_STORAGE_DIR", str(tmp_path / "assets"))
    monkeypatch.setenv("POLYGEN_API_BASE_URL", "")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    from app.services import foundry, foundry_artifacts as artifacts
    from app.services import foundry_datasets as datasets, foundry_runs as runs
    from app.services import foundry_automations, local_foundry

    for service in (foundry, artifacts, datasets, runs, foundry_automations):
        monkeypatch.setattr(service, "DATABASE_PATH", tmp_path / "foundry.db")
    monkeypatch.setattr(datasets, "DATASET_STORAGE_DIR", tmp_path / "datasets")
    monkeypatch.setattr(artifacts, "FOUNDRY_LOCAL", True)
    monkeypatch.setattr(local_foundry, "FOUNDRY_LOCAL", True)

    project = foundry.create_project("CPU integration check")
    model = foundry.create_model(project_id=project["id"], name="Size classifier",
                                 framework="scikit-learn", task_type="classification")
    rows = ["width,height,large"] + [f"{i},{i % 7},{int(i >= 50)}" for i in range(100)]
    dataset = datasets.register_dataset(
        project["id"], "sizes.csv", "\n".join(rows).encode(), model_id=model["id"]
    )
    run = runs.create_run(model_id=model["id"], dataset_id=dataset["id"],
                          parameters={"target_column": "large", "serve_tree": True,
                                      "random_state": 42, "test_size": 0.2})

    # Drive the scheduled task synchronously without starting a web server.
    class InlineTasks:
        def add_task(self, function, *args):
            function(*args)

    local_foundry.schedule(run, InlineTasks())

    result = runs.get_run(run["id"])
    assert result["status"] == "succeeded", result.get("error")
    metrics = result["metrics"]
    assert metrics["training_rows"] == 80
    assert metrics["validation_rows"] == 20
    assert metrics["accuracy"] >= 0.9
    artifact, = artifacts.list_run_artifacts(run["id"])
    assert artifact["status"] == "verified"
    assert artifact["verified_sha256"] == artifact["expected_sha256"]
    assert artifact["verified_size_bytes"] > 0
    assert artifact["uri"] == result["artifact_uri"]
    assert artifact["storage_provider"] == "sqlite"
    with artifacts.open_artifact(artifact) as stream:
        data = stream.read()
    assert hashlib.sha256(data).hexdigest() == artifact["verified_sha256"]
    tree = json.loads(data)
    assert tree["format"] == "polygen.tree.v1"
    assert tree["features"] == ["width", "height"]
    from app.services import foundry_serving as serving
    monkeypatch.setattr(serving, "DATABASE_PATH", tmp_path / "foundry.db")
    version = foundry.create_model_version(
        model["id"], artifact_id=artifact["id"], artifact_uri=artifact["uri"],
        source_run_id=run["id"], metrics=metrics,
    )
    assert serving.deploy(model["id"], version, "test-owner") == tree["features"]
    saved = serving.deployed(model["id"], version["id"])
    assert serving.predict(saved, {"width": 10, "height": 2}) == 0
    assert serving.predict(saved, {"width": 90, "height": 2}) == 1
    serving.withdraw(model["id"], version["id"], "test-owner")
    assert serving.deployed(model["id"], version["id"]) is None
    print("Synthetic classification:", metrics, "verified bytes:", len(data))
