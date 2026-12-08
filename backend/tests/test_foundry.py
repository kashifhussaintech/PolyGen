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
