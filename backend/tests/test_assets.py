import app.services.assets as asset_service


def test_asset_mesh_validation_metadata_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(
        asset_service,
        "DATABASE_PATH",
        tmp_path / "assets.db",
    )

    validation = {
        "valid": True,
        "mesh_count": 1,
        "vertex_count": 24730,
        "face_count": 49468,
        "is_watertight": True,
        "bounds": [[-1, -1, -1], [1, 1, 1]],
    }

    asset_service.save_asset({
        "id": "test-asset",
        "name": "Test chair",
        "filename": "test-asset.glb",
        "format": "GLB",
        "size_bytes": 1024,
        "storage": "local",
        "object_key": None,
        "mesh_validation": validation,
    })

    saved = asset_service.list_assets()

    assert len(saved) == 1
    assert saved[0]["id"] == "test-asset"
    assert saved[0]["mesh_validation"] == validation


def test_legacy_asset_without_validation_remains_readable(tmp_path, monkeypatch):
    monkeypatch.setattr(
        asset_service,
        "DATABASE_PATH",
        tmp_path / "legacy.db",
    )

    asset_service.save_asset({
        "id": "legacy-asset",
        "name": "Older asset",
        "filename": "legacy.glb",
        "format": "GLB",
        "size_bytes": 512,
        "storage": "local",
        "object_key": None,
    })

    saved = asset_service.list_assets()

    assert len(saved) == 1
    assert saved[0]["id"] == "legacy-asset"
    assert saved[0]["mesh_validation"] is None
