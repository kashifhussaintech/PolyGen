import app.services.foundry as foundry


def use_temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(foundry, "DATABASE_PATH", tmp_path / "foundry-test.db")


def test_catalog_covers_initial_model_families():
    ids = {item["id"] for item in foundry.catalog()}
    assert {"llm", "vision", "image-generation", "audio", "tabular", "3d"} <= ids


def test_project_and_model_lifecycle_persists(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    project = foundry.create_project("Research workspace", "Initial experiments")
    model = foundry.create_model(
        name="Support assistant",
        task_type="text-generation",
        framework="transformers",
        project_id=project["id"],
        base_model="org/model",
        configuration={"learning_rate": 0.0002, "epochs": 2},
    )
    assert foundry.get_model(model["id"])["configuration"]["epochs"] == 2
    assert foundry.list_models(project["id"])[0]["id"] == model["id"]
    updated = foundry.update_model(model["id"], lifecycle_status="configured")
    assert updated["lifecycle_status"] == "configured"


def test_model_versions_are_immutable_snapshots(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    model = foundry.create_model(name="Vision model", task_type="image-classification", framework="pytorch", configuration={"image_size": 224})
    first = foundry.create_model_version(model["id"], "baseline")
    foundry.update_model(model["id"], configuration={"image_size": 384})
    second = foundry.create_model_version(model["id"], "higher resolution")
    assert (first["version"], second["version"]) == (1, 2)
    assert first["configuration"]["image_size"] == 224
    assert second["configuration"]["image_size"] == 384


def test_invalid_model_configuration_is_rejected(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    import pytest
    with pytest.raises(ValueError):
        foundry.create_model(name="Bad", task_type="unknown-task", framework="pytorch")


def test_model_requires_existing_project(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    import pytest
    with pytest.raises(LookupError):
        foundry.create_model(name="Model", task_type="classification", framework="scikit-learn", project_id="missing")


def test_unknown_model_version_lookup(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    assert foundry.list_model_versions("missing") is None



def test_model_version_can_be_promoted_from_verified_run_once(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    model = foundry.create_model(
        name="Verified classifier",
        task_type="classification",
        framework="scikit-learn",
        configuration={"target_column": "label"},
    )
    artifact = {
        "artifact_id": "artifact-123",
        "artifact_uri": "r2://polygen-artifacts/project/run/model.joblib",
        "source_run_id": "run-123",
    }
    metrics = {"accuracy": 0.94, "f1_weighted": 0.91}
    first = foundry.create_model_version(
        model["id"],
        "Verified experiment promotion",
        artifact_id=artifact["artifact_id"],
        artifact_uri=artifact["artifact_uri"],
        source_run_id=artifact["source_run_id"],
        metrics=metrics,
    )
    second = foundry.create_model_version(
        model["id"],
        "Retry same promotion",
        artifact_id=artifact["artifact_id"],
        artifact_uri=artifact["artifact_uri"],
        source_run_id=artifact["source_run_id"],
        metrics=metrics,
    )

    assert first["id"] == second["id"]
    assert first["version"] == 1
    assert first["artifact_id"] == artifact["artifact_id"]
    assert first["artifact_uri"] == artifact["artifact_uri"]
    assert first["source_run_id"] == artifact["source_run_id"]
    assert first["metrics"] == metrics
    assert foundry.list_model_versions(model["id"])[0]["id"] == first["id"]


def test_model_version_requires_complete_artifact_link_and_finite_metrics(tmp_path, monkeypatch):
    use_temp_db(tmp_path, monkeypatch)
    import pytest
    model = foundry.create_model(name="Model", task_type="classification", framework="scikit-learn")
    with pytest.raises(ValueError, match="provided together"):
        foundry.create_model_version(model["id"], artifact_id="artifact-only")
    with pytest.raises(ValueError, match="finite JSON"):
        foundry.create_model_version(model["id"], metrics={"loss": float("nan")})


def test_model_version_migrates_legacy_schema(tmp_path, monkeypatch):
    import sqlite3
    use_temp_db(tmp_path, monkeypatch)
    database = foundry.DATABASE_PATH
    with sqlite3.connect(database) as con:
        con.executescript("""
            CREATE TABLE foundry_projects (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE foundry_models (
                id TEXT PRIMARY KEY, project_id TEXT, name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '', task_type TEXT NOT NULL, framework TEXT NOT NULL,
                base_model TEXT, lifecycle_status TEXT NOT NULL DEFAULT 'draft',
                configuration TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE foundry_model_versions (
                id TEXT PRIMARY KEY, model_id TEXT NOT NULL, version INTEGER NOT NULL,
                configuration TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                UNIQUE(model_id, version)
            );
        """)
    with foundry._connect() as con:
        columns = {row["name"] for row in con.execute("PRAGMA table_info(foundry_model_versions)").fetchall()}
    assert {"artifact_id", "artifact_uri", "source_run_id", "metrics_json"} <= columns
